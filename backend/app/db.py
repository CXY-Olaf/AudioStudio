"""SQLite data layer: schema, CRUD, daily backups.

All user data lives in data/ (see config). Connections are short, serialized by
a module lock; WAL mode keeps reads and writes cheap. File paths stored in the
database are relative to DATA_DIR.
"""

import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
import uuid

from . import config

_conn = None
_lock = threading.Lock()


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _new_id():
    return uuid.uuid4().hex


def connect():
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.execute("PRAGMA synchronous=NORMAL")
    return _conn


def close():
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def execute(sql, params=()):
    with _lock:
        cursor = connect().execute(sql, params)
        connect().commit()
        return cursor


def query(sql, params=()):
    with _lock:
        rows = connect().execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '新项目',
    model TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'normal',
    story_text TEXT NOT NULL DEFAULT '',
    story_spec TEXT NOT NULL DEFAULT '',
    story_style TEXT NOT NULL DEFAULT 'narration',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    text TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT '',
    voice_id TEXT,
    params TEXT NOT NULL DEFAULT '{}',
    speed REAL NOT NULL DEFAULT 1.0,
    status TEXT NOT NULL DEFAULT 'queued',
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS audios (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    file TEXT NOT NULL,
    duration REAL NOT NULL,
    sample_rate INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS voices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'personal',
    model TEXT NOT NULL,
    audio_path TEXT NOT NULL,
    transcript TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS segments (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'tts',
    text TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    voice_id TEXT,
    language TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    speed REAL NOT NULL DEFAULT 1.0,
    duration_ms INTEGER,
    source_file TEXT,
    trim_start REAL NOT NULL DEFAULT 0,
    trim_end REAL,
    status TEXT NOT NULL DEFAULT 'empty',
    error TEXT,
    audio_file TEXT,
    duration REAL,
    sample_rate INTEGER,
    content_hash TEXT,
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    file TEXT NOT NULL,
    original_name TEXT NOT NULL DEFAULT '',
    duration REAL NOT NULL DEFAULT 0,
    sample_rate INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS renders (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    file TEXT NOT NULL,
    format TEXT NOT NULL DEFAULT 'wav',
    sample_rate INTEGER NOT NULL DEFAULT 32000,
    duration REAL NOT NULL DEFAULT 0,
    settings TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    error TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_session ON tasks(session_id);
CREATE INDEX IF NOT EXISTS idx_voices_model ON voices(model);
CREATE INDEX IF NOT EXISTS idx_segments_session ON segments(session_id, position);
CREATE INDEX IF NOT EXISTS idx_renders_session ON renders(session_id, created_at);
"""


def init_schema():
    with _lock:
        connection = connect()
        connection.executescript(SCHEMA)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(tasks)")}
        if "segment_id" not in columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN segment_id TEXT")
        if "segment_revision" not in columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN segment_revision INTEGER")
        session_columns = {row["name"] for row in connection.execute("PRAGMA table_info(sessions)")}
        for name, ddl in (
            ("mode", "TEXT NOT NULL DEFAULT 'normal'"),
            ("story_text", "TEXT NOT NULL DEFAULT ''"),
            ("story_spec", "TEXT NOT NULL DEFAULT ''"),
            ("story_style", "TEXT NOT NULL DEFAULT 'narration'"),
        ):
            if name not in session_columns:
                connection.execute("ALTER TABLE sessions ADD COLUMN %s %s" % (name, ddl))
        connection.commit()


# ---------- backups ----------

def _prune_backups():
    files = sorted(config.BACKUPS_DIR.glob("studio-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in files[config.BACKUP_KEEP:]:
        try:
            stale.unlink()
        except OSError:
            pass


def backup_now():
    """Copy the live database into data/backups; daily backups overwrite, manual ones are timestamped."""
    config.BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        source = connect()
        source.commit()
        name = "studio-%s.db" % datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = sqlite3.connect(str(config.BACKUPS_DIR / name))
        try:
            source.backup(destination)
        finally:
            destination.close()
    _prune_backups()
    return name


def backup_if_due():
    daily = "studio-%s.db" % datetime.now().strftime("%Y%m%d")
    if not (config.BACKUPS_DIR / daily).exists():
        with _lock:
            source = connect()
            source.commit()
            destination = sqlite3.connect(str(config.BACKUPS_DIR / daily))
            try:
                source.backup(destination)
            finally:
                destination.close()
        _prune_backups()
        return daily
    return None


def backup_files():
    return sorted((p.name for p in config.BACKUPS_DIR.glob("studio-*.db")), reverse=True)


# ---------- sessions ----------

def list_sessions(search=None):
    sql = "SELECT * FROM sessions"
    params = ()
    if search:
        sql += " WHERE title LIKE ?"
        params = ("%" + search + "%",)
    sql += " ORDER BY pinned DESC, updated_at DESC"
    return query(sql, params)


def create_session(title, model):
    session_id = _new_id()
    stamp = now()
    execute("INSERT INTO sessions (id, title, model, created_at, updated_at) VALUES (?,?,?,?,?)",
            (session_id, title or "新项目", model, stamp, stamp))
    return query_one("SELECT * FROM sessions WHERE id=?", (session_id,))


def get_session(session_id):
    return query_one("SELECT * FROM sessions WHERE id=?", (session_id,))


def update_session(session_id, title=None, pinned=None, model=None, mode=None,
                   story_text=None, story_spec=None, story_style=None):
    fields, params = [], []
    if title is not None:
        fields.append("title=?")
        params.append(title)
    if pinned is not None:
        fields.append("pinned=?")
        params.append(1 if pinned else 0)
    if model is not None:
        fields.append("model=?")
        params.append(model)
    if mode is not None:
        fields.append("mode=?")
        params.append(mode)
    if story_text is not None:
        fields.append("story_text=?")
        params.append(story_text)
    if story_spec is not None:
        fields.append("story_spec=?")
        params.append(story_spec)
    if story_style is not None:
        fields.append("story_style=?")
        params.append(story_style)
    if fields:
        fields.append("updated_at=?")
        params.append(now())
        params.append(session_id)
        execute("UPDATE sessions SET %s WHERE id=?" % ", ".join(fields), params)
    return get_session(session_id)


def touch_session(session_id):
    execute("UPDATE sessions SET updated_at=? WHERE id=?", (now(), session_id))


def delete_session(session_id):
    paths = query("SELECT file FROM audios WHERE task_id IN (SELECT id FROM tasks WHERE session_id=?)",
                  (session_id,))
    paths += query("SELECT audio_file AS file FROM segments WHERE session_id=? AND audio_file IS NOT NULL",
                   (session_id,))
    paths += query("SELECT source_file AS file FROM segments WHERE session_id=? AND source_file IS NOT NULL",
                   (session_id,))
    paths += query("SELECT file FROM uploads WHERE session_id=?", (session_id,))
    paths += query("SELECT file FROM renders WHERE session_id=?", (session_id,))
    execute("DELETE FROM sessions WHERE id=?", (session_id,))
    return sorted({row["file"] for row in paths if row.get("file")})


# ---------- tasks ----------

def list_tasks(session_id):
    rows = query("SELECT * FROM tasks WHERE session_id=? ORDER BY created_at ASC", (session_id,))
    for row in rows:
        row["audio"] = query_one("SELECT * FROM audios WHERE task_id=?", (row["id"],))
        row["params"] = _decode_json(row.get("params"))
    return rows


def create_task(session_id, model, text, language, voice_id, params, speed,
                segment_id=None, segment_revision=None):
    task_id = _new_id()
    execute(
        "INSERT INTO tasks (id, session_id, model, text, language, voice_id, params, speed,"
        " status, segment_id, segment_revision, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,'queued',?,?,?)",
        (task_id, session_id, model, text, language or "", voice_id, _encode_json(params), speed,
         segment_id, segment_revision, now()))
    touch_session(session_id)
    return get_task(task_id)


def pending_tasks():
    return query("SELECT * FROM tasks WHERE status IN ('queued','running') ORDER BY created_at ASC")


def pending_tasks_for_segment(segment_id):
    return query("SELECT * FROM tasks WHERE segment_id=? AND status IN ('queued','running')",
                 (segment_id,))


def get_task(task_id):
    row = query_one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if row:
        row["audio"] = query_one("SELECT * FROM audios WHERE task_id=?", (task_id,))
        row["params"] = _decode_json(row.get("params"))
    return row


def set_task_status(task_id, status, error=None, started=None, finished=None):
    fields = ["status=?"]
    params = [status]
    if error is not None:
        fields.append("error=?")
        params.append(error)
    if started:
        fields.append("started_at=?")
        params.append(started)
    if finished:
        fields.append("finished_at=?")
        params.append(finished)
    params.append(task_id)
    execute("UPDATE tasks SET %s WHERE id=?" % ", ".join(fields), params)


def delete_task(task_id):
    paths = query("SELECT file FROM audios WHERE task_id=?", (task_id,))
    row = query_one("SELECT session_id FROM tasks WHERE id=?", (task_id,))
    execute("DELETE FROM tasks WHERE id=?", (task_id,))
    if row:
        touch_session(row["session_id"])
    return [p["file"] for p in paths]


def attach_audio(task_id, file_rel, duration, sample_rate):
    audio_id = _new_id()
    execute("INSERT INTO audios (id, task_id, file, duration, sample_rate, created_at) VALUES (?,?,?,?,?,?)",
            (audio_id, task_id, file_rel, duration, sample_rate, now()))
    return query_one("SELECT * FROM audios WHERE id=?", (audio_id,))


def get_audio(audio_id):
    return query_one("SELECT * FROM audios WHERE id=?", (audio_id,))


# ---------- voices ----------

def list_voices(model=None):
    if model:
        rows = query("SELECT * FROM voices WHERE model=? ORDER BY kind DESC, created_at ASC", (model,))
    else:
        rows = query("SELECT * FROM voices ORDER BY kind DESC, created_at ASC")
    hidden = config.HIDDEN_VOICE_NAMES
    return [row for row in rows if row["name"] not in hidden]


def get_voice(voice_id):
    return query_one("SELECT * FROM voices WHERE id=?", (voice_id,))


def retire_builtin_voices(names):
    """Remove obsolete builtin voices unless a timeline block or storyboard uses them."""
    retired = []
    for name in names:
        for voice in query("SELECT * FROM voices WHERE kind='builtin' AND name=?", (name,)):
            if query_one("SELECT 1 FROM segments WHERE voice_id=? LIMIT 1", (voice["id"],)):
                continue
            if query_one("SELECT 1 FROM sessions WHERE story_spec LIKE ? LIMIT 1",
                         ("%" + voice["id"] + "%",)):
                continue
            execute("DELETE FROM voices WHERE id=?", (voice["id"],))
            try:
                resolve_data_path(voice["audio_path"]).unlink()
            except (OSError, ValueError):
                pass
            retired.append(name)
    return retired


def create_voice(name, kind, model, file_rel, transcript):
    voice_id = _new_id()
    execute("INSERT INTO voices (id, name, kind, model, audio_path, transcript, created_at) VALUES (?,?,?,?,?,?,?)",
            (voice_id, name, kind, model, file_rel, transcript, now()))
    return get_voice(voice_id)


def update_voice(voice_id, name):
    execute("UPDATE voices SET name=? WHERE id=?", (name, voice_id))
    return get_voice(voice_id)


def delete_voice(voice_id):
    row = query_one("SELECT audio_path FROM voices WHERE id=?", (voice_id,))
    execute("DELETE FROM voices WHERE id=?", (voice_id,))
    return row["audio_path"] if row else None


def find_builtin_voice(model):
    hidden = config.HIDDEN_VOICE_NAMES
    for row in query("SELECT * FROM voices WHERE model=? AND kind='builtin' ORDER BY created_at ASC",
                     (model,)):
        if row["name"] not in hidden:
            return row
    return None


# ---------- segments (timeline blocks) ----------

SEGMENT_FIELDS = {
    "position", "kind", "text", "model", "voice_id", "language", "params", "speed",
    "duration_ms", "source_file", "trim_start", "trim_end", "status", "error",
    "audio_file", "duration", "sample_rate", "content_hash", "revision",
}


def list_segments(session_id):
    rows = query("SELECT * FROM segments WHERE session_id=? ORDER BY position ASC, created_at ASC",
                 (session_id,))
    for row in rows:
        row["params"] = _decode_json(row.get("params"))
    return rows


def get_segment(segment_id):
    row = query_one("SELECT * FROM segments WHERE id=?", (segment_id,))
    if row:
        row["params"] = _decode_json(row.get("params"))
    return row


def create_segment(session_id, kind, **fields):
    segment_id = _new_id()
    stamp = now()
    row = query_one("SELECT COALESCE(MAX(position), -1) AS p FROM segments WHERE session_id=?",
                    (session_id,))
    columns = {
        "id": segment_id,
        "session_id": session_id,
        "position": (row["p"] if row else -1) + 1,
        "kind": kind,
        "created_at": stamp,
        "updated_at": stamp,
    }
    for key, value in fields.items():
        if key in SEGMENT_FIELDS:
            columns[key] = _encode_json(value) if key == "params" else value
    execute("INSERT INTO segments (%s) VALUES (%s)"
            % (", ".join(columns), ", ".join("?" for _ in columns)),
            tuple(columns.values()))
    touch_session(session_id)
    return get_segment(segment_id)


def update_segment(segment_id, **fields):
    updates, params = [], []
    for key, value in fields.items():
        if key not in SEGMENT_FIELDS:
            continue
        updates.append("%s=?" % key)
        params.append(_encode_json(value) if key == "params" else value)
    if updates:
        updates.append("updated_at=?")
        params.append(now())
        params.append(segment_id)
        execute("UPDATE segments SET %s WHERE id=?" % ", ".join(updates), params)
    segment = get_segment(segment_id)
    if segment:
        touch_session(segment["session_id"])
    return segment


def delete_segment(segment_id):
    row = get_segment(segment_id)
    if row:
        execute("DELETE FROM segments WHERE id=?", (segment_id,))
        touch_session(row["session_id"])
    return row


def migrate_legacy_tasks():
    """One-time: turn finished legacy chat tasks into timeline segments.

    Sessions that already have segments are untouched. The audio file is copied
    so deleting a segment never touches the original task audio.
    """
    migrated = 0
    for session in query("SELECT id, updated_at FROM sessions"):
        existing = query_one("SELECT id FROM segments WHERE session_id=? LIMIT 1",
                             (session["id"],))
        if existing:
            continue
        rows = query(
            "SELECT t.text, t.model, t.voice_id, t.language, t.params, t.speed,"
            " a.file, a.duration, a.sample_rate"
            " FROM tasks t JOIN audios a ON a.task_id=t.id"
            " WHERE t.session_id=? AND t.status='done' ORDER BY t.created_at ASC",
            (session["id"],))
        copied = 0
        for row in rows:
            source = (config.DATA_DIR / row["file"]).resolve()
            if not source.is_file():
                continue
            segment_id = _new_id()
            relative = "audio/segment_%s.wav" % segment_id
            shutil.copyfile(str(source), str((config.DATA_DIR / relative).resolve()))
            create_segment(
                session["id"], "tts", text=row["text"], model=row["model"],
                voice_id=row["voice_id"], language=row["language"],
                params=_decode_json(row["params"]), speed=row["speed"],
                status="done", audio_file=relative, duration=row["duration"],
                sample_rate=row["sample_rate"], revision=1)
            copied += 1
            migrated += 1
        if copied:
            execute("UPDATE sessions SET updated_at=? WHERE id=?",
                    (session["updated_at"], session["id"]))
    return migrated


def reorder_segments(session_id, ordered_ids):
    stamp = now()
    with _lock:
        connection = connect()
        for position, segment_id in enumerate(ordered_ids):
            connection.execute(
                "UPDATE segments SET position=?, updated_at=? WHERE id=? AND session_id=?",
                (position, stamp, segment_id, session_id))
        connection.commit()
    touch_session(session_id)


# ---------- uploads ----------

def create_upload(session_id, file_rel, original_name, duration, sample_rate):
    upload_id = _new_id()
    execute("INSERT INTO uploads (id, session_id, file, original_name, duration, sample_rate, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (upload_id, session_id, file_rel, original_name, duration, sample_rate, now()))
    return query_one("SELECT * FROM uploads WHERE id=?", (upload_id,))


def get_upload(upload_id):
    return query_one("SELECT * FROM uploads WHERE id=?", (upload_id,))


def delete_upload_by_file(file_rel):
    execute("DELETE FROM uploads WHERE file=?", (file_rel,))


# ---------- renders ----------

def create_render(session_id, fmt, sample_rate, settings):
    render_id = _new_id()
    file_rel = "exports/render_%s.%s" % (render_id, fmt)
    execute("INSERT INTO renders (id, session_id, file, format, sample_rate, settings, status, created_at)"
            " VALUES (?,?,?,?,?,?,'queued',?)",
            (render_id, session_id, file_rel, fmt, sample_rate, _encode_json(settings), now()))
    return get_render(render_id)


def get_render(render_id):
    row = query_one("SELECT * FROM renders WHERE id=?", (render_id,))
    if row:
        row["settings"] = _decode_json(row.get("settings"))
    return row


def list_renders(session_id):
    rows = query("SELECT * FROM renders WHERE session_id=? ORDER BY created_at DESC", (session_id,))
    for row in rows:
        row["settings"] = _decode_json(row.get("settings"))
    return rows


def set_render_status(render_id, status, duration=None, error=None):
    fields, params = ["status=?"], [status]
    if duration is not None:
        fields.append("duration=?")
        params.append(duration)
    if error is not None:
        fields.append("error=?")
        params.append(error)
    if status in ("done", "failed"):
        fields.append("finished_at=?")
        params.append(now())
    params.append(render_id)
    execute("UPDATE renders SET %s WHERE id=?" % ", ".join(fields), params)
    return get_render(render_id)


# ---------- settings ----------

def all_settings():
    return {row["key"]: row["value"] for row in query("SELECT key, value FROM settings")}


def set_setting(key, value):
    execute("INSERT INTO settings (key, value, updated_at) VALUES (?,?,?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, now()))


# ---------- helpers ----------

def _encode_json(value):
    import json
    return json.dumps(value if value is not None else {}, ensure_ascii=False)


def _decode_json(value):
    import json
    try:
        return json.loads(value) if value else {}
    except (TypeError, ValueError):
        return {}


def resolve_data_path(file_rel):
    path = (config.DATA_DIR / file_rel).resolve()
    if not path.is_relative_to(config.DATA_DIR):
        raise ValueError("Refusing path outside data directory: %s" % file_rel)
    return path
