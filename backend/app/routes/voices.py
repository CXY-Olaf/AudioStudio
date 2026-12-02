"""Voice (reference audio) management: list, upload/record, rename, delete, preview, test."""

import asyncio
from pathlib import Path
import time
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .. import audio_io, config, db, engines, schemas
from ..tts_params import LANG_TO_ENGINE, build_synthesis

router = APIRouter(prefix="/voices", tags=["voices"])

ALLOWED_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac"}

QWEN_VOICE_LANGUAGES = ["中文", "英文", "日文", "韩文", "德文", "法文", "俄文",
                        "葡萄牙文", "西班牙文", "意大利文"]
QWEN_CUSTOM_SPEAKERS = [
    {"id": "vivian", "name": "Vivian", "language": "中文", "note": "明亮年轻女声"},
    {"id": "serena", "name": "Serena", "language": "中文", "note": "温暖柔和女声"},
    {"id": "uncle_fu", "name": "Uncle_Fu", "language": "中文", "note": "低沉醇厚男声"},
    {"id": "dylan", "name": "Dylan", "language": "中文", "note": "北京青年男声"},
    {"id": "eric", "name": "Eric", "language": "中文", "note": "成都男声，略带沙哑"},
    {"id": "ryan", "name": "Ryan", "language": "英文", "note": "节奏感强的男声"},
    {"id": "aiden", "name": "Aiden", "language": "英文", "note": "阳光美式男声"},
    {"id": "ono_anna", "name": "Ono_Anna", "language": "日文", "note": "轻快日语女声"},
    {"id": "sohee", "name": "Sohee", "language": "韩文", "note": "温暖韩语女声"},
]


def _cleanup_stale_voice_temp(max_age=3600):
    """Remove temp clips left behind by closed tabs or interrupted previews."""
    directory = config.RUNTIME_DIR / "tmp"
    now = time.time()
    for pattern in ("voice-test-*.wav", "qwen-voice-*.wav"):
        for path in directory.glob(pattern):
            try:
                if now - path.stat().st_mtime > max_age:
                    path.unlink()
            except OSError:
                pass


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


@router.get("/qwen/speakers")
def qwen_speakers():
    return {"speakers": QWEN_CUSTOM_SPEAKERS, "languages": QWEN_VOICE_LANGUAGES}


@router.post("/qwen/preview")
async def qwen_voice_preview(body: schemas.QwenVoicePreview):
    _cleanup_stale_voice_temp()
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "试听文本不能为空")
    if body.language not in QWEN_VOICE_LANGUAGES:
        raise HTTPException(400, "不支持的试听语言: %s" % body.language)
    language = LANG_TO_ENGINE["qwen"][body.language]
    instruct = (body.instruct or "").strip()
    # Short audition/reference clips do not need the full 1024-token budget.
    token_budget = min(1024, max(256, len(text) * 16))
    params = {"text": text, "language": language, "seed": 42, "max_new_tokens": token_budget}
    if body.mode == "custom":
        speaker = (body.speaker or "").strip().lower()
        allowed = {item["id"] for item in QWEN_CUSTOM_SPEAKERS}
        if speaker not in allowed:
            raise HTTPException(400, "请选择受支持的预设音色")
        params.update({"speaker": speaker, "instruct": instruct or None})
        op = "custom_voice"
    else:
        if not instruct:
            raise HTTPException(400, "请填写声音描述")
        params["instruct"] = instruct
        op = "voice_design"

    target = config.RUNTIME_DIR / "tmp" / ("qwen-voice-%s.wav" % uuid.uuid4().hex)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        _, duration = await asyncio.to_thread(engines.voice_sample, "qwen", op, params, target)
        if not target.is_file():
            raise HTTPException(500, "试听音频未生成")
        if not 3 <= duration <= 30:
            raise HTTPException(400, "生成音频 %.1f 秒；参考音需 3–30 秒，请调整试听文本" % duration)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except engines.EngineError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(502, str(exc))
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(500, str(exc))
    return FileResponse(str(target), media_type="audio/wav", filename="qwen-voice.wav",
                        content_disposition_type="inline",
                        background=BackgroundTask(lambda: target.unlink(missing_ok=True)))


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
    _cleanup_stale_voice_temp()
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
        params["text"] = text
        params["max_new_tokens"] = min(
            int(params.get("max_new_tokens", 1024) or 1024),
            max(256, len(text) * 16))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc))

    target = config.RUNTIME_DIR / "tmp" / ("voice-test-%s.wav" % uuid.uuid4().hex)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        await asyncio.to_thread(engines.synthesize, model, params, target)
    except engines.EngineError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(502, str(exc))
    if not target.is_file():
        raise HTTPException(500, "测试音频未生成")
    return FileResponse(str(target), media_type="audio/wav", filename="voice-test.wav",
                        content_disposition_type="inline",
                        background=BackgroundTask(lambda: target.unlink(missing_ok=True)))
