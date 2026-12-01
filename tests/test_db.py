"""Database layer: schema, CRUD, cascade, settings, backups."""

import json

from app import config, db


def test_schema_and_seed(client):
    assert config.DB_PATH.exists()
    assert len(db.list_sessions()) >= 0
    builtin = db.find_builtin_voice("gpt")
    assert builtin and builtin["kind"] == "builtin"
    assert db.find_builtin_voice("qwen") is not None


def test_session_crud_and_cascade(client):
    session = db.create_session("测试会话", "gpt")
    assert session["title"] == "测试会话"
    assert db.get_session(session["id"]) is not None

    updated = db.update_session(session["id"], title="改名", pinned=True)
    assert updated["title"] == "改名" and updated["pinned"] == 1

    task = db.create_task(session["id"], "gpt", "hello", "英文", None, {"seed": 42}, 1.0)
    audio = db.attach_audio(task["id"], "audio/%s.wav" % task["id"], 1.5, 24000)
    paths = db.delete_session(session["id"])
    assert audio["file"] in paths
    assert db.get_session(session["id"]) is None
    assert db.get_task(task["id"]) is None
    assert db.get_audio(audio["id"]) is None


def test_task_status_flow(client):
    session = db.create_session("流程", "qwen")
    task = db.create_task(session["id"], "qwen", "你好", "自动", None, {}, 1.0)
    assert task["status"] == "queued"
    db.set_task_status(task["id"], "running", started=db.now())
    db.set_task_status(task["id"], "done", finished=db.now())
    assert db.get_task(task["id"])["status"] == "done"
    db.set_task_status(task["id"], "failed", error="boom")
    assert db.get_task(task["id"])["error"] == "boom"
    db.delete_session(session["id"])


def test_voice_crud(client):
    voice = db.create_voice("我的声音", "personal", "qwen", "voices/x.wav", "今天天气很好")
    assert db.get_voice(voice["id"])["transcript"] == "今天天气很好"
    assert db.update_voice(voice["id"], "新名字")["name"] == "新名字"
    assert db.delete_voice(voice["id"]) == "voices/x.wav"
    assert db.get_voice(voice["id"]) is None


def test_settings_roundtrip(client):
    db.set_setting("speed", "1.5")
    db.set_setting("params", json.dumps({"gpt": {"seed": 7}}))
    stored = db.all_settings()
    assert stored["speed"] == "1.5"
    assert json.loads(stored["params"])["gpt"]["seed"] == 7
    merged = config.load_settings(db)
    assert merged["speed"] == 1.5
    assert merged["params"]["gpt"]["seed"] == 7
    assert merged["params"]["gpt"]["top_k"] == 15  # defaults preserved


def test_backup(client):
    name = db.backup_now()
    assert (config.BACKUPS_DIR / name).exists()
    assert db.backup_if_due() is None  # already backed up today


def test_retire_builtin_voices(client):
    import shutil
    config.VOICES_DIR.mkdir(parents=True, exist_ok=True)
    relative = "voices/retire-test.wav"
    target = db.resolve_data_path(relative)
    shutil.copyfile(str(config.ASSETS_DIR / "gpt_libritts.wav"), str(target))
    voice = db.create_voice("Jensen（内置）", "builtin", "gpt", relative, "")
    retired = db.retire_builtin_voices(("Jensen（内置）", "Queen（内置）"))
    assert "Jensen（内置）" in retired
    assert db.get_voice(voice["id"]) is None
    assert not target.exists()


def test_legacy_task_migration(client):
    session = db.create_session("旧记录", "gpt")
    task = db.create_task(session["id"], "gpt", "旧文字", "英文", None, {"seed": 42}, 1.0)
    db.set_task_status(task["id"], "done", finished=db.now())
    config.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    (config.AUDIO_DIR / ("%s.wav" % task["id"])).write_bytes(b"RIFF")
    db.attach_audio(task["id"], "audio/%s.wav" % task["id"], 1.5, 24000)

    assert db.migrate_legacy_tasks() >= 1
    segments = db.list_segments(session["id"])
    assert len(segments) == 1
    assert segments[0]["text"] == "旧文字" and segments[0]["status"] == "done"
    assert segments[0]["audio_file"].startswith("audio/segment_")
    assert db.resolve_data_path(segments[0]["audio_file"]).exists()

    assert db.migrate_legacy_tasks() == 0  # idempotent
    db.delete_session(session["id"])


def test_resolve_data_path_blocks_escape(client):
    import pytest
    with pytest.raises(ValueError):
        db.resolve_data_path("../studio.db")
