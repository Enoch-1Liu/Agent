from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from backend.database import (
    get_pending_drafts,
    get_recent_emails,
    get_upcoming_deadlines,
    init_db,
    is_email_processed,
    save_briefing,
    save_draft,
    save_processed_email,
    upsert_deadline,
)
from backend.email_sync import NormalizedEmail, fetch_unread_emails, apply_gmail_label

from dotenv import load_dotenv
load_dotenv()

CONTEXT_PATH = Path(__file__).parent / "context.md"
EXAMPLE_CONTEXT_PATH = Path(__file__).parent / "context.example.md"
TRIAGE_MODEL = os.getenv("OPENAI_TRIAGE_MODEL", "openai:gpt-5.4-nano")
SMART_MODEL = os.getenv("OPENAI_MODEL", "openai:gpt-5.4-mini")


def _get_context_path() -> Path:
    env_path = os.getenv("AGENT_CONTEXT_PATH", "").strip()
    if env_path:
        return Path(env_path)
    local_path = Path(__file__).parent / "context.md"
    if local_path.exists():
        return local_path
    return Path(__file__).parent / "context.example.md"


def _load_context() -> str:
    path = _get_context_path()
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return "No custom student context provided."


class EmailTriageResult(BaseModel):
    category: Literal["Research", "Math", "Job", "Courses", "Miscellaneous"]
    subfolder: str | None = Field(
        default=None,
        description="Course code/name if category is 'Courses' (e.g., 'MATH 240'); otherwise null.",
    )
    is_important: bool = Field(
        description="True if this email should be summarized in the daily briefing based on the user's priority rules."
    )
    summary: str = Field(description="1-2 concise sentences summarizing the email.")
    needs_reply: bool = Field(
        description="True only if a human expects a personal reply. False for no-reply, automated alerts, or newsletters."
    )
    draft_reply: str | None = Field(
        default=None,
        description="Polite, concise draft reply body if needs_reply is True; otherwise null.",
    )
    extracted_deadline_title: str | None = Field(
        default=None,
        description="Assignment or exam title if the email introduces or changes a deadline; otherwise null.",
    )
    extracted_deadline_iso: str | None = Field(
        default=None,
        description="ISO-8601 UTC datetime for the extracted deadline if a specific date is given; otherwise null.",
    )

triage_agent = Agent(
    TRIAGE_MODEL,
    output_type=EmailTriageResult,
)


@triage_agent.instructions
def _triage_instructions() -> str:
    now_iso = datetime.now(timezone.utc).isoformat()
    return (
        "You are a student email triage agent. Classify each email, summarize it concisely, "
        "extract any explicit deadline or exam date change, and draft a reply only when appropriate.\n\n"
        f"Current UTC time: {now_iso}\n\n"
        f"{_load_context()}"
    )


briefing_agent = Agent(SMART_MODEL)


@briefing_agent.instructions
def _briefing_instructions() -> str:
    return (
        "You are a concise personal academic agent writing a morning briefing. "
        "Organize the briefing into short, scannable sections: Today & Upcoming Deadlines, "
        "Important Emails, and Drafts Waiting for Review. Keep it tight and actionable.\n\n"
        f"{_load_context()}"
    )


chat_agent = Agent(SMART_MODEL)


@chat_agent.instructions
def _chat_instructions() -> str:
    return (
        "You are a helpful personal academic agent. Answer questions using the provided "
        "deadlines, recent emails, and pending drafts. Be direct and specific.\n\n"
        f"{_load_context()}"
    )


async def triage_email(item: NormalizedEmail) -> EmailTriageResult:
    prompt = (
        f"From: {item.sender}\n"
        f"Subject: {item.subject}\n"
        f"Date: {item.received_at}\n\n"
        f"Body:\n{item.body[:4000]}"
    )
    result = await triage_agent.run(prompt)
    return result.output


async def process_new_emails(limit: int = 20) -> dict[str, int]:
    emails = await asyncio.to_thread(fetch_unread_emails, limit)
    processed = 0
    drafts_created = 0
    deadlines_extracted = 0

    for item in emails:
        if is_email_processed(item.uid):
            continue

        triage = await triage_email(item)

        gmail_label = (
            f"Courses/{triage.subfolder}"
            if triage.category == "Courses" and triage.subfolder
            else triage.category
        )
        await asyncio.to_thread(apply_gmail_label, item.uid, gmail_label)
        save_processed_email(
            uid=item.uid,
            source=item.source,
            sender=item.sender,
            subject=item.subject,
            received_at=item.received_at,
            category=triage.category,
            summary=triage.summary,
        )
        processed += 1

        if triage.needs_reply and triage.draft_reply:
            save_draft(
                email_uid=item.uid,
                sender=item.sender,
                subject=item.subject,
                draft_body=triage.draft_reply,
            )
            drafts_created += 1

        if triage.extracted_deadline_title and triage.extracted_deadline_iso:
            upsert_deadline(
                uid=f"email-{item.uid}",
                title=triage.extracted_deadline_title,
                due_at=triage.extracted_deadline_iso,
                source="email",
                description=f"Extracted from email: {item.subject}",
            )
            deadlines_extracted += 1

    return {
        "processed": processed,
        "drafts_created": drafts_created,
        "deadlines_extracted": deadlines_extracted,
    }


async def generate_morning_briefing() -> str:
    deadlines = get_upcoming_deadlines(days=7)
    important_emails = get_recent_emails(
        hours=24,
        categories=["Research", "Math", "Job", "Courses"],
    )
    drafts = get_pending_drafts()

    prompt = (
        f"Current UTC time: {datetime.now(timezone.utc).isoformat()}\n\n"
        f"Upcoming Deadlines (next 7 days): {deadlines}\n\n"
        f"Recent Urgent/Coursework Emails (last 24h): {important_emails}\n\n"
        f"Pending Draft Replies: {len(drafts)}\n\n"
        "Write today's morning briefing."
    )
    result = await briefing_agent.run(prompt)
    save_briefing(result.output)
    return result.output


async def chat_with_agent(user_message: str) -> str:
    deadlines = get_upcoming_deadlines(days=14)
    recent_emails = get_recent_emails(hours=72)
    drafts = get_pending_drafts()

    prompt = (
        f"Current UTC time: {datetime.now(timezone.utc).isoformat()}\n"
        f"Upcoming Deadlines (14 days): {deadlines}\n"
        f"Recent Emails (72h): {recent_emails}\n"
        f"Pending Drafts: {drafts}\n\n"
        f"User question: {user_message}"
    )
    result = await chat_agent.run(prompt)
    return result.output


if __name__ == "__main__":
    init_db()

    async def _smoke_test() -> None:
        stats = await process_new_emails(limit=5)
        print("Email triage stats:", stats)
        briefing = await generate_morning_briefing()
        print("\n--- MORNING BRIEFING ---\n")
        print(briefing)

    asyncio.run(_smoke_test())