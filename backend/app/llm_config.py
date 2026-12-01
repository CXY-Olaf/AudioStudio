"""DeepSeek / OpenAI-compatible endpoint settings.

The API key is protected with Windows DPAPI (current user) and stored in
data/llm-config.json. Environment variables LLM_BASE_URL / LLM_MODEL /
LLM_API_KEY (or DEEPSEEK_API_KEY) are accepted as a fallback when no file
exists, so tests and advanced setups work without writing credentials.
"""

import base64
import ctypes
import json
import os
import tempfile
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import config

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


class LLMConfigError(ValueError):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(value: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise LLMConfigError("此平台不支持安全密钥存储；请通过环境变量提供 API Key。")
    data = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    source = _Blob(len(value), data)
    output = _Blob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    function.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise LLMConfigError("无法解密已保存的 API Key；请重新输入。" if decrypt else "Windows 无法加密 API Key。")
    try:
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        kernel32.LocalFree(output.pbData)


def protect(value: str) -> str:
    return base64.b64encode(_dpapi(value.encode("utf-8"))).decode("ascii")


def unprotect(value: str) -> str:
    try:
        return _dpapi(base64.b64decode(value, validate=True), decrypt=True).decode("utf-8")
    except LLMConfigError:
        raise
    except Exception:
        raise LLMConfigError("已保存的 API Key 无法解密；请重新输入。") from None


def validate_base_url(value: str) -> str:
    value = (value or "").strip().rstrip("/")
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
        if not (parsed.scheme == "https" or (parsed.scheme == "http" and local)):
            raise ValueError()
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError()
        if any(ord(ch) < 32 for ch in value):
            raise ValueError()
    except ValueError:
        raise LLMConfigError("接口地址必须为 HTTPS，或本机 localhost 的 HTTP。") from None
    return value


def config_path() -> Path:
    return config.DATA_DIR / "llm-config.json"


def _env_snapshot():
    return {
        "base_url": validate_base_url(os.environ.get("LLM_BASE_URL", "")),
        "model": os.environ.get("LLM_MODEL", ""),
        "api_key": os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or "",
        "has_key": bool(os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")),
        "saved": False,
        "error": "",
    }


def load():
    """Return the effective config (never expose the key through public())."""
    path = config_path()
    if not path.exists():
        snapshot = _env_snapshot()
        snapshot["base_url"] = snapshot["base_url"] or DEFAULT_BASE_URL
        snapshot["model"] = snapshot["model"] or DEFAULT_MODEL
        return snapshot
    try:
        if path.stat().st_size > 20000:
            raise ValueError()
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError()
        base = validate_base_url(str(value.get("base_url") or ""))
        model = str(value.get("model") or "").strip()
        key = ""
        error = ""
        if value.get("key_ciphertext"):
            try:
                key = unprotect(value["key_ciphertext"])
            except LLMConfigError as exc:
                error = str(exc)
        return {"base_url": base or DEFAULT_BASE_URL, "model": model or DEFAULT_MODEL,
                "api_key": key, "has_key": bool(key), "saved": True, "error": error}
    except Exception:
        return {"base_url": DEFAULT_BASE_URL, "model": DEFAULT_MODEL, "api_key": "",
                "has_key": False, "saved": True, "error": "接口配置文件损坏，请重新保存。"}


def public():
    snapshot = load()
    return {
        "base_url": snapshot["base_url"],
        "model": snapshot["model"],
        "has_key": snapshot["has_key"],
        "configured": bool(snapshot["base_url"] and snapshot["model"] and snapshot["api_key"]),
        "saved": snapshot["saved"],
        "error": snapshot["error"],
    }


def configured():
    snapshot = load()
    return bool(snapshot["base_url"] and snapshot["model"] and snapshot["api_key"])


def save(payload: dict):
    base = validate_base_url(str(payload.get("base_url") or DEFAULT_BASE_URL))
    model = str(payload.get("model") or "").strip()
    if not model or len(model) > 200 or any(ord(ch) < 32 for ch in model):
        raise LLMConfigError("模型名称不合法。")
    key = str(payload.get("api_key") or "").strip()
    if len(key) > 16000 or any(ord(ch) < 32 for ch in key):
        raise LLMConfigError("API Key 格式不合法。")
    old = None
    path = config_path()
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            old = None
    if payload.get("clear_key"):
        encrypted = None
    elif key:
        encrypted = protect(key)
    elif old and old.get("key_ciphertext"):
        encrypted = old["key_ciphertext"]
    else:
        inherited = os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
        encrypted = protect(inherited) if inherited else None
    value = {
        "schema_version": 1,
        "base_url": base,
        "model": model,
        "key_ciphertext": encrypted,
        "key_storage": "windows_dpapi_current_user",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix="llm-config-",
                                         suffix=".tmp", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return public()
