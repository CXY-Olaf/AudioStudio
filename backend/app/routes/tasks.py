"""Task submission, status, regenerate, delete, and audio file serving."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import db, scheduler, schemas
from ..tts_params import build_synthesis

router = APIRouter(tags=["tasks"])


def _load_or_404(task_id):
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return task


def _delete_files(paths):
    for file_rel in paths:
        try:
            db.resolve_data_path(file_rel).unlink()
        except (OSError, ValueError):
            pass


@router.post("/sessions/{session_id}/tasks", status_code=201)
async def create_task(session_id: str, body: schemas.TaskCreate):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "会话不存在")
    model, language, voice, params, speed = build_synthesis(
        session, body.language, body.voice_id, body.params, body.speed)
    task = db.create_task(session_id, model, body.text, language, voice["id"], params, speed)
    if session["title"] in ("", "新会话", "新项目"):
        db.update_session(session_id, title=body.text[:24])
    scheduler.submit(task["id"])
    return task


@router.get("/tasks/{task_id}")
def get_task(task_id: str):
    return _load_or_404(task_id)


@router.post("/tasks/{task_id}/regenerate", status_code=201)
async def regenerate_task(task_id: str):
    original = _load_or_404(task_id)
    task = db.create_task(original["session_id"], original["model"], original["text"],
                          original["language"], original["voice_id"],
                          original["params"], original.get("speed") or 1.0)
    scheduler.submit(task["id"])
    return task


@router.delete("/tasks/{task_id}")
def delete_task(task_id: str):
    _load_or_404(task_id)
    paths = db.delete_task(task_id)
    _delete_files(paths)
    return {"ok": True}


@router.get("/audio/{audio_id}")
def get_audio_file(audio_id: str):
    audio = db.get_audio(audio_id)
    if not audio:
        raise HTTPException(404, "音频不存在")
    path = db.resolve_data_path(audio["file"])
    if not path.is_file():
        raise HTTPException(404, "音频文件缺失")
    return FileResponse(str(path), media_type="audio/wav", filename=path.name)
