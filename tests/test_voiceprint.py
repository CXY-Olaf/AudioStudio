"""Voice upload conversion, voice testing, and hidden builtin voices."""

import shutil
import subprocess
import wave

from app import audio_io, config, db


def make_wav_bytes(seconds=4, rate=24000):
    import io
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


def test_voice_upload_converts_mp3_and_tests(client):
    tmp = config.RUNTIME_DIR / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    source = tmp / "upload-source.wav"
    source.write_bytes(make_wav_bytes())
    mp3 = tmp / "upload-source.mp3"
    subprocess.run([str(config.FFMPEG), "-y", "-i", str(source), str(mp3)],
                   check=True, capture_output=True, timeout=120)

    voice = client.post("/api/voices",
                        files={"file": ("recording.mp3", mp3.read_bytes(), "audio/mpeg")},
                        data={"name": "录音测试", "model": "qwen",
                              "transcript": "你好，这是测试录音。"}).json()
    assert voice["audio_path"].endswith(".wav")
    stored = db.resolve_data_path(voice["audio_path"])
    assert stored.is_file()
    duration, rate = audio_io.probe_media(stored)
    assert rate == 32000 and abs(duration - 4) < 0.2

    temp_before = set((config.RUNTIME_DIR / "tmp").glob("voice-test-*.wav"))
    response = client.post("/api/voices/%s/test" % voice["id"],
                           json={"text": "你好，这是声纹测试。", "language": "中文"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("audio/wav")
    assert len(response.content) > 1000
    assert set((config.RUNTIME_DIR / "tmp").glob("voice-test-*.wav")) == temp_before
    assert client.delete("/api/voices/" + voice["id"]).status_code == 200


def test_qwen_generated_voice_preview_can_be_saved_as_reference(client):
    catalog = client.get("/api/voices/qwen/speakers").json()
    assert len(catalog["speakers"]) == 9
    assert "中文" in catalog["languages"]

    text = "你好，这是预设音色的试听文本，用来生成一段参考录音。"
    response = client.post("/api/voices/qwen/preview", json={
        "mode": "custom", "text": text, "language": "中文",
        "speaker": "vivian", "instruct": "温柔一点",
    })
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("audio/wav")
    assert len(response.content) > 1000

    voice = client.post("/api/voices",
                        files={"file": ("generated.wav", response.content, "audio/wav")},
                        data={"name": "预设音色测试", "model": "qwen", "transcript": text}).json()
    assert voice["model"] == "qwen" and voice["kind"] == "personal"
    stored = db.resolve_data_path(voice["audio_path"])
    duration, _ = audio_io.probe_media(stored)
    assert config.VOICE_MIN_SECONDS <= duration <= config.VOICE_MAX_SECONDS

    design = client.post("/api/voices/qwen/preview", json={
        "mode": "design", "text": text, "language": "中文",
        "instruct": "低沉、克制的中年男声",
    })
    assert design.status_code == 200, design.text
    assert client.post("/api/voices/qwen/preview", json={
        "mode": "custom", "text": text, "language": "中文", "speaker": "not-a-speaker",
    }).status_code == 400
    assert client.post("/api/voices/qwen/preview", json={
        "mode": "design", "text": text, "language": "中文",
    }).status_code == 400
    assert client.delete("/api/voices/" + voice["id"]).status_code == 200


def test_hidden_builtin_voice_is_not_selectable(client):
    relative = "voices/hidden-test.wav"
    target = db.resolve_data_path(relative)
    shutil.copyfile(str(config.ASSETS_DIR / "qwen_example.wav"), str(target))
    voice = db.create_voice("示例音色·中（内置）", "builtin", "qwen", relative, "测试")
    assert voice["id"] not in {item["id"] for item in db.list_voices()}
    assert db.get_voice(voice["id"]) is not None
    fallback = db.find_builtin_voice("qwen")
    assert fallback is None or fallback["name"] != "示例音色·中（内置）"
    db.delete_voice(voice["id"])
    target.unlink(missing_ok=True)
