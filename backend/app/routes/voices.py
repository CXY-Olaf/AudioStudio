"""Voice (reference audio) management: list, upload/record, rename, delete, preview, test."""

import asyncio
from pathlib import Path
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import audio_io, config, db, engines, schemas
from ..tts_params import LANG_TO_ENGINE, build_synthesis

router = APIRouter(prefix="/voices", tags=["voices"])

ALLOWED_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac"}


def _load_or_404(voice_id):
    voice = db.get_voice(voice_id)
    if not voice:
        raise HTTPException(404, "声音不存在")
    return voice


@router.get("")
def list_voices(model: str | None = None):
    if model and model not in config.ENGINES:
        raise HTTPException(400, "未知模型: %s" % model)
    return db.list_voices(model)


@router.post("", status_code=201)
async def upload_voice(
    file: UploadFile = File(...),
    name: str = Form(default=""),
    model: str = Form(...),
    transcript: str = Form(default=""),
):
    if model not in config.ENGINES:
        raise HTTPException(400, "未知模型: %s" % model)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(400, "支持的音频格式：%s" % " / ".join(sorted(ALLOWED_SUFFIXES)))
    content = await file.read()
    if not content or len(content) > config.AUDIO_MAX_BYTES:
        raise HTTPException(400, "文件为空或超过 20MB 上限")

    voice_id = uuid.uuid4().hex
    temp = config.RUNTIME_DIR / "tmp" / (voice_id + suffix)
    temp.parent.mkdir(parents=True, exist_ok=True)
    relative = "voices/%s.wav" % voice_id
    target = db.resolve_data_path(relative)
    try:
        temp.write_bytes(content)
        try:
            duration, _ = audio_io.probe_media(temp)
        except ValueError as exc:
            raise HTTPException(400, "无法识别音频：%s" % exc)
        if not config.VOICE_MIN_SECONDS <= duration <= config.VOICE_MAX_SECONDS:
            raise HTTPException(400, "参考录音需在 3–30 秒之间（当前 %.1f 秒）" % duration)
        try:
            audio_io.convert_to_wav(temp, target)
        except ValueError as exc:
            target.unlink(missing_ok=True)
            raise HTTPException(400, str(exc))
    finally:
        temp.unlink(missing_ok=True)
    return db.create_voice(name or "我的声音", "personal", model, relative, transcript.strip())


@router.patch("/{voice_id}")
def rename_voice(voice_id: str, body: schemas.VoiceUpdate):
    voice = _load_or_404(voice_id)
    if voice["kind"] == "builtin":
        raise HTTPException(400, "内置音色不可改名")
    return db.update_voice(voice_id, body.name)


@router.delete("/{voice_id}")
def delete_voice(voice_id: str):
    voice = _load_or_404(voice_id)
    if voice["kind"] == "builtin":
        raise HTTPException(400, "内置音色不可删除")
    path = db.delete_voice(voice_id)
    if path:
        try:
            db.resolve_data_path(path).unlink()
        except OSError:
            pass
    return {"ok": True}


@router.get("/{voice_id}/file")
def preview_voice(voice_id: str):
    voice = _load_or_404(voice_id)
    path = db.resolve_data_path(voice["audio_path"])
    if not path.is_file():
        raise HTTPException(404, "声音文件缺失")
    return FileResponse(str(path), media_type="audio/wav", filename=path.name,
                        content_disposition_type="inline")


@router.post("/{voice_id}/test")
async def test_voice(voice_id: str, body: schemas.VoiceTest):
    voice = _load_or_404(voice_id)
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "测试文本不能为空")
    model = voice["model"]
    language = body.language or config.ENGINES[model]["default_language"]
    if language not in LANG_TO_ENGINE[model]:
        raise HTTPException(400, "不支持的语言: %s" % language)
    try:
        _, _, _, params, _ = build_synthesis(
            {"model": model}, language=language, voice_id=voice_id,
            speed=body.speed, model=model)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc))

    target = config.RUNTIME_DIR / "tmp" / ("voice-test-%s.wav" % uuid.uuid4().hex)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        await asyncio.to_thread(engines.synthesize, model, params, target)
    except engines.EngineError as exc:
        raise HTTPException(502, str(exc))
    if not target.is_file():
        raise HTTPException(500, "测试音频未生成")
    return FileResponse(str(target), media_type="audio/wav", filename="voice-test.wav",
                        content_disposition_type="inline")
