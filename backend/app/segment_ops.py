"""Shared timeline segment operations used by routes and story mode."""

from . import db, scheduler


def enqueue_segment(segment):
    task = db.create_task(
        segment["session_id"], segment["model"], segment["text"], segment["language"],
        segment["voice_id"], segment["params"], segment["speed"],
        segment_id=segment["id"], segment_revision=segment["revision"])
    db.update_segment(segment["id"], status="queued", error=None)
    scheduler.submit(task["id"])
    scheduler.push_segment(segment["id"])
    return task


def delete_segment_and_files(segment):
    db.delete_segment(segment["id"])
    for key in ("audio_file", "source_file"):
        relative = segment.get(key)
        if relative:
            try:
                db.resolve_data_path(relative).unlink()
            except (OSError, ValueError):
                pass
    if segment.get("source_file"):
        db.delete_upload_by_file(segment["source_file"])
