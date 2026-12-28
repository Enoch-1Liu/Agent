from __future__ import annotations

import asyncio
import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from backend.agent import (
    chat_with_agent,
    generate_morning_briefing,
    process_new_emails,
)
from backend.canvas_sync import sync_canvas_calendar
from backend.database import (
    get_latest_briefing,
    get_pending_drafts,
    get_upcoming_deadlines,
    update_draft_status,
)

_tg_app: Application | None = None
_notified_draft_ids: set[int] = set()


def _get_allowed_chat_id() -> int | None:
    raw = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return int(raw) if raw.isdigit() else None


def _is_authorized(update: Update) -> bool:
    allowed = _get_allowed_chat_id()
    chat = update.effective_chat
    return bool(allowed and chat and chat.id == allowed)


def _chunk_text(text: str, limit: int = 4000) -> list[str]:
    """Split long replies so they never hit Telegram's 4096-char limit."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split_at = text.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(text[:split_at])
        text = text[split_at:].lstrip("\n")
    return chunks


def _format_draft_card(draft: dict) -> tuple[str, InlineKeyboardMarkup]:
    draft_id = draft["id"]
    sender = draft.get("sender", "Unknown")
    subject = draft.get("subject", "(No subject)")
    body = draft.get("draft_body", "").strip()

    text = (
        f"Draft #{draft_id}\n"
        f"From: {sender}\n"
        f"Subject: {subject}\n\n"
        f"Suggested Reply:\n{body}"
    )
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "Approve", callback_data=f"draft:approved:{draft_id}"
                ),
                InlineKeyboardButton(
                    "Dismiss", callback_data=f"draft:dismissed:{draft_id}"
                ),
            ]
        ]
    )
    return text, keyboard


async def _reply_chunked(update: Update, text: str) -> None:
    if not update.effective_message:
        return
    for chunk in _chunk_text(text):
        await update.effective_message.reply_text(chunk)


# --- Command & Message Handlers ---


async def cmd_start(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    await _reply_chunked(
        update,
        "Agent online.\n\n"
        "Commands:\n"
        "/briefing - Get your latest morning briefing (add 'refresh' to regenerate)\n"
        "/deadlines - Upcoming deadlines (next 7 days)\n"
        "/drafts - Review pending email drafts\n"
        "/sync - Sync Canvas + Gmail right now\n\n"
        "Or just send any message to chat with your agent.",
    )


async def cmd_briefing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    refresh = bool(context.args and context.args[0].lower() == "refresh")
    if refresh:
        await _reply_chunked(update, "Generating a fresh briefing...")
        content = await generate_morning_briefing()
    else:
        latest = get_latest_briefing()
        content = (
            latest["content"] if latest else await generate_morning_briefing()
        )
    await _reply_chunked(update, content)


async def cmd_deadlines(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    days = 7
    if context.args and context.args[0].isdigit():
        days = int(context.args[0])
    deadlines = get_upcoming_deadlines(days=days)
    if not deadlines:
        await _reply_chunked(update, f"No deadlines found in the next {days} days.")
        return

    lines = [f"Upcoming Deadlines (next {days} days):"]
    for item in deadlines:
        course = f"[{item['course']}] " if item.get("course") else ""
        lines.append(f"- {item['due_at']} | {course}{item['title']}")
    await _reply_chunked(update, "\n".join(lines))


async def cmd_drafts(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    drafts = get_pending_drafts()
    if not drafts:
        await _reply_chunked(update, "No pending email drafts.")
        return

    for draft in drafts:
        text, keyboard = _format_draft_card(draft)
        await update.effective_message.reply_text(text[:4000], reply_markup=keyboard)


async def cmd_sync(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update):
        return
    await _reply_chunked(update, "Syncing Canvas and Gmail...")
    canvas_count = await asyncio.to_thread(sync_canvas_calendar)
    stats = await process_new_emails()
    await _reply_chunked(
        update,
        f"Sync complete.\n"
        f"- Canvas events synced: {canvas_count}\n"
        f"- Emails processed: {stats['processed']}\n"
        f"- Drafts created: {stats['drafts_created']}\n"
        f"- Deadlines extracted: {stats['deadlines_extracted']}",
    )
    if stats["drafts_created"] > 0:
        await notify_new_drafts()


async def handle_chat(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update) or not update.effective_message:
        return
    user_text = (update.effective_message.text or "").strip()
    if not user_text:
        return
    reply = await chat_with_agent(user_text)
    await _reply_chunked(update, reply)


async def handle_draft_callback(
    update: Update, _context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    if not query or not _is_authorized(update):
        return
    await query.answer()

    try:
        _, status, raw_id = (query.data or "").split(":")
        draft_id = int(raw_id)
    except ValueError:
        return

    updated = update_draft_status(draft_id, status)
    if not updated:
        await query.edit_message_text(f"Draft #{draft_id} was not found.")
        return

    label = "APPROVED (ready to copy & send)" if status == "approved" else "DISMISSED"
    original_text = query.message.text if query.message else f"Draft #{draft_id}"
    await query.edit_message_text(f"[{label}]\n\n{original_text}")


# --- Proactive Push Helpers (Called by Scheduler) ---


async def send_telegram_message(text: str) -> None:
    chat_id = _get_allowed_chat_id()
    if not _tg_app or not chat_id:
        return
    for chunk in _chunk_text(text):
        await _tg_app.bot.send_message(chat_id=chat_id, text=chunk)


async def notify_new_drafts() -> None:
    chat_id = _get_allowed_chat_id()
    if not _tg_app or not chat_id:
        return
    for draft in get_pending_drafts():
        draft_id = draft["id"]
        if draft_id in _notified_draft_ids:
            continue
        text, keyboard = _format_draft_card(draft)
        await _tg_app.bot.send_message(
            chat_id=chat_id, text=text[:4000], reply_markup=keyboard
        )
        _notified_draft_ids.add(draft_id)


# --- Lifecycle Hooks (Called by FastAPI lifespan) ---


async def start_telegram_bot() -> None:
    global _tg_app
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("[telegram] TELEGRAM_BOT_TOKEN not set; skipping Telegram bot.")
        return

    # Mark existing pending drafts as already seen so redeploys don't re-spam them
    for draft in get_pending_drafts():
        _notified_draft_ids.add(draft["id"])

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler(["start", "help"], cmd_start))
    app.add_handler(CommandHandler("briefing", cmd_briefing))
    app.add_handler(CommandHandler("deadlines", cmd_deadlines))
    app.add_handler(CommandHandler("drafts", cmd_drafts))
    app.add_handler(CommandHandler("sync", cmd_sync))
    app.add_handler(
        CallbackQueryHandler(
            handle_draft_callback, pattern=r"^draft:(approved|dismissed):\d+$"
        )
    )
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_chat))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)
    _tg_app = app
    print("[telegram] Bot polling started.")


async def stop_telegram_bot() -> None:
    global _tg_app
    if not _tg_app:
        return
    await _tg_app.updater.stop()
    await _tg_app.stop()
    await _tg_app.shutdown()
    _tg_app = None
    print("[telegram] Bot stopped.")