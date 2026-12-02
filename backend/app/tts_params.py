"""Shared TTS parameter resolution for chat tasks and timeline segments."""

import hashlib
import json

from fastapi import HTTPException

from . import config, db

LANG_TO_ENGINE = {
    "gpt": {"中文": "zh", "英文": "en", "日文": "ja",
            "Chinese": "zh", "English": "en", "Japanese": "ja"},
    "qwen": {
        "自动": "Auto", "中文": "Chinese", "英文": "English", "日文": "Japanese",
        "韩文": "Korean", "德文": "German", "法文": "French", "俄文": "Russian",
        "葡萄牙文": "Portuguese", "西班牙文": "Spanish", "意大利文": "Italian",
        "Auto": "Auto", "Chinese": "Chinese", "English": "English", "Japanese": "Japanese",
        "Korean": "Korean", "German": "German", "French": "French", "Russian": "Russian",
        "Portuguese": "Portuguese", "Spanish": "Spanish", "Italian": "Italian",
    },
}


def resolve_voice(model, voice_id):
    """Return (voice_row, engine_param_updates). Falls back to defaults, then builtin."""
    if voice_id:
        voice = db.get_voice(voice_id)
        if not voice:
            raise HTTPException(404, "声音不存在")
        if voice["model"] != model:
            raise HTTPException(400, "该声音不属于所选模型")
    else:
        settings = config.load_settings(db)
        default_voice = (settings.get("default_voice") or {}).get(model)
        voice = db.get_voice(default_voice) if default_voice else None
        if not voice or voice["model"] != model:
            voice = db.find_builtin_voice(model)
    if not voice:
        raise HTTPException(400, "该模型没有可用声音")
    path = str(db.resolve_data_path(voice["audio_path"]))
    if model == "gpt":
        return voice, {"ref_audio_path": path, "prompt_text": voice["transcript"] or ""}
    transcript = (voice["transcript"] or "").strip()
    if not transcript:
        raise HTTPException(400, "该声音缺少逐字转写，无法用于 Qwen 合成")
    return voice, {"voice_audio": path, "voice_text": transcript}


def build_synthesis(session, language=None, voice_id=None, body_params=None, speed=None, model=None):
    """Resolve model/language/voice/params/speed for one synthesis request."""
    model = model or session["model"]
    spec = config.ENGINES[model]
    settings = config.load_settings(db)

    language = language or (settings.get("default_language") or {}).get(model) or spec["default_language"]
    if language not in LANG_TO_ENGINE[model]:
        raise HTTPException(400, "不支持的语言: %s" % language)
    voice, voice_params = resolve_voice(model, voice_id)

    params = dict(spec["params"])
    saved = (settings.get("params") or {}).get(model) or {}
    for key in params:
        if key in saved:
            params[key] = saved[key]
    if body_params:
        for key, value in body_params.items():
            if key not in params:
                raise HTTPException(400, "未知参数: %s" % key)
            params[key] = value
    params.update(voice_params)
    if model == "gpt":
        params["text_lang"] = LANG_TO_ENGINE[model][language]
    else:
        params["language"] = LANG_TO_ENGINE[model][language]

    speed = speed if speed is not None else float(settings.get("speed") or 1.0)
    return model, language, voice, params, speed


def content_hash(model, text, language, voice_id, params, speed):
    payload = {
        "model": model,
        "text": text,
        "language": language,
        "voice_id": voice_id,
        "params": params,
        "speed": speed,
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
