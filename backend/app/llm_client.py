"""Minimal OpenAI-compatible chat client using urllib.

The standard library honours HTTP(S)_PROXY / NO_PROXY (the app's model calls
never touch localhost), so the user's system proxy setup works without extra
dependencies.
"""

import json
import re
import time
import urllib.error
import urllib.request

from . import llm_config


class LLMError(RuntimeError):
    pass


def _post(url, headers, payload, timeout):
    request = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except ValueError:
        raise LLMError("模型接口返回的不是 JSON，请检查接口地址与兼容格式。") from None


def _extract_json(content):
    text = (content or "").strip().lstrip("﻿")
    if not text:
        raise LLMError("模型返回了空内容。")
    fenced = re.fullmatch(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.S | re.I)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                pass
        raise LLMError("模型返回的内容不是完整有效的 JSON。") from None


def chat(messages, max_tokens=6000, timeout=180, json_mode=True):
    snapshot = llm_config.load()
    base = (snapshot.get("base_url") or "").rstrip("/")
    model = snapshot.get("model") or ""
    key = snapshot.get("api_key") or ""
    if not key:
        raise LLMError("请先在「设置 → AI 接口」填写 API Key。")
    if not base or not model:
        raise LLMError("请先在「设置 → AI 接口」填写接口地址与模型。")
    url = base + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key,
               "User-Agent": "AudioStudio/1.0"}
    payload = {"model": model, "messages": messages, "temperature": 0.3,
               "max_tokens": max_tokens}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    started = time.monotonic()
    try:
        try:
            data = _post(url, headers, payload, timeout)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:500]
            except Exception:
                pass
            if json_mode and exc.code == 400 and "response_format" in detail:
                payload.pop("response_format", None)
                data = _post(url, headers, payload, timeout)
            else:
                raise LLMError(_http_message(exc.code, detail)) from None
    except urllib.error.URLError as exc:
        raise LLMError("无法连接模型接口，请检查网络、代理与接口地址（%s）。" % exc.reason) from None
    except TimeoutError:
        raise LLMError("模型接口请求超时，请稍后重试或缩短剧情文本。") from None
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    content = message.get("content")
    if not content and message.get("reasoning_content"):
        raise LLMError("模型只返回了思考内容；请关闭思考模式或提高输出长度。")
    if not content:
        raise LLMError("模型返回了空内容。")
    result = _extract_json(content)
    return result, data.get("usage") or {}, round((time.monotonic() - started) * 1000)


def _http_message(code, detail):
    text = detail or ""
    try:
        parsed = json.loads(text)
        text = str((parsed.get("error") or {}).get("message") or text)
    except Exception:
        pass
    if code in (401, 403):
        return "模型接口认证失败（HTTP %d），请检查 API Key。" % code
    if code == 404:
        return "模型接口地址或模型不存在（HTTP 404），请检查 Base URL 与模型名称。"
    if code == 429:
        return "模型接口限流或余额不足（HTTP 429），请稍后再试。"
    return "模型接口返回 HTTP %d：%s" % (code, text[:200])


def ping(timeout=30):
    """One tiny request to verify address/model/key."""
    snapshot = llm_config.load()
    base = (snapshot.get("base_url") or "").rstrip("/")
    key = snapshot.get("api_key") or ""
    model = snapshot.get("model") or ""
    if not (base and key and model):
        raise LLMError("接口地址、模型或 API Key 未填写完整。")
    payload = {"model": model, "messages": [{"role": "user", "content": "只回复 OK"}],
               "max_tokens": 8}
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key,
               "User-Agent": "AudioStudio/1.0"}
    started = time.monotonic()
    try:
        data = _post(base + "/chat/completions", headers, payload, timeout)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        raise LLMError(_http_message(exc.code, detail)) from None
    except urllib.error.URLError as exc:
        raise LLMError("无法连接模型接口：%s" % exc.reason) from None
    except TimeoutError:
        raise LLMError("模型接口请求超时。") from None
    content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    return {"ok": True, "model": model, "latency_ms": round((time.monotonic() - started) * 1000),
            "reply": content[:80]}
