"""Story mode with a local fake OpenAI-compatible endpoint (no real API calls)."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import config, db, llm_config, scheduler


class FakeLLM(BaseHTTPRequestHandler):
    responses = []
    requests = []
    last = "{}"

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        FakeLLM.requests.append(body)
        content = FakeLLM.responses.pop(0) if FakeLLM.responses else FakeLLM.last
        FakeLLM.last = content
        payload = json.dumps({
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_llm():
    FakeLLM.responses = []
    FakeLLM.requests = []
    FakeLLM.last = "{}"
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def configure(client, base_url, responses):
    FakeLLM.responses = list(responses)
    response = client.put("/api/llm/config", json={
        "base_url": base_url, "model": "fake-deepseek", "api_key": "unit-test-dummy-key",
    })
    assert response.status_code == 200, response.text
    return response.json()


def voice_id(client, model="gpt"):
    voices = client.get("/api/voices", params={"model": model}).json()
    builtin = next(v for v in voices if v["kind"] == "builtin")
    return builtin["id"]


def valid_spec(client):
    return {
        "title": "测试剧情",
        "characters": [{
            "name": "旁白", "model": "gpt", "voice_id": voice_id(client),
            "language": "中文", "speed": 1.0,
        }],
        "blocks": [
            {"type": "speech", "speaker": "旁白", "text": "第一句测试对白。"},
            {"type": "silence", "duration_ms": 800},
            {"type": "speech", "speaker": "旁白", "text": "第二句测试对白。"},
        ],
    }


def wait_segment(client, segment_id, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        segment = client.get("/api/segments/" + segment_id).json()
        if segment["status"] in ("done", "failed"):
            return segment
        time.sleep(0.05)
    raise AssertionError("segment did not finish in time")


def wait_render(client, render_id, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        render = client.get("/api/renders/" + render_id).json()
        if render["status"] in ("done", "failed"):
            return render
        time.sleep(0.1)
    raise AssertionError("render did not finish in time")


def test_llm_config_is_encrypted_and_testable(client, fake_llm):
    public = configure(client, fake_llm, ["OK"])
    assert public["configured"] is True and public["has_key"] is True
    assert "unit-test-dummy-key" not in json.dumps(public)
    raw = llm_config.config_path().read_text(encoding="utf-8")
    assert "unit-test-dummy-key" not in raw
    assert "key_ciphertext" in raw
    assert llm_config.unprotect(json.loads(raw)["key_ciphertext"]) == "unit-test-dummy-key"

    response = client.post("/api/llm/test")
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    assert FakeLLM.requests and FakeLLM.requests[0]["model"] == "fake-deepseek"


def test_import_external_model_config(client):
    payload = {
        "schema_version": 1,
        "mode": "openai_compatible",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
        "key_ciphertext": llm_config.protect("sk-imported-secret"),
    }
    response = client.post("/api/llm/import", files={
        "file": ("model-config.json", json.dumps(payload).encode("utf-8"), "application/json"),
    })
    assert response.status_code == 200, response.text
    assert response.json()["has_key"] is True
    assert "sk-imported-secret" not in response.text
    assert llm_config.load()["api_key"] == "sk-imported-secret"


def test_resume_pending_tasks(client):
    session = db.create_session("恢复测试", "gpt")
    segment = db.create_segment(
        session["id"], "tts", text="恢复测试", model="gpt", language="中文",
        params={"text_lang": "zh"}, speed=1.0, status="running", revision=1)
    task = db.create_task(session["id"], "gpt", "恢复测试", "中文", None,
                          {"text_lang": "zh"}, 1.0,
                          segment_id=segment["id"], segment_revision=1)
    db.set_task_status(task["id"], "running", started=db.now())

    class FakeQueue:
        def __init__(self):
            self.items = []

        def put_nowait(self, item):
            self.items.append(item)

    queue = FakeQueue()
    assert scheduler.resume_pending(queue=queue) == 1
    assert queue.items == [task["id"]]
    assert db.get_task(task["id"])["status"] == "queued"
    assert db.get_segment(segment["id"])["status"] == "queued"
    db.delete_session(session["id"])


def test_story_generate_apply_and_render(client, fake_llm):
    spec_value = valid_spec(client)
    configure(client, fake_llm, [json.dumps(spec_value, ensure_ascii=False)])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    story = "旁白：今天天气很好。我们开始录制第一段剧情，请保持自然。"

    generated = client.post("/api/sessions/%s/story/generate" % session["id"],
                            json={"story_text": story, "review": False})
    assert generated.status_code == 200, generated.text
    result = generated.json()
    assert result["errors"] == []
    assert result["spec"]["title"] == "测试剧情"
    prompt = FakeLLM.requests[0]["messages"][0]["content"]
    assert spec_value["characters"][0]["voice_id"] in prompt
    assert "JSON" in prompt
    assert "模型优先" in prompt
    assert "reference_language" in prompt
    assert "剧本明确标注的停顿" in prompt

    applied = client.post("/api/sessions/%s/story/apply" % session["id"], json={
        "spec": result["spec"], "replace": True, "auto_synthesize": True,
    })
    assert applied.status_code == 200, applied.text
    segments = client.get("/api/sessions/%s/segments" % session["id"]).json()
    assert [segment["kind"] for segment in segments] == ["tts", "silence", "tts"]
    assert segments[1]["duration_ms"] == 800

    for segment in segments:
        if segment["kind"] == "tts":
            assert wait_segment(client, segment["id"])["status"] == "done"
    segments = client.get("/api/sessions/%s/segments" % session["id"]).json()
    expected = sum(segment["duration"] for segment in segments
                   if segment["kind"] == "tts") + 0.8
    render = client.post("/api/sessions/%s/render" % session["id"], json={
        "format": "wav", "sample_rate": 32000, "normalize": False,
    }).json()
    render = wait_render(client, render["id"])
    assert render["status"] == "done", render
    assert abs(float(render["duration"]) - expected) < 0.2

    session_after = client.get("/api/sessions/" + session["id"]).json()
    assert session_after["mode"] == "story"
    assert session_after["title"] == "测试剧情"


def test_story_generation_repairs_invalid_json(client, fake_llm):
    spec_value = valid_spec(client)
    configure(client, fake_llm, ["{not valid json", json.dumps(spec_value, ensure_ascii=False)])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    response = client.post("/api/sessions/%s/story/generate" % session["id"],
                           json={"story_text": "这是一段足够长的剧情文本，用于测试自动修复。", "review": False})
    assert response.status_code == 200, response.text
    assert response.json()["spec"]["title"] == "测试剧情"
    assert len(FakeLLM.requests) == 2


def test_explicit_pauses_are_required(client, fake_llm):
    story = "女：你不是说六点就到吗？[等待 1.8s]男：路上出了点事。[静音 1.2s]女：每次都这样。"
    spec = valid_spec(client)
    configure(client, fake_llm, [json.dumps(spec, ensure_ascii=False)])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    response = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": story, "review": False,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert any("停顿" in error for error in result["errors"])
    assert client.post("/api/sessions/%s/story/apply" % session["id"],
                       json={"spec": result["spec"]}).status_code == 422

    fixed = valid_spec(client)
    fixed["blocks"] = [
        fixed["blocks"][0],
        {"type": "silence", "duration_ms": 1800},
        fixed["blocks"][2],
        {"type": "silence", "duration_ms": 1200},
    ]
    configure(client, fake_llm, [json.dumps(fixed, ensure_ascii=False)])
    response = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": story, "review": False,
    })
    assert response.status_code == 200, response.text
    assert response.json()["errors"] == []


def test_story_warns_about_excess_silence(client, fake_llm):
    spec = valid_spec(client)
    spec["blocks"] = [
        spec["blocks"][0],
        {"type": "silence", "duration_ms": 500},
        spec["blocks"][2],
        {"type": "silence", "duration_ms": 500},
    ]
    configure(client, fake_llm, [json.dumps(spec, ensure_ascii=False)])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    response = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": "这是一段足够长的剧情文本，用于测试静音块数量提醒。", "review": False,
    })
    assert response.status_code == 200, response.text
    assert any("静音块过多" in warning for warning in response.json()["warnings"])

    configure(client, fake_llm, [json.dumps(spec, ensure_ascii=False)])
    response = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": "这是一段足够长的剧情文本，用于测试静音块数量提醒。", "review": False,
        "style": "dialogue",
    })
    assert response.status_code == 200, response.text
    assert not any("静音块过多" in warning for warning in response.json()["warnings"])


def test_story_style_prompts(client, fake_llm):
    spec_value = valid_spec(client)
    configure(client, fake_llm, [json.dumps(spec_value, ensure_ascii=False),
                                 json.dumps(spec_value, ensure_ascii=False)])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    story = "旁白：深夜的公交站，雨刚停。女：你不是说六点就到吗？"

    narration = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": story, "review": False, "style": "narration",
    }).json()
    assert narration["style"] == "narration"
    assert "有旁白版" in FakeLLM.requests[0]["messages"][0]["content"]

    dialogue = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": story, "review": False, "style": "dialogue",
    }).json()
    assert dialogue["style"] == "dialogue"
    prompt = FakeLLM.requests[1]["messages"][0]["content"]
    assert "无旁白版" in prompt and "情绪" in prompt
    assert client.get("/api/sessions/" + session["id"] + "/story").json()["style"] == "dialogue"


def test_story_validation_rejects_bad_voice(client, fake_llm):
    bad = valid_spec(client)
    bad["characters"][0]["voice_id"] = "not-a-real-voice"
    configure(client, fake_llm, [json.dumps(bad, ensure_ascii=False)])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    generated = client.post("/api/sessions/%s/story/generate" % session["id"],
                            json={"story_text": "这是一段足够长的剧情文本，用于测试声音校验。", "review": False})
    assert generated.status_code == 200
    assert generated.json()["errors"]

    applied = client.post("/api/sessions/%s/story/apply" % session["id"],
                          json={"spec": bad})
    assert applied.status_code == 422
    assert client.get("/api/sessions/%s/segments" % session["id"]).json() == []


def test_story_review_pass(client, fake_llm):
    spec_value = valid_spec(client)
    reviewed = dict(spec_value)
    reviewed["blocks"] = spec_value["blocks"] + [
        {"type": "speech", "speaker": "旁白", "text": "复核补上的结尾。"}]
    configure(client, fake_llm, [
        json.dumps(spec_value, ensure_ascii=False),
        json.dumps({"issues": ["结尾缺失，已补上"], "spec": reviewed}, ensure_ascii=False),
    ])
    session = client.post("/api/sessions", json={"model": "gpt"}).json()
    response = client.post("/api/sessions/%s/story/generate" % session["id"], json={
        "story_text": "这是一段足够长的剧情文本，用于测试 AI 复核流程。", "review": True,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(FakeLLM.requests) == 2
    assert any("结尾" in warning for warning in result["warnings"])
    assert len(result["spec"]["blocks"]) == 4
