<div align="center">

# 🧠 Personal AI Assistant — Executive Agent

**A Telegram bot that acts as your personal Chief of Staff.**

It manages your tasks, CRM, LinkedIn drafts, morning briefings, and evening reviews — all through natural conversation powered by Google's Gemini AI.

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Gemini API](https://img.shields.io/badge/Gemini-API-orange.svg)](https://ai.google.dev/)
[![Cloud Run](https://img.shields.io/badge/Cloud%20Run-Serverless-4285F4.svg)](https://cloud.google.com/run)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

</div>

---

## 📖 Table of Contents

- [What This Is](#-what-this-is)
- [Why I Built This](#-why-i-built-this)
- [Architecture](#-architecture)
- [The "Brain" — Markdown-Powered Memory](#-the-brain--markdown-powered-memory)
- [Features](#-features)
- [How It Works](#-how-it-works)
- [Setup Guide](#-setup-guide)
- [Deployment](#-deployment)
- [Project Structure](#-project-structure)
- [Design Decisions & Lessons Learned](#-design-decisions--lessons-learned)
- [What's Next](#-whats-next)
- [Contributing](#-contributing)

---

## 🎯 What This Is

A **single-user Telegram bot** that replaces scattered to-do apps, CRM tools, and note-taking with one conversational interface. You talk to it like a human assistant, and it:

- **Captures tasks** automatically from conversation, infers priority and tags
- **Manages a personal CRM** — logs client interactions, preps you before meetings
- **Drafts LinkedIn posts** following a custom content protocol
- **Google Calendar integration** — reads, creates, deletes, and updates events via natural language
- **Sends morning briefings** (what's due, what's overdue, calendar events, meeting prep)
- **Meeting prep alerts** — 30 min before any meeting, sends CRM-backed talking points
- **Runs evening reviews** (day summary, inbox processing prompts)
- **Processes voice notes** — send audio, get structured responses
- **Self-improves** — updates its own behavior rules when you give feedback

All state lives in **plain markdown files** stored in Google Cloud Storage. No database. No complex infra. Just `.md` files the AI reads and writes.

---

## 💡 Why I Built This

I was drowning in context-switching between tools:

| Problem | Old Solution | What Went Wrong |
|---------|-------------|-----------------|
| Task management | Todoist, Notion | Tasks scattered across 3 apps |
| Client tracking | Spreadsheets | Never updated, always stale |
| LinkedIn content | Google Docs | Drafts rot in folders |
| Daily planning | Calendar + willpower | Forgot half my to-dos |
| Voice notes | WhatsApp to self | Never processed |

**The insight:** I don't need better apps. I need an *agent* that lives where I already am (Telegram), understands my full context, and proactively helps me stay organized.

**The constraint:** It had to be free-tier friendly. No $20/month AI subscriptions. No expensive cloud bills. Just Gemini's free API + Cloud Run's free tier.

---

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────┐
│                     TELEGRAM                             │
│  User sends text/voice ──► Webhook ──► Cloud Run         │
└──────────────────────────────┬──────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │   agent_cloud.py     │
                    │   (Starlette app)    │
                    └──────────┬──────────┘
                               │
              ┌────────────────┼────────────────┐
              │                │                │
     ┌────────▼──────┐ ┌──────▼──────┐ ┌───────▼───────┐
     │  core/brain.py │ │core/gemini  │ │core/handlers  │
     │  (GCS-backed)  │ │_engine.py   │ │.py            │
     └────────┬──────┘ └──────┬──────┘ └───────────────┘
              │                │
     ┌────────▼──────┐ ┌──────▼──────┐
     │  GCS Bucket    │ │ Gemini API  │
     │  (Brain .md)   │ │ (LLM)      │
     └───────────────┘ └─────────────┘
```

**Two modes:**
- **Local (polling)** — `agent.py` for development. Reads brain files from disk.
- **Cloud Run (webhook)** — `agent_cloud.py` for production. Brain files in GCS, serverless.

---

## 📝 The "Brain" — Markdown-Powered Memory

The entire agent's knowledge lives in a `Gemini_Brain/` folder of markdown files:

| File | Purpose |
|------|---------|
| `SOUL.md` | System prompt + behavior rules. The agent modifies this when you give it feedback. |
| `USER_CONTEXT.md` | Your bio, goals, preferences, timezone. Loaded into every prompt. |
| `TASKS.md` | Priority-sorted task board (P0–P3). Agent adds/completes tasks from conversation. |
| `INBOX.md` | Raw ideas and brain dumps. Evening review prompts you to process them. |
| `DRAFTS.md` | LinkedIn post drafts following the content protocol. |
| `MEMORY.md` | Conversation log (auto-appended, capped at 3000 chars for speed). |
| `WEEKLY_REVIEW.md` | Auto-generated weekly summaries. |
| `CRM/*.md` | One file per client. Interaction logs, context summaries, action items. |

**Why markdown?**
- Human-readable and editable (you can fix things manually)
- Git-friendly (version control for free)
- No database to manage or pay for
- LLMs are excellent at reading and writing markdown

---

## ✨ Features

### 🗣️ Natural Conversation
Just talk. No commands needed for basic operations.
- *"Send invoice to Rahul by Friday"* → Creates a P1 task tagged #sidehustle
- *"Had a call with Priya, she wants a proposal by next week"* → Updates CRM + creates task
- *"Draft a post about agentic AI"* → Generates LinkedIn-ready content

### 🎤 Voice Notes
Send a voice message → Agent transcribes, processes, and responds. Audio is converted to MP3 in a non-blocking thread so the bot stays responsive.

### ⏰ Proactive Behaviors
- **Morning briefing (8 AM):** Today's tasks, overdue items, calendar events, meeting prep
- **Meeting prep (30 min before):** Auto-sends CRM-backed talking points before any calendar meeting
- **Evening review (9 PM):** Day summary, inbox processing prompts
- **Overdue check (9:30 AM):** Gentle nudge about missed deadlines
- **Weekly review (Monday 9 AM):** Full week analysis + next week priorities

### 📅 Google Calendar Integration
Full read/write access to your Google Calendar:
- **Read:** Today + this week's events included in every conversation context
- **Create:** *"Meeting with Karthik tomorrow at 3 PM"* → Creates calendar event with notification + task
- **Delete:** *"Delete the standup from my calendar"* → Removes event by ID
- **Update:** *"Move my 3 PM meeting to 5 PM"* → Reschedules event
- **Meeting prep:** 30 min before any meeting, sends talking points from CRM data
- **`/calendar` command:** View this week's events

### 🧠 Self-Improvement
Tell the agent *"Stop using the word 'delighted'"* and it permanently updates its own `SOUL.md`, adding the constraint. It remembers preferences across conversations.

### 🔒 Security
- **Owner-only access** — Messages from non-owners are silently blocked
- **Path traversal protection** — LLM-generated filenames are validated against an allowlist
- **Error sanitization** — Internal errors never leak to the user
- **Webhook authentication** — Optional secret token validation

### ⚡ Latency Optimizations
- **Parallel context loading** — All brain files read simultaneously with `asyncio.gather`
- **Streaming responses** — Real-time typing effect in Telegram
- **Non-blocking voice processing** — Audio conversion runs in a thread pool
- **Smart model fallback** — If primary model is unavailable, fallbacks fire in parallel
- **GCS read cache** — 60s TTL in-memory cache for cloud brain files
- **No internal retries** — Gemini library retries disabled; custom fallback chain is faster

---

## ⚙️ How It Works

### Message Flow

```
1. User sends message on Telegram
2. Telegram forwards to Cloud Run webhook
3. Agent loads SOUL.md + all brain files + calendar events in parallel
4. Builds prompt: system instruction + full context + calendar + user message
5. Streams response from Gemini (with model fallback chain)
6. Displays response progressively in Telegram (0.6s throttle)
7. Parses response for <<<FILE_UPDATE>>>, <<<CALENDAR_EVENT>>>, <<<CALENDAR_DELETE>>> blocks
8. Applies file updates to GCS + calendar actions to Google Calendar (invisible to user)
9. Logs interaction to MEMORY.md
```

### Model Selection
- **Simple messages** (chat, questions, task management) → Fast model (e.g., `gemma-4-31b-it`)
- **Content tasks** (drafting, summarizing, analysis) → Pro model (e.g., `gemini-3.1-pro`)
- **Fallback chain:** Primary → `gemini-2.5-flash` → `gemini-2.0-flash`

### File Update Protocol
The agent embeds file operations inside its response using a custom protocol:

```
Here's your updated task list! ✅

<<<FILE_UPDATE: TASKS.md>>>
# TASKS
## 🔴 P0 — Urgent
- [ ] Send invoice to Rahul (Due: Friday) #sidehustle
<<<END_UPDATE>>>
```

The user sees only *"Here's your updated task list! ✅"*. The file update happens silently in the background.

---

## 🚀 Setup Guide

### Prerequisites
- Python 3.12+
- A [Telegram Bot Token](https://core.telegram.org/bots#botfather) (free)
- A [Gemini API Key](https://ai.google.dev/) (free tier)
- (For cloud deployment) A Google Cloud project with Cloud Run + GCS

### 1. Clone & Install

```bash
git clone https://github.com/Abhinavchittora-copilot/Personal-AI-Assistant.git
cd Personal-AI-Assistant
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
# Edit .env with your tokens:
#   TELEGRAM_BOT_TOKEN=your-bot-token
#   TELEGRAM_OWNER_ID=your-telegram-user-id
#   GEMINI_API_KEY=your-gemini-key
```

### 3. Personalize the Brain

Edit `Gemini_Brain/USER_CONTEXT.md` with your info and `Gemini_Brain/SOUL.md` to customize the agent's personality and rules.

### 4. (Optional) Enable Google Calendar

```bash
# 1. Enable Calendar API in Google Cloud Console
# 2. Create OAuth 2.0 Client ID (Desktop app)
# 3. Download JSON → save as credentials.json in project root
# 4. Add to .env:
#   CALENDAR_ENABLED=true
#   CALENDAR_ID=primary
# 5. Run once to authenticate (opens browser):
python -c "from core.calendar import CalendarClient; c = CalendarClient(); c.service"
# This creates token.pickle (auto-refreshes, persists in GCS for Cloud Run)
```

### 5. Run Locally

```bash
python agent.py
```

Send a message to your bot on Telegram. It should respond!

### 5. Run Tests

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

---

## ☁️ Deployment

### Cloud Run (Production)

**1. Create GCS bucket and upload brain files:**
```bash
gsutil mb gs://your-bucket-name
gsutil -m cp -r Gemini_Brain/* gs://your-bucket-name/Gemini_Brain/
```

**2. Build and push Docker image:**
```bash
gcloud builds submit --tag REGION-docker.pkg.dev/PROJECT_ID/executive-agent/executive-agent:latest
```

**3. Deploy:**
```bash
python deploy_helper.py
```

**4. Set webhook:**
```bash
# Add CLOUD_RUN_URL to your .env first
python set_webhook.py
```

**5. Setup cron jobs (morning briefings, evening reviews):**
```powershell
.\deploy\setup-scheduler.ps1
```

### Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `TELEGRAM_BOT_TOKEN` | ✅ | From @BotFather |
| `TELEGRAM_OWNER_ID` | ✅ | Your Telegram user ID |
| `GEMINI_API_KEY` | ✅ | From Google AI Studio |
| `GEMINI_FLASH_MODEL` | | Default model (default: `gemma-4-31b-it`) |
| `GEMINI_PRO_MODEL` | | Model for content tasks (default: `gemini-3.1-pro-preview`) |
| `GCS_BUCKET` | Cloud | GCS bucket name |
| `GCP_PROJECT_ID` | Cloud | Google Cloud project ID |
| `CLOUD_RUN_URL` | Cloud | Your Cloud Run service URL |
| `WEBHOOK_SECRET` | | Telegram webhook secret token |
| `CALENDAR_ENABLED` | | `true` to enable Google Calendar (default: `false`) |
| `CALENDAR_ID` | | Calendar ID, usually `primary` |
| `GOOGLE_CREDENTIALS_FILE` | | Path to OAuth credentials JSON (default: `./credentials.json`) |
| `MEETING_PREP_MINUTES` | | Minutes before meeting to send prep (default: `30`) |

---

## 📁 Project Structure

```
├── agent.py                 # Local entry point (polling mode)
├── agent_cloud.py           # Cloud Run entry point (webhook + GCS)
├── config.py                # Environment configuration
├── scheduler.py             # Scheduled jobs (morning briefing, evening review)
├── core/
│   ├── brain.py             # Brain file I/O (local + async parallel loading)
│   ├── calendar.py          # Google Calendar API (read/write/delete/update + GCS token)
│   ├── gemini_engine.py     # Gemini API wrapper (model selection, fallback chain)
│   ├── handlers.py          # Telegram message/voice/command handlers
│   └── parser.py            # Response parser (FILE_UPDATE, CALENDAR_EVENT/DELETE/UPDATE)
├── tests/
│   ├── test_brain.py        # Brain I/O, CRM, path traversal, async context
│   ├── test_gemini_engine.py# Model selection, fallback chain, streaming
│   ├── test_handlers.py     # Owner filter
│   └── test_parser.py       # Response parsing
├── Gemini_Brain/             # The agent's "brain" (markdown files)
│   ├── SOUL.md              # System prompt + behavior rules
│   ├── USER_CONTEXT.md      # User profile
│   ├── TASKS.md             # Task board
│   ├── INBOX.md             # Brain dumps
│   ├── DRAFTS.md            # LinkedIn drafts
│   ├── MEMORY.md            # Conversation log
│   ├── WEEKLY_REVIEW.md     # Weekly summaries
│   └── CRM/                 # Client files
│       └── _INDEX.md        # Client directory + template
├── deploy/
│   └── setup-scheduler.ps1  # Cloud Scheduler setup
├── deploy_helper.py         # Cloud Run deployment script
├── set_webhook.py           # Telegram webhook registration
├── sync_brain.py            # Download brain files from GCS
├── Dockerfile               # Cloud Run container
├── .env.example             # Environment variable template
├── requirements.txt         # Production dependencies
└── requirements-dev.txt     # Test dependencies
```

---

## 🧪 Design Decisions & Lessons Learned

### 1. Markdown > Database
**Decision:** Store all state in `.md` files instead of a database.

**Why it works:** LLMs are native markdown speakers. Asking Gemini to "update TASKS.md" is natural — asking it to "execute an SQL INSERT" is fragile. Plus: human-readable, git-friendly, zero infra cost.

**Tradeoff:** No ACID transactions. If the agent crashes mid-write, a file could be partially updated. Acceptable for a personal tool.

### 2. The "Soul" Pattern
**Decision:** A single `SOUL.md` file defines the agent's entire personality, rules, and protocols — and the agent can modify it.

**Why it's powerful:** Traditional chatbots lose preferences between sessions. This agent accumulates a permanent, evolving personality. After a month of use, your `SOUL.md` contains dozens of learned preferences.

**Lesson learned:** You need guardrails. Without an allowlist, the LLM could write to arbitrary files. We added path traversal protection after realizing the LLM could be instructed to write to files outside the brain directory.

### 3. Streaming + Fire-and-Forget File Updates
**Decision:** Show the user the response immediately via streaming, then apply file updates after.

**Why:** Perceived latency matters more than actual latency. The user sees the response in ~2s. The brain file updates happen silently after. This makes the bot feel instant.

### 4. Parallel Context Loading
**Decision:** Load all 6+ brain files simultaneously using `asyncio.gather()` instead of sequentially.

**Impact:** 100-300ms saved per message. Sounds small, but on a cold Cloud Run instance reading from GCS, it's noticeable.

### 5. Disable Library Retries, Own the Fallback
**Decision:** Set `attempts=1` on the Gemini client and implement our own fallback chain.

**Why:** The `google-genai` library uses `tenacity` for internal retries with exponential backoff. On a 429 (quota exhausted), it would retry for *minutes* — silently blocking the entire handler. Our fallback chain tries different models in parallel and fails fast (~10s worst case, not 5 minutes).

**Largest debugging session:** The bot appeared "dead" for 5 minutes because the library was silently retrying a quota-exhausted model. No logs, no errors, just silence. Disabling internal retries and adding `attempts=1` fixed it immediately.

### 6. Cloud Run + `asyncio.create_task` = Silent Death
**Decision (corrected):** Process webhook updates inline, not as background tasks.

**Lesson:** `asyncio.create_task()` works great on a long-running server. On Cloud Run (serverless), the instance can be killed the moment the HTTP response is sent. Background tasks die silently — no errors, no logs, just messages that never get processed. We switched to inline `await` processing.

### 7. Timeout Units Matter
**Lesson:** The `google-genai` library's `HttpOptions.timeout` is in *milliseconds*, not seconds. We set `timeout=60` thinking "60 seconds" and got `INVALID_ARGUMENT: Manually set deadline 1s is too short`. Cost us a deployment cycle. Always read the docstring.

### 8. Free Tier Juggling
**Lesson:** Different Gemini models have *separate* free tier quotas. When `gemini-3.1-pro` is exhausted, `gemini-2.0-flash` might still have quota. The fallback chain isn't just for reliability — it's a free tier optimization strategy. We use `gemma-4-31b-it` (open source) as the primary to preserve Gemini quota for heavy tasks.

### 9. SOUL.md Must Be in GCS
**Lesson:** Editing `SOUL.md` locally doesn't affect the Cloud Run agent — it reads from GCS. After updating protocols (like adding the calendar event format), you must upload to GCS. Cost us a debugging session where the agent "couldn't" create calendar events because it didn't know the protocol.

### 10. Calendar Event IDs Must Be Visible
**Lesson:** The agent can't delete or update what it can't reference. We had to include event IDs (e.g., `[abc123]`) in the calendar context so the agent could emit `<<<CALENDAR_DELETE>>>abc123<<<END_CALENDAR_DELETE>>>`. Without IDs in context, the agent would say "Done!" but nothing happened.

---

## 🔮 What's Next

- [ ] **Photo/document processing** — Send a photo of a receipt, extract and log data
- [ ] **Multi-user support** — Family members with separate brain files
- [ ] **Web dashboard** — Read-only view of tasks, CRM, weekly reviews
- [ ] **Automated inbox processing** — Agent proactively converts old inbox items to tasks
- [ ] **Voice response** — Reply with audio using TTS, not just text
- [ ] **Two-way calendar sync** — Events created directly in Google Calendar auto-create tasks

---

## 🤝 Contributing

This is a personal productivity tool, but the architecture is reusable. If you want to build your own:

1. Fork the repo
2. Edit `Gemini_Brain/SOUL.md` and `USER_CONTEXT.md` for your use case
3. Customize the task tags, CRM template, and content protocol
4. Deploy to Cloud Run (free tier handles ~100 messages/day easily)

PRs welcome for:
- New brain file types (e.g., `HABITS.md`, `GOALS.md`)
- Additional LLM provider support (Claude, GPT-4)
- Performance improvements
- Bug fixes

---

## 📄 License

MIT License. See [LICENSE](LICENSE) for details.

---

<div align="center">

**Built by [Abhinav Chittora](https://www.linkedin.com/in/abhinavchittora/)**

*~350 lines of core logic. That's the entire product.*

</div>
# Personal-AI-Assistant
Personal AI Assistant to manage day to day tasks and side hustles
