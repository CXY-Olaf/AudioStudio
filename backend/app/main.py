"""Audio Studio backend: FastAPI entry point (port 5302).

Serves the REST API under /api and the static frontend at /, so the browser
talks to a single origin (no cross-port requests)."""

from contextlib import asynccontextmanager
import shutil

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import config, db, scheduler
from .routes import events, llm, meta, segments, sessions, settings, story, tasks, voices


def seed_builtin_voices():
    """Copy demo voices from assets/builtin into data/voices once per name."""
    import uuid
    legacy_renames = {("qwen", "示例音色（内置）"): "示例音色·英（内置）"}
    for model_id, entries in config.BUILTIN_VOICES.items():
        existing = {v["name"]: v for v in db.list_voices(model_id) if v["kind"] == "builtin"}
        for entry in entries:
            if entry["name"] in existing:
                continue
            for (model, old_name), new_name in legacy_renames.items():
                if model == model_id and new_name == entry["name"] and old_name in existing:
                    db.update_voice(existing[old_name]["id"], new_name)
                    existing[new_name] = existing.pop(old_name)
                    break
            if entry["name"] in existing:
                continue
            source = config.ASSETS_DIR / entry["file"]
            if not source.is_file():
                continue
            transcript = entry.get("transcript", "")
            if "transcript_file" in entry:
                transcript_path = config.ASSETS_DIR / entry["transcript_file"]
                transcript = transcript_path.read_text(encoding="utf-8").strip() if transcript_path.is_file() else ""
            voice_id = uuid.uuid4().hex
            relative = "voices/%s.wav" % voice_id
            shutil.copyfile(str(source), str(db.resolve_data_path(relative)))
            db.create_voice(entry["name"], "builtin", model_id, relative, transcript)


def seed_samples():
    """Copy demo clips for the option menus into data/samples once."""
    target = config.DATA_DIR / "samples"
    target.mkdir(parents=True, exist_ok=True)
    for sample in config.SAMPLES:
        source = config.SAMPLES_DIR / sample["file"]
        destination = target / sample["file"]
        if source.is_file() and not destination.exists():
            shutil.copyfile(str(source), str(destination))


@asynccontextmanager
async def lifespan(app):
    config.ensure_dirs()
    for pattern in ("voice-test-*.wav", "qwen-voice-*.wav"):
        for stale in (config.RUNTIME_DIR / "tmp").glob(pattern):
            try:
                stale.unlink()
            except OSError:
                pass
    db.init_schema()
    migrated = db.migrate_legacy_tasks()
    if migrated:
        print("migrated %d legacy audio segments" % migrated, flush=True)
    retired = db.retire_builtin_voices(("Jensen（内置）", "Queen（内置）"))
    if retired:
        print("retired builtin voices: %s" % ", ".join(sorted(set(retired))), flush=True)
    seed_builtin_voices()
    seed_samples()
    db.backup_if_due()
    scheduler.start()
    resumed = scheduler.resume_pending()
    if resumed:
        print("resumed %d interrupted tasks" % resumed, flush=True)
    yield
    await scheduler.stop()
    db.close()


app = FastAPI(title="Audio Studio", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (meta.router, sessions.router, tasks.router, segments.router, story.router,
               llm.router, voices.router, settings.router, events.router):
    app.include_router(router, prefix="/api")

# static UI at the same origin; /api routes above take precedence
app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="frontend")
