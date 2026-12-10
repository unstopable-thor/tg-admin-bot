from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from tgbot.web.api.deps import CtxDep, UserDep

router = APIRouter(tags=["events"])


@router.get("/events")
async def events(request: Request, ctx: CtxDep, user: UserDep) -> StreamingResponse:
    queue = ctx.events.subscribe()

    async def generator():
        try:
            yield 'event: hello\ndata: {"ok": true}\n\n'
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=20)
                    yield f"event: {payload['event']}\ndata: {json.dumps(payload['data'], ensure_ascii=False)}\n\n"
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            ctx.events.unsubscribe(queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
