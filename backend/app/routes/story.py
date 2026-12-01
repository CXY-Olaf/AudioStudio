"""Story mode: story text, AI storyboard generation, and applying it."""

import json

from fastapi import APIRouter, HTTPException

from .. import db, llm_config, schemas, story
from ..llm_client import LLMError

router = APIRouter(tags=["story"])


def _session_or_404(session_id):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "项目不存在")
    return session


def _stored_spec(session):
    if not session.get("story_spec"):
        return None
    try:
        return json.loads(session["story_spec"])
    except (ValueError, TypeError):
        return None


@router.get("/sessions/{session_id}/story")
def get_story(session_id: str):
    session = _session_or_404(session_id)
    return {
        "mode": session.get("mode") or "normal",
        "story_text": session.get("story_text") or "",
        "spec": _stored_spec(session),
        "style": session.get("story_style") or "narration",
        "llm": llm_config.public(),
    }


@router.put("/sessions/{session_id}/story")
def save_story(session_id: str, body: schemas.StorySave):
    _session_or_404(session_id)
    db.update_session(session_id, story_text=body.story_text, mode=body.mode)
    return get_story(session_id)


@router.post("/sessions/{session_id}/story/generate")
def generate_story(session_id: str, body: schemas.StoryGenerate):
    session = _session_or_404(session_id)
    text = (body.story_text or "").strip() or (session.get("story_text") or "").strip()
    if not text:
        raise HTTPException(400, "请先输入剧情文本。")
    if not llm_config.configured():
        raise HTTPException(409, "请先在「设置 → AI 接口」填写 DeepSeek 接口与 API Key。")
    db.update_session(session_id, story_text=text, mode="story", story_style=body.style)
    try:
        result = story.generate(session, text, review=body.review, style=body.style)
    except LLMError as exc:
        raise HTTPException(502, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.update_session(session_id, story_spec=json.dumps(result["spec"], ensure_ascii=False))
    return result


@router.post("/sessions/{session_id}/story/apply")
def apply_story(session_id: str, body: schemas.StoryApply):
    session = _session_or_404(session_id)
    try:
        result = story.apply_spec(session, body.spec,
                                  replace=body.replace,
                                  auto_synthesize=body.auto_synthesize)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return result
