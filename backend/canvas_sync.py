from __future__ import annotations

from datetime import date, datetime, time, timezone
import os
import re

import httpx
from icalendar import Calendar

from backend.database import init_db, upsert_deadline


def _to_utc_iso(value: date | datetime) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    # All-day Canvas events (date only) default to 23:59 UTC on that date
    return datetime.combine(value, time(23, 59), tzinfo=timezone.utc).isoformat()


def _split_course_and_title(summary: str) -> tuple[str, str]:
    match = re.search(r"\[([^\]]+)\]\s*$", summary)
    if not match:
        return "", summary.strip()
    course = match.group(1).strip()
    title = summary[: match.start()].strip()
    return course, title


def sync_canvas_calendar(ics_url: str | None = None) -> int:
    url = ics_url or os.getenv("CANVAS_ICS_URL", "").strip()
    if not url:
        raise ValueError("CANVAS_ICS_URL is not set in .env.")

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        response = client.get(url)
        response.raise_for_status()

    calendar = Calendar.from_ical(response.content)
    synced = 0

    for component in calendar.walk():
        if component.name != "VEVENT":
            continue

        uid = str(component.get("UID", "")).strip()
        summary = str(component.get("SUMMARY", "Untitled Event")).strip()
        dt_prop = component.get("DTSTART") or component.get("DTEND")
        if not uid or not dt_prop:
            continue

        due_at = _to_utc_iso(dt_prop.dt)
        course, title = _split_course_and_title(summary)
        description = str(component.get("DESCRIPTION", "")).strip()[:1000]

        upsert_deadline(
            uid=uid,
            title=title,
            due_at=due_at,
            source="canvas",
            course=course,
            description=description,
        )
        synced += 1

    return synced


if __name__ == "__main__":
    from dotenv import load_dotenv
    from backend.database import get_upcoming_deadlines

    load_dotenv()
    init_db()
    count = sync_canvas_calendar()
    print(f"Synced {count} Canvas events.")
    for item in get_upcoming_deadlines(days=14):
        course_tag = f"[{item['course']}] " if item["course"] else ""
        print(f"- {item['due_at']} | {course_tag}{item['title']}")