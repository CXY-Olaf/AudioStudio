"""Timeline segments, uploads and render composition (mock engine, real ffmpeg)."""

import io
import time
import wave

from app import audio_io, db


def make_wav_bytes(seconds=2.0, rate=24000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = bytearray()
        for i in range(int(rate * seconds)):
            value = int(8000 * ((i % 240) / 120.0 - 1.0))
            frames += value.to_bytes(2, "little", signed=True)
        wav.writeframes(bytes(frames))
    return buffer.getvalue()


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


def new_session(client, model="gpt"):
    return client.post("/api/sessions", json={"model": model}).json()


def test_timeline_wav_render(client):
    session = new_session(client)
    sid = session["id"]

    first = client.post("/api/sessions/%s/segments" % sid,
                        json={"kind": "tts", "text": "第一段测试", "speed": 1.0}).json()
    assert first["kind"] == "tts"
    first = wait_segment(client, first["id"])
    assert first["status"] == "done" and first["audio_file"]

    second = client.post("/api/sessions/%s/segments" % sid,
                         json={"kind": "tts", "text": "第二段测试", "speed": 1.0}).json()
    second = wait_segment(client, second["id"])
    assert second["status"] == "done"

    silence = client.post("/api/sessions/%s/segments" % sid,
                          json={"kind": "silence", "duration_ms": 1200}).json()
    assert silence["kind"] == "silence" and silence["status"] == "done"

    upload = client.post("/api/sessions/%s/segments/upload" % sid,
                         files={"file": ("clip.wav", make_wav_bytes(2.0), "audio/wav")}).json()
    assert upload["kind"] == "audio" and abs(upload["duration"] - 2.0) < 0.05

    order = [silence["id"], first["id"], upload["id"], second["id"]]
    reordered = client.put("/api/sessions/%s/segments/order" % sid, json={"ids": order}).json()
    assert [segment["id"] for segment in reordered] == order

    segments = client.get("/api/sessions/%s/segments" % sid).json()
    assert len(segments) == 4
    expected = 0.0
    for segment in segments:
        if segment["kind"] == "silence":
            expected += segment["duration_ms"] / 1000.0
        else:
            expected += float(segment["duration"])

    render = client.post("/api/sessions/%s/render" % sid,
                         json={"format": "wav", "sample_rate": 32000, "normalize": False}).json()
    render = wait_render(client, render["id"])
    assert render["status"] == "done", render
    assert abs(float(render["duration"]) - expected) < 0.2, (render["duration"], expected)

    response = client.get("/api/renders/%s/file" % render["id"])
    assert response.status_code == 200
    with wave.open(io.BytesIO(response.content), "rb") as wav:
        assert wav.getframerate() == 32000
        assert wav.getnchannels() == 1
        duration = wav.getnframes() / wav.getframerate()
    assert abs(duration - expected) < 0.2


def test_segment_model_switch(client):
    session = new_session(client)
    segment = client.post("/api/sessions/%s/segments" % session["id"],
                          json={"kind": "tts", "text": "模型切换测试", "speed": 1.0}).json()
    segment = wait_segment(client, segment["id"])
    assert segment["status"] == "done"

    qwen_voices = client.get("/api/voices", params={"model": "qwen"}).json()
    builtin = next(voice for voice in qwen_voices
                   if voice["kind"] == "builtin" and (voice.get("transcript") or "").strip())
    updated = client.patch("/api/segments/" + segment["id"], json={
        "model": "qwen", "voice_id": builtin["id"], "language": "中文",
    }).json()
    assert updated["model"] == "qwen"
    assert updated["voice_id"] == builtin["id"]
    assert updated["status"] == "empty"

    client.post("/api/segments/" + segment["id"] + "/synthesize")
    segment = wait_segment(client, segment["id"])
    assert segment["status"] == "done" and segment["model"] == "qwen"


def test_synthesize_all_recovers_stuck_queue(client):
    session = db.create_session("卡住恢复", "gpt")
    segment = db.create_segment(
        session["id"], "tts", text="卡住恢复测试", model="gpt", language="中文",
        params={"text_lang": "zh"}, speed=1.0, status="queued", revision=1)
    db.create_task(session["id"], "gpt", "卡住恢复测试", "中文", None,
                   {"text_lang": "zh"}, 1.0,
                   segment_id=segment["id"], segment_revision=1)

    response = client.post("/api/sessions/%s/synthesize-all" % session["id"])
    assert response.status_code == 202, response.text
    result = response.json()
    assert result["requeued"] == 1 and result["active"] == 0
    assert wait_segment(client, segment["id"])["status"] == "done"
    db.delete_session(session["id"])


def test_mp3_render_and_stale_segment_blocks(client):
    session = new_session(client, "qwen")
    sid = session["id"]

    segment = client.post("/api/sessions/%s/segments" % sid,
                          json={"kind": "tts", "text": "测试 MP3 输出", "speed": 1.0}).json()
    segment = wait_segment(client, segment["id"])
    assert segment["status"] == "done", segment

    empty = new_session(client)
    blocked = client.post("/api/sessions/%s/render" % empty["id"], json={"format": "wav"})
    assert blocked.status_code == 409

    updated = client.patch("/api/segments/" + segment["id"],
                           json={"text": "修改后的文字"}).json()
    assert updated["status"] == "empty"
    blocked = client.post("/api/sessions/%s/render" % sid, json={"format": "mp3"})
    assert blocked.status_code == 409

    queued = client.post("/api/sessions/%s/synthesize-all" % sid).json()
    assert queued["queued"] == 1
    segment = wait_segment(client, segment["id"])
    assert segment["status"] == "done"

    render = client.post("/api/sessions/%s/render" % sid,
                         json={"format": "mp3", "sample_rate": 32000, "normalize": True}).json()
    render = wait_render(client, render["id"])
    assert render["status"] == "done", render
    assert render["file"].endswith(".mp3")

    data = client.get("/api/renders/%s/file" % render["id"]).content
    assert len(data) > 1000
    duration, rate = audio_io.probe_media(db.resolve_data_path(render["file"]))
    assert rate == 32000
    assert abs(duration - float(segment["duration"])) < 0.3
