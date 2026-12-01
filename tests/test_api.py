"""REST API tests with the mock engine (fast, no GPU)."""

import time
import wave

from app import config


def wait_task(client, task_id, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = client.get("/api/tasks/" + task_id).json()
        if task["status"] in ("done", "failed"):
            return task
        time.sleep(0.1)
    raise AssertionError("task did not finish in time")


def make_wav(path, seconds=4, rate=24000):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = bytearray()
        for i in range(rate * seconds):
            value = int(32767 * 0.4 * (i % 200) / 200)
            frames += value.to_bytes(2, "little", signed=True)
        wav.writeframes(bytes(frames))


def test_health_and_models(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["mock"] is True
    models = client.get("/api/models").json()
    assert {m["id"] for m in models} == {"gpt", "qwen"}
    samples = client.get("/api/samples").json()
    assert len(samples) == 5 and all(s["available"] for s in samples)
    assert client.get("/api/samples/gpt_en/file").status_code == 200
    assert client.get("/api/samples/nope/file").status_code == 404


def test_voices_seeded(client):
    voices = client.get("/api/voices").json()
    assert {v["kind"] for v in voices} == {"builtin"}
    assert {v["model"] for v in voices} == {"gpt", "qwen"}


def test_full_synthesis_flow(client):
    session = client.post("/api/sessions", json={"title": "API 流程", "model": "gpt"}).json()
    task = client.post("/api/sessions/%s/tasks" % session["id"],
                       json={"text": "Hello from the test.", "language": "英文", "speed": 1.0}).json()
    assert task["status"] == "queued"
    done = wait_task(client, task["id"])
    assert done["status"] == "done", done
    assert done["audio"]["duration"] > 0
    response = client.get("/api/audio/" + done["audio"]["id"])
    assert response.status_code == 200 and len(response.content) > 1000

    # regenerate
    again = client.post("/api/tasks/%s/regenerate" % task["id"]).json()
    done_again = wait_task(client, again["id"])
    assert done_again["status"] == "done"

    # delete one task, then the session
    assert client.delete("/api/tasks/" + again["id"]).json()["ok"]
    assert client.get("/api/tasks/" + again["id"]).status_code == 404
    tasks = client.get("/api/sessions/%s/tasks" % session["id"]).json()
    assert len(tasks) == 1
    assert client.delete("/api/sessions/" + session["id"]).json()["ok"]
    assert client.get("/api/sessions/" + session["id"]).status_code == 404


def test_task_validation(client):
    session = client.post("/api/sessions", json={"model": "qwen"}).json()
    assert client.post("/api/sessions/%s/tasks" % session["id"], json={"text": ""}).status_code == 422
    assert client.post("/api/sessions/%s/tasks" % session["id"],
                       json={"text": "x", "language": "法语"}).status_code == 400
    assert client.post("/api/sessions/%s/tasks" % session["id"],
                       json={"text": "x", "params": {"bogus": 1}}).status_code == 400
    client.delete("/api/sessions/" + session["id"])


def test_qwen_without_transcript_rejected(client):
    session = client.post("/api/sessions", json={"model": "qwen"}).json()
    # builtin qwen voice has a transcript, so supply a personal voice without one
    wav = config.RUNTIME_DIR / "tmp" / "novoice.wav"
    make_wav(wav)
    with wav.open("rb") as stream:
        upload = client.post("/api/voices",
                             files={"file": ("novoice.wav", stream, "audio/wav")},
                             data={"name": "无转写", "model": "qwen", "transcript": ""})
    assert upload.status_code == 201
    response = client.post("/api/sessions/%s/tasks" % session["id"],
                           json={"text": "x", "voice_id": upload.json()["id"]})
    assert response.status_code == 400
    client.delete("/api/sessions/" + session["id"])


def test_voice_upload_validation(client):
    wav = config.RUNTIME_DIR / "tmp" / "short.wav"
    make_wav(wav, seconds=1)
    with wav.open("rb") as stream:
        assert client.post("/api/voices",
                           files={"file": ("short.wav", stream, "audio/wav")},
                           data={"name": "太短", "model": "gpt"}).status_code == 400
    with wav.open("rb") as stream:
        assert client.post("/api/voices",
                           files={"file": ("short.txt", stream, "text/plain")},
                           data={"name": "不是音频", "model": "gpt"}).status_code == 400


def test_voice_lifecycle(client):
    wav = config.RUNTIME_DIR / "tmp" / "voice.wav"
    make_wav(wav)
    with wav.open("rb") as stream:
        voice = client.post("/api/voices",
                            files={"file": ("voice.wav", stream, "audio/wav")},
                            data={"name": "新声音", "model": "gpt", "transcript": "abc"}).json()
    assert client.get("/api/voices/%s/file" % voice["id"]).status_code == 200
    renamed = client.patch("/api/voices/" + voice["id"], json={"name": "换名"}).json()
    assert renamed["name"] == "换名"
    builtin = next(v for v in client.get("/api/voices").json() if v["kind"] == "builtin")
    assert client.delete("/api/voices/" + builtin["id"]).status_code == 400
    assert client.delete("/api/voices/" + voice["id"]).json()["ok"]
    assert voice["id"] not in {v["id"] for v in client.get("/api/voices").json()}


def test_settings_api(client):
    updated = client.put("/api/settings", json={"values": {"speed": 1.3, "autoplay": True}}).json()
    assert updated["speed"] == 1.3 and updated["autoplay"] is True
    assert client.put("/api/settings", json={"values": {"bogus": 1}}).status_code == 400
    assert client.put("/api/settings", json={"values": {"default_model": "nope"}}).status_code == 400


def test_help_and_backup(client):
    index = client.get("/api/help").json()
    assert "pages" in index
    assert client.get("/api/help/definitely-not-a-page").status_code == 404
    backup = client.post("/api/backup").json()
    assert backup["ok"] is True and backup["file"].endswith(".db")


def test_sessions_search_and_pin(client):
    client.post("/api/sessions", json={"title": "甲会话", "model": "gpt"})
    client.post("/api/sessions", json={"title": "乙会话", "model": "qwen"})
    found = client.get("/api/sessions", params={"q": "甲"}).json()
    assert len(found) == 1 and found[0]["title"] == "甲会话"
    pinned = client.patch("/api/sessions/" + found[0]["id"], json={"pinned": True}).json()
    assert pinned["pinned"] == 1
    assert client.patch("/api/sessions/" + found[0]["id"], json={"model": "bogus"}).status_code == 422
    for session in client.get("/api/sessions").json():
        client.delete("/api/sessions/" + session["id"])
