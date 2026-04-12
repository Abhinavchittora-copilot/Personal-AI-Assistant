"""
Executive Agent — Cloud Run Edition.
Webhook-based, GCS-backed, serverless — now with streaming.
"""

import asyncio
import os
import re
import time

from datetime import datetime
from contextlib import asynccontextmanager

from google.cloud import storage
from loguru import logger
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from telegram import Bot, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import Config
from core.brain import Brain, _is_allowed_file
from core.gemini_engine import GeminiEngine
from core.parser import parse_response
from core.handlers import (
    OwnerFilter, error_handler,
    make_handle_message, make_handle_voice, make_commands,
)


# ═══════════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════════

logger.remove()
logger.add(
    "logs/agent.log", rotation="10 MB", retention="7 days", level="DEBUG"
)
logger.add(
    lambda msg: print(msg, end=""),
    level=Config.LOG_LEVEL,
    format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | <level>{message}</level>",
)


# ═══════════════════════════════════════════════════════════
# GCS-BACKED BRAIN (extends core Brain with GCS + caching)
# ═══════════════════════════════════════════════════════════

class GCSBrain(Brain):
    """Reads and writes brain .md files from Google Cloud Storage with in-memory cache."""

    def __init__(self, bucket_name: str):
        # We don't call super().__init__ because we don't use local filesystem
        self.storage_client = storage.Client()
        self.bucket = self.storage_client.bucket(bucket_name)
        self.prefix = "Gemini_Brain"
        self._cache: dict[str, str] = {}
        self._cache_time: dict[str, float] = {}
        self._cache_ttl = 60  # seconds
        logger.info(f"GCS Brain initialized: gs://{bucket_name}/{self.prefix}/")

    def _blob(self, filename: str):
        return self.bucket.blob(f"{self.prefix}/{filename}")

    def read_file(self, filename: str) -> str:
        # Check cache first
        now = time.time()
        if filename in self._cache and (now - self._cache_time.get(filename, 0)) < self._cache_ttl:
            return self._cache[filename]

        blob = self._blob(filename)
        try:
            content = blob.download_as_text()
            self._cache[filename] = content
            self._cache_time[filename] = now
            return content
        except Exception:
            logger.warning(f"Brain file not found in GCS: {filename}")
            return ""

    def write_file(self, filename: str, content: str):
        if not _is_allowed_file(filename):
            logger.error(f"🚫 Write blocked — file not in allowlist: {filename}")
            return
        blob = self._blob(filename)
        blob.upload_from_string(content, content_type="text/markdown")
        # Invalidate cache
        self._cache[filename] = content
        self._cache_time[filename] = time.time()
        logger.info(f"Updated GCS brain file: {filename}")

    def append_file(self, filename: str, content: str):
        if not _is_allowed_file(filename):
            logger.error(f"🚫 Append blocked — file not in allowlist: {filename}")
            return
        existing = self.read_file(filename)
        self.write_file(filename, existing + content)
        logger.debug(f"Appended to GCS: {filename}")

    def read_selective_crm(self, user_message: str) -> str:
        """Smart CRM: only load relevant client files from GCS."""
        index_content = self.read_file("CRM/_INDEX.md")
        crm_parts = [f"### CLIENT DIRECTORY\n{index_content}"]

        msg_lower = user_message.lower()
        found_any = False

        blobs = list(self.storage_client.list_blobs(
            self.bucket, prefix=f"{self.prefix}/CRM/"
        ))

        for blob in blobs:
            fname = blob.name.split("/")[-1]
            if fname == "_INDEX.md" or not fname.endswith(".md"):
                continue

            name_key = fname.replace(".md", "").split("_")[0].lower()
            if name_key in msg_lower:
                logger.debug(f"🎯 Selective CRM hit: {fname}")
                content = blob.download_as_text()
                crm_parts.append(f"### FULL CLIENT FILE: CRM/{fname}\n{content}")
                found_any = True

        if not found_any and any(kw in msg_lower for kw in ["client", "crm", "summary"]):
            logger.debug("📂 Loading all CRM files for general query")
            for blob in blobs:
                fname = blob.name.split("/")[-1]
                if fname == "_INDEX.md" or not fname.endswith(".md"):
                    continue
                content = blob.download_as_text()
                crm_parts.append(f"### FILE: CRM/{fname}\n{content}")

        return "\n\n---\n\n".join(crm_parts)


# ═══════════════════════════════════════════════════════════
# INITIALIZE CORE COMPONENTS
# ═══════════════════════════════════════════════════════════

os.makedirs("logs", exist_ok=True)

GCS_BUCKET = os.getenv("GCS_BUCKET", "your-gcs-bucket-name")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
CRON_SECRET = os.getenv("CRON_SECRET", "")

brain = GCSBrain(GCS_BUCKET)
gemini_engine = GeminiEngine()
conversation_history: list[dict] = []
owner_filter = OwnerFilter()

# Calendar (optional, with GCS token storage)
calendar_client = None
if Config.CALENDAR_ENABLED:
    from core.calendar import CalendarClient
    calendar_client = CalendarClient(gcs_brain=brain)
    logger.info("📅 Calendar integration enabled (GCS token storage)")

# Build handlers from shared core
handle_message = make_handle_message(brain, gemini_engine, conversation_history, calendar_client)
handle_voice = make_handle_voice(brain, gemini_engine, conversation_history, calendar_client)
commands = make_commands(brain, gemini_engine, conversation_history, calendar_client)

# Telegram bot
telegram_bot = Bot(token=Config.TELEGRAM_BOT_TOKEN)

# python-telegram-bot Application
ptb_app = (
    Application.builder()
    .token(Config.TELEGRAM_BOT_TOKEN)
    .build()
)


# ═══════════════════════════════════════════════════════════
# REGISTER HANDLERS
# ═══════════════════════════════════════════════════════════

for name, handler in commands.items():
    ptb_app.add_handler(CommandHandler(name, handler, filters=owner_filter))
ptb_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & owner_filter, handle_message))
ptb_app.add_handler(MessageHandler(filters.VOICE & owner_filter, handle_voice))
ptb_app.add_error_handler(error_handler)


# ═══════════════════════════════════════════════════════════
# STARLETTE WEBHOOK SERVER (Cloud Run)
# ═══════════════════════════════════════════════════════════

PROCESSED_UPDATES: set[int] = set()


async def telegram_webhook(request: Request):
    """Receives updates from Telegram webhook with secret token validation."""
    # Validate webhook secret if configured
    if WEBHOOK_SECRET:
        token = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if token != WEBHOOK_SECRET:
            logger.warning("🚫 Webhook request with invalid secret token")
            return JSONResponse({"ok": False}, status_code=403)

    data = await request.json()
    update_id = data.get("update_id")

    if update_id in PROCESSED_UPDATES:
        logger.info(f"Skipping duplicate update: {update_id}")
        return JSONResponse({"ok": True})

    PROCESSED_UPDATES.add(update_id)
    if len(PROCESSED_UPDATES) > 1000:
        PROCESSED_UPDATES.clear()

    try:
        update = Update.de_json(data, ptb_app.bot)
        # Process inline — Cloud Run kills background tasks on instance shutdown
        await ptb_app.process_update(update)
    except Exception as e:
        logger.error("Error handling update: {}".format(repr(e)))

    return JSONResponse({"ok": True})


def _verify_cron(request: Request) -> bool:
    """Verify cron request authenticity."""
    # Cloud Scheduler adds this header
    if request.headers.get("X-CloudScheduler", "") == "true":
        return True
    # Fallback: shared secret
    if CRON_SECRET and request.headers.get("X-Cron-Secret", "") == CRON_SECRET:
        return True
    # If no secrets configured, allow (backwards compatible)
    if not CRON_SECRET:
        return True
    return False


async def cron_morning(request: Request):
    """Morning Briefing + Overdue Check."""
    if not _verify_cron(request):
        return JSONResponse({"ok": False}, status_code=403)

    logger.info("⏰ Cron: Morning Briefing")
    soul = brain.read_file("SOUL.md")

    # Load calendar context if available
    cal_ctx = ""
    if Config.CALENDAR_ENABLED and calendar_client:
        try:
            today_events = await calendar_client.get_today_events()
            week_events = await calendar_client.get_week_events()
            cal_ctx = calendar_client.format_events(today_events, "TODAY'S CALENDAR")
            if len(week_events) > len(today_events):
                cal_ctx += "\n\n" + calendar_client.format_events(week_events, "REST OF WEEK")
        except Exception as e:
            logger.warning(f"Calendar unavailable for cron morning: {e}")

    ctx = await brain.load_full_context(user_message="briefing summary today", calendar_context=cal_ctx)
    raw = await gemini_engine.ask(
        system_instruction=soul,
        full_context=ctx,
        user_message=(
            "It's morning. Generate my daily briefing:\n"
            "1. Tasks due today?\n2. Overdue tasks?\n"
            "3. What meetings do I have today? (check calendar AND CRM)\n4. Short motivational note.\n"
            "Keep it concise and mobile-friendly."
        ),
    )
    reply, file_ops, _ = parse_response(raw)
    for action, filename, content in file_ops:
        if action == "update":
            brain.write_file(filename, content)
        elif action == "append":
            brain.append_file(filename, content)
    if reply and "NO_OVERDUE" not in reply:
        try:
            await telegram_bot.send_message(
                chat_id=Config.TELEGRAM_OWNER_ID, text=reply, parse_mode="Markdown"
            )
        except Exception:
            await telegram_bot.send_message(chat_id=Config.TELEGRAM_OWNER_ID, text=reply)
    return JSONResponse({"ok": True, "sent": True})


async def cron_evening(request: Request):
    """Evening Review."""
    if not _verify_cron(request):
        return JSONResponse({"ok": False}, status_code=403)

    logger.info("⏰ Cron: Evening Review")
    soul = brain.read_file("SOUL.md")
    ctx = await brain.load_full_context(user_message="evening review summary")
    inbox = brain.read_file("INBOX.md")
    inbox_count = inbox.count("### ")
    raw = await gemini_engine.ask(
        system_instruction=soul,
        full_context=ctx,
        user_message=(
            f"Evening review:\n"
            f"1. Accomplishments today?\n2. Pending tasks?\n"
            f"3. {inbox_count} inbox items — list each and ask: Task, Draft, or Archive?\n"
            f"4. Brief motivational close.\nKeep it mobile-friendly."
        ),
    )
    reply, file_ops, _ = parse_response(raw)
    for action, filename, content in file_ops:
        if action == "update":
            brain.write_file(filename, content)
        elif action == "append":
            brain.append_file(filename, content)
    if reply:
        try:
            await telegram_bot.send_message(
                chat_id=Config.TELEGRAM_OWNER_ID, text=reply, parse_mode="Markdown"
            )
        except Exception:
            await telegram_bot.send_message(chat_id=Config.TELEGRAM_OWNER_ID, text=reply)
    return JSONResponse({"ok": True})


async def cron_weekly(request: Request):
    """Weekly Review."""
    if not _verify_cron(request):
        return JSONResponse({"ok": False}, status_code=403)

    logger.info("⏰ Cron: Weekly Review")
    soul = brain.read_file("SOUL.md")
    ctx = await brain.load_full_context(user_message="weekly review analyze")
    raw = await gemini_engine.ask(
        system_instruction=soul,
        full_context=ctx,
        user_message=(
            "Generate my weekly review:\n"
            "1. Tasks completed this week\n2. Tasks pending\n"
            "3. Key client interactions\n4. Inbox items needing attention\n"
            "5. One insight about my work habits\n"
            "6. Top 3 priorities for next week\n\n"
            "Also output as FILE_UPDATE to WEEKLY_REVIEW.md."
        ),
    )
    reply, file_ops, _ = parse_response(raw)
    for action, filename, content in file_ops:
        if action == "update":
            brain.write_file(filename, content)
        elif action == "append":
            brain.append_file(filename, content)
    if reply:
        try:
            await telegram_bot.send_message(
                chat_id=Config.TELEGRAM_OWNER_ID, text=reply, parse_mode="Markdown"
            )
        except Exception:
            await telegram_bot.send_message(chat_id=Config.TELEGRAM_OWNER_ID, text=reply)
    return JSONResponse({"ok": True})


async def health(request: Request):
    return PlainTextResponse("🧠 Executive Agent — Cloud Run — Online")


# ─── Starlette Lifecycle ──────────────────────────────────

@asynccontextmanager
async def lifespan(app_instance: Starlette):
    await ptb_app.initialize()
    await ptb_app.start()
    logger.info("🚀 Cloud Run agent started — webhook mode")
    yield
    await ptb_app.stop()
    await ptb_app.shutdown()


# ─── App Routes ───────────────────────────────────────────

routes = [
    Route("/webhook", telegram_webhook, methods=["POST"]),
    Route("/cron/morning", cron_morning, methods=["POST", "GET"]),
    Route("/cron/evening", cron_evening, methods=["POST", "GET"]),
    Route("/cron/weekly", cron_weekly, methods=["POST", "GET"]),
    Route("/health", health, methods=["GET"]),
    Route("/", health, methods=["GET"]),
]

app = Starlette(
    routes=routes,
    lifespan=lifespan,
)
