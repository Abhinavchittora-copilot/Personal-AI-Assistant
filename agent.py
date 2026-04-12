"""
Executive Agent — Local Edition (Polling Mode).

Connects Telegram → Gemini → Markdown Files.
All core logic lives in core/ — this file wires it together.
"""

import os
import sys

import static_ffmpeg
static_ffmpeg.add_paths()

from loguru import logger
from telegram.ext import Application, CommandHandler, MessageHandler, filters

from config import Config
from core.brain import Brain
from core.gemini_engine import GeminiEngine
from core.handlers import (
    OwnerFilter, error_handler,
    make_handle_message, make_handle_voice, make_commands,
)

# ═══════════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════════

logger.remove()
logger.add(
    sys.stderr,
    level=Config.LOG_LEVEL,
    format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | <level>{message}</level>",
)
logger.add("logs/agent.log", rotation="10 MB", retention="30 days", level="DEBUG")

# ═══════════════════════════════════════════════════════════
# INITIALIZE CORE
# ═══════════════════════════════════════════════════════════

brain = Brain(Config.BRAIN_DIR)
gemini_engine = GeminiEngine()
conversation_history: list[dict] = []
owner_filter = OwnerFilter()

# Calendar (optional)
calendar_client = None
if Config.CALENDAR_ENABLED:
    from core.calendar import CalendarClient
    calendar_client = CalendarClient()
    logger.info("📅 Calendar integration enabled")

# Create handlers bound to our brain/engine/calendar
handle_message = make_handle_message(brain, gemini_engine, conversation_history, calendar_client)
handle_voice = make_handle_voice(brain, gemini_engine, conversation_history, calendar_client)
commands = make_commands(brain, gemini_engine, conversation_history, calendar_client)

# Re-export for scheduler.py
from core.parser import parse_response  # noqa: E402, F401


# ═══════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════

def main():
    """Entry point — start the agent in polling mode."""
    static_ffmpeg.add_paths()

    errors = Config.validate()
    if errors:
        for e in errors:
            logger.error(f"❌ {e}")
        logger.error("Fix your .env file and try again.")
        sys.exit(1)

    os.makedirs("logs", exist_ok=True)

    logger.info("=" * 50)
    logger.info("🧠 Executive Agent — Starting Up (Local)")
    logger.info(f"📁 Brain: {Config.BRAIN_DIR}")
    logger.info("=" * 50)

    from scheduler import start_scheduler

    async def post_init(application: Application) -> None:
        start_scheduler(application)
        await application.bot.send_message(
            chat_id=Config.TELEGRAM_OWNER_ID,
            text="🟢 *Executive Agent is Online & Syncing*",
            parse_mode="Markdown",
        )

    app = (
        Application.builder()
        .token(Config.TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    # Register handlers
    for name, handler in commands.items():
        app.add_handler(CommandHandler(name, handler, filters=owner_filter))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & owner_filter, handle_message))
    app.add_handler(MessageHandler(filters.VOICE & owner_filter, handle_voice))
    app.add_error_handler(error_handler)

    logger.info(f"🚀 Bot mode: {Config.BOT_MODE}")
    app.run_polling(allowed_updates=["message"], drop_pending_updates=True)


if __name__ == "__main__":
    main()
