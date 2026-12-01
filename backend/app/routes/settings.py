"""User preferences stored in the database settings table."""

import json

from fastapi import APIRouter, HTTPException

from .. import config, db, schemas

router = APIRouter(prefix="/settings", tags=["settings"])

ALLOWED_KEYS = {"default_model", "default_language", "default_voice", "params", "speed", "autoplay"}


@router.get("")
def get_settings():
    return config.load_settings(db)


@router.put("")
def put_settings(body: schemas.SettingsUpdate):
    values = body.values
    unknown = set(values) - ALLOWED_KEYS
    if unknown:
        raise HTTPException(400, "未知设置项: %s" % ", ".join(sorted(unknown)))
    if "default_model" in values and values["default_model"] not in config.ENGINES:
        raise HTTPException(400, "未知模型: %s" % values["default_model"])
    if "speed" in values and not 0.5 <= float(values["speed"]) <= 2.0:
        raise HTTPException(400, "语速需在 0.5–2.0 之间")
    for key, value in values.items():
        db.set_setting(key, json.dumps(value, ensure_ascii=False))
    return config.load_settings(db)
