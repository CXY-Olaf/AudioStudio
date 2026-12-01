"""Timeline blocks: TTS paragraphs, silence, imported audio; and project renders."""

import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import audio_io, compose, config, db, scheduler, schemas
from ..segment_ops import delete_segment_and_files, enqueue_segment
from ..tts_params import LANG_TO_ENGINE, build_synthesis, content_hash, resolve_voice

router = APIRouter(tags=["segments"])

ALLOWED_UPLOAD_SUFFIXES = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".wma"}
_render_tasks = set()


def _session_or_404(session_id):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "项目不存在")
    return session


def _segment_or_404(segment_id):
    segment = db.get_segment(segment_id)
    if not segment:
        raise HTTPException(404, "段落不存在")
    return segment


def _enqueue_segment(segment):
    return enqueue_segment(segment)


def _commit_segment(segment_id, **fields):
    updated = db.update_segment(segment_id, **fields)
    scheduler.push_segment(segment_id)
    return updated


@router.get("/sessions/{session_id}/segments")
def list_segments(session_id: str):
    _session_or_404(session_id)
    return db.list_segments(session_id)


@router.get("/segments/{segment_id}")
def get_segment(segment_id: str):
    return _segment_or_404(segment_id)


@router.get("/segments/{segment_id}/audio")
def segment_audio(segment_id: str):
    segment = _segment_or_404(segment_id)
    if segment["kind"] == "silence":
        raise HTTPException(404, "静音段没有音频")
    relative = segment["audio_file"] if segment["kind"] == "tts" else segment["source_file"]
    if not relative:
        raise HTTPException(404, "音频尚未生成")
    path = db.resolve_data_path(relative)
    if not path.is_file():
        raise HTTPException(404, "音频文件缺失")
    media = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
             ".flac": "audio/flac", ".ogg": "audio/ogg", ".aac": "audio/aac",
             ".wma": "audio/x-ms-wma"}.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(str(path), media_type=media, filename=path.name,
                        content_disposition_type="inline")


@router.post("/sessions/{session_id}/segments", status_code=201)
async def create_segment(session_id: str, body: schemas.SegmentCreate):
    session = _session_or_404(session_id)

    if body.kind == "silence":
        if body.duration_ms is None:
            raise HTTPException(400, "静音段落需要 duration_ms")
        return db.create_segment(session_id, "silence", status="done",
                                 duration_ms=body.duration_ms,
                                 duration=body.duration_ms / 1000.0)

    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "文字不能为空")
    model, language, voice, params, speed = build_synthesis(
        session, body.language, body.voice_id, body.params, body.speed)
    segment = db.create_segment(
        session_id, "tts", text=text, model=model, voice_id=voice["id"],
        language=language, params=params, speed=speed, status="empty", revision=1,
        content_hash=content_hash(model, text, language, voice["id"], params, speed))
    if session["title"] in ("", "新会话", "新项目"):
        db.update_session(session_id, title=text[:24])
    _enqueue_segment(segment)
    return db.get_segment(segment["id"])


@router.post("/sessions/{session_id}/segments/upload", status_code=201)
async def upload_segment(session_id: str, file: UploadFile = File(...)):
    _session_or_404(session_id)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_UPLOAD_SUFFIXES:
        raise HTTPException(400, "支持的音频格式：%s" % " / ".join(sorted(ALLOWED_UPLOAD_SUFFIXES)))
    content = await file.read()
    if not content:
        raise HTTPException(400, "文件为空")
    if len(content) > config.MATERIAL_MAX_BYTES:
        raise HTTPException(400, "文件超过 200MB 上限")

    upload_id = uuid.uuid4().hex
    relative = "uploads/%s%s" % (upload_id, suffix)
    target = db.resolve_data_path(relative)
    target.write_bytes(content)
    try:
        duration, rate = audio_io.probe_media(target)
    except ValueError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(400, str(exc))
    if duration <= 0:
        target.unlink(missing_ok=True)
        raise HTTPException(400, "音频时长无效")

    db.create_upload(session_id, relative, file.filename or target.name, duration, rate)
    return db.create_segment(session_id, "audio", status="done", source_file=relative,
                             text=file.filename or "导入音频",
                             duration=duration, sample_rate=rate, trim_start=0)


@router.patch("/segments/{segment_id}")
def update_segment(segment_id: str, body: schemas.SegmentUpdate):
    segment = _segment_or_404(segment_id)

    if segment["kind"] == "silence":
        if body.duration_ms is None:
            return segment
        return _commit_segment(segment_id, duration_ms=body.duration_ms,
                               duration=body.duration_ms / 1000.0)

    if segment["kind"] == "audio":
        fields = {}
        if body.trim_start is not None:
            fields["trim_start"] = body.trim_start
        if body.trim_end is not None:
            fields["trim_end"] = body.trim_end
        start = fields.get("trim_start", segment.get("trim_start") or 0.0)
        end = fields.get("trim_end", segment.get("trim_end"))
        if end is not None and end <= start:
            raise HTTPException(400, "裁剪结束时间必须大于开始时间")
        if end is not None and segment.get("duration") and end > segment["duration"] + 0.01:
            raise HTTPException(400, "裁剪结束时间超出音频时长")
        return _commit_segment(segment_id, **fields)

    if body.model is not None and body.model != segment["model"]:
        session = db.get_session(segment["session_id"])
        if body.language is not None and body.language not in LANG_TO_ENGINE[body.model]:
            raise HTTPException(400, "不支持的语言: %s" % body.language)
        language = body.language or segment["language"]
        if language not in LANG_TO_ENGINE[body.model]:
            language = config.ENGINES[body.model]["default_language"]
        model, language, voice, params, speed = build_synthesis(
            session, language=language,
            voice_id=body.voice_id or None,
            speed=body.speed if body.speed is not None else segment["speed"],
            model=body.model)
        fields = {
            "model": model, "voice_id": voice["id"], "language": language,
            "params": params, "speed": speed, "status": "empty", "error": None,
            "revision": int(segment.get("revision") or 0) + 1, "content_hash": None,
        }
        if body.text is not None and body.text.strip():
            fields["text"] = body.text.strip()
        return _commit_segment(segment_id, **fields)

    fields, params, changed = {}, dict(segment["params"]), False
    if body.text is not None and body.text.strip() and body.text.strip() != segment["text"]:
        fields["text"] = body.text.strip()
        changed = True
    if body.speed is not None and abs(float(body.speed) - float(segment["speed"])) > 1e-6:
        fields["speed"] = body.speed
        changed = True
    if body.language is not None and body.language != segment["language"]:
        if body.language not in LANG_TO_ENGINE[segment["model"]]:
            raise HTTPException(400, "不支持的语言: %s" % body.language)
        fields["language"] = body.language
        if segment["model"] == "gpt":
            params["text_lang"] = LANG_TO_ENGINE[segment["model"]][body.language]
        else:
            params["language"] = LANG_TO_ENGINE[segment["model"]][body.language]
        changed = True
    if body.voice_id is not None and body.voice_id != (segment["voice_id"] or ""):
        voice, voice_params = resolve_voice(segment["model"], body.voice_id)
        fields["voice_id"] = voice["id"]
        params.update(voice_params)
        changed = True
    if changed:
        fields["params"] = params
        fields["status"] = "empty"
        fields["error"] = None
        fields["revision"] = int(segment.get("revision") or 0) + 1
        fields["content_hash"] = None
    return _commit_segment(segment_id, **fields) if fields else segment


@router.delete("/segments/{segment_id}")
def delete_segment(segment_id: str):
    segment = _segment_or_404(segment_id)
    delete_segment_and_files(segment)
    return {"ok": True}


@router.put("/sessions/{session_id}/segments/order")
def reorder_segments(session_id: str, body: schemas.SegmentOrder):
    _session_or_404(session_id)
    existing = [segment["id"] for segment in db.list_segments(session_id)]
    if sorted(existing) != sorted(body.ids):
        raise HTTPException(400, "排序列表与段落不一致")
    db.reorder_segments(session_id, body.ids)
    return db.list_segments(session_id)


@router.post("/segments/{segment_id}/synthesize", status_code=202)
async def synthesize_segment(segment_id: str):
    segment = _segment_or_404(segment_id)
    if segment["kind"] != "tts":
        raise HTTPException(400, "只有文字段落需要生成")
    if not segment["text"].strip():
        raise HTTPException(400, "文字不能为空")
    if segment["status"] in ("queued", "running"):
        return segment
    _enqueue_segment(segment)
    return db.get_segment(segment_id)


@router.post("/sessions/{session_id}/synthesize-all", status_code=202)
async def synthesize_all(session_id: str):
    _session_or_404(session_id)
    queued = requeued = active = 0
    for segment in db.list_segments(session_id):
        if segment["kind"] != "tts" or not segment["text"].strip():
            continue
        status = segment["status"]
        if status in ("empty", "failed"):
            _enqueue_segment(segment)
            queued += 1
        elif status in ("queued", "running"):
            tasks = db.pending_tasks_for_segment(segment["id"])
            if tasks and any(scheduler.is_inflight(task["id"]) for task in tasks):
                active += 1
                continue
            # The queue was lost (e.g. the app was stopped); recover it.
            for task in tasks:
                db.set_task_status(task["id"], "failed", error="任务队列已丢失，重新排队")
            _enqueue_segment(segment)
            requeued += 1
    return {"queued": queued, "requeued": requeued, "active": active}


@router.post("/sessions/{session_id}/render", status_code=202)
async def create_render(session_id: str, body: schemas.RenderCreate):
    _session_or_404(session_id)
    segments = db.list_segments(session_id)
    try:
        compose.validate_segments(segments)
    except compose.ComposeError as exc:
        raise HTTPException(409, str(exc))
    render = db.create_render(session_id, body.format, body.sample_rate, {
        "normalize": body.normalize,
        "segment_ids": [segment["id"] for segment in segments],
    })
    task = asyncio.create_task(compose.run_render(render["id"]))
    _render_tasks.add(task)
    task.add_done_callback(_render_tasks.discard)
    scheduler.push_render(render["id"])
    return render


@router.get("/sessions/{session_id}/renders")
def list_renders(session_id: str):
    _session_or_404(session_id)
    return db.list_renders(session_id)


@router.get("/renders/{render_id}")
def get_render(render_id: str):
    render = db.get_render(render_id)
    if not render:
        raise HTTPException(404, "成品不存在")
    return render


@router.get("/renders/{render_id}/file")
def get_render_file(render_id: str):
    render = db.get_render(render_id)
    if not render:
        raise HTTPException(404, "成品不存在")
    if render["status"] != "done":
        raise HTTPException(409, "成品还未生成完成")
    path = db.resolve_data_path(render["file"])
    if not path.is_file():
        raise HTTPException(404, "成品文件缺失")
    media = "audio/mpeg" if render["format"] == "mp3" else "audio/wav"
    return FileResponse(str(path), media_type=media, filename=path.name,
                        content_disposition_type="inline")
