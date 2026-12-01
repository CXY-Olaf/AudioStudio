"""Server-sent events: live task/session updates pushed to the frontend."""

import asyncio

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from .. import scheduler

router = APIRouter(tags=["events"])


@router.get("/events")
async def events():
    queue = scheduler.subscribe()

    async def stream():
        try:
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15)
                    yield "data: %s\n\n" % data
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            scheduler.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })
