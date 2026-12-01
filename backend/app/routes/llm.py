"""DeepSeek / OpenAI-compatible endpoint configuration and connectivity test."""

import json

from fastapi import APIRouter, File, HTTPException, UploadFile

from .. import llm_client, llm_config, schemas

router = APIRouter(prefix="/llm", tags=["llm"])


@router.get("/config")
def get_config():
    return llm_config.public()


@router.put("/config")
def put_config(body: schemas.LLMConfigUpdate):
    try:
        llm_config.save(body.model_dump())
    except llm_config.LLMConfigError as exc:
        raise HTTPException(422, str(exc))
    except OSError:
        raise HTTPException(503, "无法写入接口配置，请检查数据目录权限。")
    return llm_config.public()


@router.post("/test")
def test_config():
    try:
        return llm_client.ping()
    except llm_client.LLMError as exc:
        raise HTTPException(502, str(exc))


@router.post("/import")
async def import_config(file: UploadFile = File(...)):
    """Import base/model/key from another local project's model-config.json."""
    content = await file.read()
    if not content or len(content) > 100000:
        raise HTTPException(400, "配置文件为空或过大")
    try:
        value = json.loads(content.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "不是有效的 JSON 配置文件")
    if not isinstance(value, dict):
        raise HTTPException(400, "配置格式不正确")
    try:
        key = llm_config.unprotect(value["key_ciphertext"]) if value.get("key_ciphertext") else ""
    except llm_config.LLMConfigError as exc:
        raise HTTPException(400, "无法解密配置中的 API Key（必须由当前 Windows 用户保存）：%s" % exc)
    try:
        llm_config.save({
            "base_url": value.get("base_url") or llm_config.DEFAULT_BASE_URL,
            "model": value.get("model") or llm_config.DEFAULT_MODEL,
            "api_key": key,
        })
    except llm_config.LLMConfigError as exc:
        raise HTTPException(422, str(exc))
    return llm_config.public()
