from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import os
from typing import Literal

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

load_dotenv()

from backend.agent import (  # noqa: E402
    chat_with_agent,
    generate_morning_briefing,
    process_new_emails,
    _get_context_path,
)

from backend.canvas_sync import sync_canvas_calendar  # noqa: E402
from backend.database import (  # noqa: E402
    get_latest_briefing,
    get_pending_drafts,
    get_upcoming_deadlines,
    init_db,
    update_draft_status,
)

from backend.telegram_bot import (  # noqa: E402
    notify_new_drafts,
    send_telegram_message,
    start_telegram_bot,
    stop_telegram_bot,
)

scheduler = AsyncIOScheduler()


async def _scheduled_canvas_sync() -> None:
    try:
        await asyncio.to_thread(sync_canvas_calendar)
    except Exception as exc:
        print(f"[scheduler] Canvas sync failed: {exc}")


async def _scheduled_email_sync() -> None:
    try:
        stats = await process_new_emails()
        if stats["drafts_created"] > 0:
            await notify_new_drafts()
    except Exception as exc:
        print(f"[scheduler] Email sync failed: {exc}")


async def _scheduled_briefing() -> None:
    try:
        briefing = await generate_morning_briefing()
        await send_telegram_message(f"Good morning! Here is your daily briefing:\n\n{briefing}")
    except Exception as exc:
        print(f"[scheduler] Morning briefing failed: {exc}")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    briefing_hour = int(os.getenv("BRIEFING_HOUR", "7"))
    briefing_minute = int(os.getenv("BRIEFING_MINUTE", "30"))

    scheduler.add_job(_scheduled_email_sync, "interval", minutes=30, id="email_sync")
    scheduler.add_job(_scheduled_canvas_sync, "interval", hours=6, id="canvas_sync")
    scheduler.add_job(
        _scheduled_briefing,
        "cron",
        hour=briefing_hour,
        minute=briefing_minute,
        id="morning_briefing",
    )
    scheduler.start()
    await start_telegram_bot()
    try:
        yield
    finally:
        await stop_telegram_bot()
        scheduler.shutdown(wait=False)


app = FastAPI(title="Personal Agent API", lifespan=lifespan)


def verify_api_key(x_api_key: str = Header(default="")) -> None:
    expected = os.getenv("BACKEND_API_KEY", "")
    if not expected or x_api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


class ChatRequest(BaseModel):
    message: str


class DraftStatusRequest(BaseModel):
    status: Literal["approved", "dismissed"]


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/sync", dependencies=[Depends(verify_api_key)])
async def trigger_sync() -> dict[str, object]:
    canvas_count = await asyncio.to_thread(sync_canvas_calendar)
    email_stats = await process_new_emails()
    return {"canvas_events_synced": canvas_count, "email_triage": email_stats}


@app.get("/briefing", dependencies=[Depends(verify_api_key)])
async def read_briefing(refresh: bool = False) -> dict[str, object]:
    if refresh:
        content = await generate_morning_briefing()
        return {"content": content, "refreshed": True}
    latest = get_latest_briefing()
    if not latest:
        content = await generate_morning_briefing()
        return {"content": content, "refreshed": True}
    return latest


@app.get("/deadlines", dependencies=[Depends(verify_api_key)])
async def read_deadlines(days: int = 7) -> list[dict[str, object]]:
    return get_upcoming_deadlines(days=days)


@app.get("/drafts", dependencies=[Depends(verify_api_key)])
async def read_drafts() -> list[dict[str, object]]:
    return get_pending_drafts()


@app.patch("/drafts/{draft_id}", dependencies=[Depends(verify_api_key)])
async def set_draft_status(draft_id: int, payload: DraftStatusRequest) -> dict[str, object]:
    updated = update_draft_status(draft_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Draft not found")
    return {"id": draft_id, "status": payload.status}


@app.post("/chat", dependencies=[Depends(verify_api_key)])
async def chat(payload: ChatRequest) -> dict[str, str]:
    reply = await chat_with_agent(payload.message)
    return {"reply": reply}

class ContextUpdateRequest(BaseModel):
    content: str


@app.get("/context", dependencies=[Depends(verify_api_key)])
async def read_context() -> dict[str, str]:
    path = _get_context_path()
    content = path.read_text(encoding="utf-8") if path.exists() else ""
    return {"path": str(path), "content": content}


@app.put("/context", dependencies=[Depends(verify_api_key)])
async def update_context(payload: ContextUpdateRequest) -> dict[str, str]:
    path = _get_context_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload.content, encoding="utf-8")
    return {"status": "saved", "path": str(path)}