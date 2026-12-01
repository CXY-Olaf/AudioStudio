"""Session CRUD (history) and the task list of one session."""

from fastapi import APIRouter, HTTPException

from .. import db, schemas

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _load_or_404(session_id):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "会话不存在")
    return session


def _delete_files(paths):
    for file_rel in paths:
        try:
            db.resolve_data_path(file_rel).unlink()
        except (OSError, ValueError):
            pass


@router.get("")
def list_sessions(q: str | None = None):
    return db.list_sessions(q)


@router.post("", status_code=201)
def create_session(body: schemas.SessionCreate):
    return db.create_session(body.title, body.model)


@router.get("/{session_id}")
def get_session(session_id: str):
    return _load_or_404(session_id)


@router.patch("/{session_id}")
def update_session(session_id: str, body: schemas.SessionUpdate):
    _load_or_404(session_id)
    if body.model:
        db.update_session(session_id, model=body.model)
    return db.update_session(session_id, title=body.title, pinned=body.pinned,
                            mode=body.mode, story_text=body.story_text)


@router.delete("/{session_id}")
def delete_session(session_id: str):
    _load_or_404(session_id)
    paths = db.delete_session(session_id)
    _delete_files(paths)
    return {"ok": True}


@router.get("/{session_id}/tasks")
def list_session_tasks(session_id: str):
    _load_or_404(session_id)
    return db.list_tasks(session_id)
