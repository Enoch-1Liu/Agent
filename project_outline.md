# Agent
Testing agentic ai in a work environment, improving workflow.

# Important working notes
https://platform.openai.com/home text api management
NOTE: OPENAI will stop supporting current gpt models (check .env) on 04-01-2027\

Deployment is found on https://railway.com/dashboard

Run uv run flet pack desktop/app.py --name "Agent" for MacOS 

Backend AI testing: http://127.0.0.1:8000/docs

Project outline:
# Part 1: Data Collection
1. Grab API keys: 
Text API for briefings and overviews DONE check .env
2. Grab .ics: DONE check .env
3. Create a personal gmail or outlook serving as the agent's inbox and forward everything to it DONE check .env (done in gmail, outlook outdated)
4. Create a telegram bot
Bot Token API: DONE check .env
Personal Chat ID: DONE check .env

# Part 2: Folder Structure
jarvis-agent/
├── backend/                  # Runs 24/7 in the cloud (or home server)
│   ├── main.py               # FastAPI server + scheduler
│   ├── agent.py              # PydanticAI v2 triage & briefing logic
│   ├── canvas_sync.py        # Parses your Canvas .ics feed
│   ├── email_sync.py         # Pulls forwarded emails & creates drafts
│   ├── telegram_bot.py       # Sends mobile briefings & approval buttons
│   ├── database.py           # SQLite storage (seen emails, deadlines, drafts)
│   └── context.md            # Your semester classes, professors, and tone rules
├── desktop/                  # Runs on Windows & macOS
│   └── app.py                # Flet desktop UI (connects to backend API)
├── .env                      # All API keys, Canvas URL, and tokens (never commit!)
└── pyproject.toml            # Dependencies

# Part 3: Backend
1. database.py is the memory, set up an SQLite database (processed_emails, deadlines, pending_drafts)
2. canvas_sync.py works in Canvas and fetches the .ics url via httpx, parses with icalendar, and saves upcoming tasks into SQLite
3. email_sync.py connects to the personal agent inbox to fetch emails and normalize into a clean JSON object (sender, subject, body, received_at)
4. agent.py uses PydanticAI v2 to define strict output models (output_type= [EmailTriageResult with category, summary, needs_reply, draft_reply])
5. context.md is used to the agent knows class codes, professor names, writing tone, etc.
6. a generate_morning_briefing() function combines everything into a daily summary
7. main.py uses FastAPI and Scheduler to run everything (email_sync every 30min, canvas_sync every 6 hours, generate_morning_briefing()...). Expose simple FastAPI endpoints (/briefing, /deadlines, /drafts, /chat, etc.) protected by the personal API key so the desktop app can talk to it securely

# Part 4: Deploy backend
1. Push to GitHub (done)
2. Deploy to Railway, Render, or Fly.io ($5/month) with a persistent volume attached to SQLite file
3. Add .env into host dashboard
4. Once live, should have a permanent URL

# Part 5: Connect to Mobile
1. Wire telegram_bot.py to send a briefing every morning
2. Whenever the agent drafts an email reply, have it send a message with inline buttons: [Copy / Approve], [Edit], and [Dismiss].
3. Add a simple message handler so anything sent to the bot get routed to the agent's /chat function

# Part 6: Build & Package Desktop Assistant (Windows and MacOS)
### 1. Build app.py with Flet
2. Create a three-tab layout: briefing, deadlines, email drafts & chat
3. Point it to the cloud backend URL so it stays lightweight and synced
4. Add a small settings panel inside the app to edit briefing time or update context.md without touching code
### 5. Package for Windows and macOS
6. Run flet pack app.py --name "Name" to generate a .exe file (uses PyInstaller under the hood)
7. Run the same on Mac to generate a .app bundle to drop into the Applications folder

# Part 7: Test and Tune, Expand
1. Run in read-only and check every morning
2. Refine context.md. Do this over rewriting code (only do if necessary)
3. Future Upgrades allow Google Calendar sync, weather API, local PDF reader, and more


