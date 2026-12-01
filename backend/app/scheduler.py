"""Task queue, dispatch loop, SSE broadcasting and engine idle handling.

One GPU is shared by both engines, so tasks run strictly one at a time in FIFO
order. Every status change is persisted to the database and pushed to SSE
subscribers.
"""

import asyncio
import json

from . import config, db, engines

_queue: asyncio.Queue = None
_subscribers: set = set()
_started = False
_inflight: set = set()


def start():
    global _queue, _started
    if _started:
        return
    _queue = asyncio.Queue()
    asyncio.get_running_loop().create_task(_dispatch_loop())
    asyncio.get_running_loop().create_task(_idle_monitor())
    _started = True


def submit(task_id):
    if _queue is None:
        raise RuntimeError("scheduler not started")
    _inflight.add(task_id)
    _queue.put_nowait(task_id)


def is_inflight(task_id):
    return task_id in _inflight


def resume_pending(queue=None):
    """Re-queue work interrupted by the previous shutdown.

    A running task is safe to rerun (audio is written at the end). Tasks whose
    segment was deleted or edited are cancelled instead of wasting GPU time.
    Legacy chat tasks without a timeline block are cancelled.
    """
    target = queue if queue is not None else _queue
    if target is None:
        return 0
    resumed = 0
    for task in db.pending_tasks():
        segment_id = task.get("segment_id")
        if not segment_id:
            db.set_task_status(task["id"], "failed", error="应用重启，旧任务已取消")
            continue
        segment = db.get_segment(segment_id)
        if segment is None:
            db.set_task_status(task["id"], "failed", error="段落已删除，任务取消")
            continue
        revision = task.get("segment_revision")
        if revision is not None and segment["revision"] != revision:
            db.set_task_status(task["id"], "failed", error="段落已修改，旧任务取消")
            continue
        db.set_task_status(task["id"], "queued")
        db.update_segment(segment_id, status="queued", error=None)
        push_segment(segment_id)
        target.put_nowait(task["id"])
        if target is _queue:
            _inflight.add(task["id"])
        resumed += 1
    return resumed


def queued_count():
    return _queue.qsize() if _queue else 0


async def stop():
    global _started
    _started = False
    engines.stop_all()


# ---------- SSE ----------

def subscribe():
    queue = asyncio.Queue(maxsize=64)
    _subscribers.add(queue)
    return queue


def unsubscribe(queue):
    _subscribers.discard(queue)


def _broadcast(event):
    data = json.dumps(event, ensure_ascii=False)
    for queue in list(_subscribers):
        try:
            queue.put_nowait(data)
        except asyncio.QueueFull:
            pass


def _push_task(task_id):
    task = db.get_task(task_id)
    if task:
        _broadcast({"type": "task", "task": task})


def _push_session(session_id):
    session = db.get_session(session_id)
    if session:
        _broadcast({"type": "session", "session": session})


def push_segment(segment_id):
    segment = db.get_segment(segment_id)
    if segment:
        _broadcast({"type": "segment", "segment": segment})


def push_render(render_id):
    render = db.get_render(render_id)
    if render:
        _broadcast({"type": "render", "render": render})


def _matching_segment(task):
    """The task's segment, or None when absent or superseded by a newer edit."""
    segment_id = task.get("segment_id")
    if not segment_id:
        return None
    segment = db.get_segment(segment_id)
    if not segment:
        return None
    revision = task.get("segment_revision")
    if revision is not None and segment["revision"] != revision:
        return None
    return segment


# ---------- dispatch ----------

async def _dispatch_loop():
    while _started:
        task_id = await _queue.get()
        try:
            task = db.get_task(task_id)
            if not task or task["status"] != "queued":
                continue
            if task.get("segment_id") and _matching_segment(task) is None:
                db.set_task_status(task["id"], "failed", error="段落已修改，旧任务取消")
                _push_task(task["id"])
                continue
            await _run_task(task)
        finally:
            _inflight.discard(task_id)


async def _run_task(task):
    db.set_task_status(task["id"], "running", started=db.now())
    segment = _matching_segment(task)
    if segment:
        db.update_segment(segment["id"], status="running", error=None)
        push_segment(segment["id"])
    _push_task(task["id"])
    try:
        params = dict(task["params"])
        params["text"] = task["text"]
        speed = float(task.get("speed") or 1.0)
        raw_path = config.RUNTIME_DIR / "jobs" / (task["id"] + "_raw.wav")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        rate, _ = await asyncio.to_thread(engines.synthesize, task["model"], params, raw_path)
        final_rel = "audio/%s.wav" % task["id"]
        final_path = db.resolve_data_path(final_rel)
        duration = await asyncio.to_thread(_finish_audio, str(raw_path), str(final_path), speed)
        try:
            raw_path.unlink()
        except OSError:
            pass
        db.attach_audio(task["id"], final_rel, duration, rate)
        db.set_task_status(task["id"], "done", finished=db.now())
        segment = _matching_segment(task)
        if segment:
            db.update_segment(segment["id"], status="done", audio_file=final_rel,
                              duration=duration, sample_rate=rate, error=None)
            push_segment(segment["id"])
        _push_session(task["session_id"])
    except Exception as exc:
        try:
            (config.RUNTIME_DIR / "jobs" / (task["id"] + "_raw.wav")).unlink()
        except OSError:
            pass
        db.set_task_status(task["id"], "failed", error=str(exc), finished=db.now())
        segment = _matching_segment(task)
        if segment:
            db.update_segment(segment["id"], status="failed", error=str(exc))
            push_segment(segment["id"])
    _push_task(task["id"])


def _finish_audio(source, target, speed):
    from . import audio_io
    return audio_io.apply_speed(source, target, speed)


# ---------- idle ----------

async def _idle_monitor():
    while _started:
        await asyncio.sleep(60)
        for model_id in list(config.ENGINES):
            if engines.idle_seconds(model_id) > config.ENGINE_IDLE_SECONDS:
                worker = engines._WORKERS.get(model_id)
                if worker is not None:
                    try:
                        await asyncio.to_thread(worker.stop)
                    except Exception:
                        pass
                    engines._WORKERS.pop(model_id, None)
