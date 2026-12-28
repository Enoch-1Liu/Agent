# Project Overview
This is a Personal AI Agent built entirely in Python to automate everyday workflows (particularly for a student). The main functions are: email triage, reply drafting, coursework deadline tracking, and daily briefings.

## Architecture
### Backend and Scheduling
Uses Python 3.12, FastAPI, Uvicorn, APScheduler to automate background jobs (email sync every 30min, Canvas sync every 6 hours, daily 9:30 AM briefing)

### AI
PydanticAI (v2) with OpenAI's API, using gpt-5.4-nano for email classification and gpt-5.4-mini for morning briefings, reply drafting, and a mini interactive chat, with context rules set in a configurable `context.md` rules file.

### Data Ingestion
`httpx` and `icalendar` for Canvas `.ics` parsing (Temple does not allow further third-party integration so the `.ics` calendar is used instead), Gmail IMAP for email ingestion, and SQLite (deployed on Railway). A rule set in the Temple Outlook inbox forwards all emails to an external Gmail account, where everything is triaged.

### Front Ends
An integrated Telegram bot for mobile: briefings, reply draft approvals, mini chat using Telegram's native bot system. Desktop uses PyInstaller for a Flet application on Windows (.exe) and MacOS (.app).