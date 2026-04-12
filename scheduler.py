"""
Scheduler — Proactive behaviors (morning briefing, evening review, overdue checks).
"""

from datetime import datetime, timezone, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from loguru import logger

from config import Config
from core.parser import parse_response

# IST timezone (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))

# Lazy imports to avoid circular dependency
_brain = None
_gemini = None
_bot = None


def _init_components(app):
    """Initialize brain and gemini from agent.py."""
    global _brain, _gemini, _bot
    from agent import brain, gemini_engine
    _brain = brain
    _gemini = gemini_engine
    _bot = app.bot


async def _send(text: str):
    """Send a proactive message to the owner."""
    try:
        await _bot.send_message(
            chat_id=Config.TELEGRAM_OWNER_ID,
            text=text,
            parse_mode="Markdown",
        )
    except Exception as e:
        logger.error(f"Failed to send scheduled message: {e}")
        try:
            await _bot.send_message(chat_id=Config.TELEGRAM_OWNER_ID, text=text)
        except Exception:
            pass


async def morning_briefing():
    """Morning briefing — today's agenda, overdue items, meeting prep."""
    logger.info("⏰ Running morning briefing")

    soul = _brain.read_file("SOUL.md")
    context = await _brain.load_full_context()

    raw = await _gemini.ask(
        system_instruction=soul,
        full_context=context,
        user_message=(
            "It's morning. Generate my daily briefing:\n"
            "1. What tasks are due today?\n"
            "2. Any overdue tasks?\n"
            "3. Any client meetings to prep for? (check CRM files)\n"
            "4. A short motivational note based on yesterday's progress.\n"
            "Keep it concise and mobile-friendly."
        ),
    )

    reply, file_ops = parse_response(raw)
    for action, filename, content in file_ops:
        if action == "update": _brain.write_file(filename, content)
        elif action == "append": _brain.append_file(filename, content)

    _brain.log_interaction("[AUTO: Morning Briefing]", reply)
    await _send(f"☀️ *Morning Briefing*\n\n{reply}")


async def evening_review():
    """Evening review — day summary + inbox processing prompt."""
    logger.info("⏰ Running evening review")

    soul = _brain.read_file("SOUL.md")
    context = await _brain.load_full_context()
    inbox = _brain.read_file("INBOX.md")

    # Count inbox items (rough count based on ### headings)
    inbox_count = inbox.count("### ")

    raw = await _gemini.ask(
        system_instruction=soul,
        full_context=context,
        user_message=(
            f"It's evening. Generate my end-of-day review:\n"
            f"1. What did I accomplish today? (check ✅ Done section in TASKS.md)\n"
            f"2. What's still pending?\n"
            f"3. Any overdue items?\n"
            f"4. I have {inbox_count} items in my INBOX. Specifically list each one "
            f"and ask: 'Should I convert this into a task? A LinkedIn draft? Or archive it?'\n"
            f"5. Brief motivational close.\n"
            f"Keep it concise. Mobile-friendly."
        ),
    )

    reply, file_ops = parse_response(raw)
    for action, filename, content in file_ops:
        if action == "update": _brain.write_file(filename, content)
        elif action == "append": _brain.append_file(filename, content)

    _brain.log_interaction("[AUTO: Evening Review]", reply)
    await _send(f"🌙 *Evening Review*\n\n{reply}")


async def overdue_check():
    """Mid-morning check for overdue tasks."""
    logger.info("⏰ Running overdue check")
    tasks = _brain.read_file("TASKS.md")

    # Quick scan for overdue indicators
    today = datetime.now(IST).strftime("%Y-%m-%d")
    if "due:" in tasks.lower():
        soul = _brain.read_file("SOUL.md")
        context = await _brain.load_full_context()

        raw = await _gemini.ask(
            system_instruction=soul,
            full_context=context,
            user_message=(
                f"Today is {today}. Check TASKS.md for any tasks with due dates "
                f"that have passed. If there are overdue tasks, list them briefly "
                f"and ask if I want to reschedule. If nothing is overdue, don't send anything — "
                f"respond with just: NO_OVERDUE"
            ),
        )

        reply, _ = parse_response(raw)
        if "NO_OVERDUE" not in reply:
            await _send(f"⚠️ {reply}")


async def weekly_review():
    """Monday morning weekly review — generate WEEKLY_REVIEW.md."""
    logger.info("⏰ Running weekly review")

    soul = _brain.read_file("SOUL.md")
    context = await _brain.load_full_context()
    memory = _brain.read_file("MEMORY.md")

    raw = await _gemini.ask(
        system_instruction=soul,
        full_context=context,
        user_message=(
            "Generate my weekly review:\n"
            "1. Tasks completed this week (from TASKS.md ✅ Done section)\n"
            "2. Tasks still pending\n"
            "3. Key client interactions this week (from MEMORY.md and CRM/)\n"
            "4. Brain dump items that need attention (INBOX.md)\n"
            "5. One insight or pattern you notice in my work habits\n"
            "6. Top 3 priorities for next week\n\n"
            "Output the review as a user-facing message AND also as a FILE_UPDATE "
            "to WEEKLY_REVIEW.md with the full formatted review."
        ),
    )

    reply, file_ops = parse_response(raw)
    for action, filename, content in file_ops:
        if action == "update": _brain.write_file(filename, content)
        elif action == "append": _brain.append_file(filename, content)

    _brain.log_interaction("[AUTO: Weekly Review]", reply)
    await _send(f"📊 *Weekly Review*\n\n{reply}")


# ═══════════════════════════════════════════════════════════
# SCHEDULER SETUP
# ═══════════════════════════════════════════════════════════

def start_scheduler(app):
    """Configure and start all scheduled jobs."""
    _init_components(app)

    scheduler = AsyncIOScheduler(timezone=Config.TIMEZONE)

    # Morning briefing (daily)
    scheduler.add_job(
        morning_briefing,
        CronTrigger(hour=Config.MORNING_HOUR, minute=Config.MORNING_MINUTE, timezone=Config.TIMEZONE),
        id="morning_briefing",
        name="Morning Briefing",
        replace_existing=True,
    )

    # Evening review (daily)
    scheduler.add_job(
        evening_review,
        CronTrigger(hour=Config.EVENING_HOUR, minute=Config.EVENING_MINUTE, timezone=Config.TIMEZONE),
        id="evening_review",
        name="Evening Review",
        replace_existing=True,
    )

    # Overdue check (daily at 9:30 AM)
    scheduler.add_job(
        overdue_check,
        CronTrigger(hour=9, minute=30, timezone=Config.TIMEZONE),
        id="overdue_check",
        name="Overdue Check",
        replace_existing=True,
    )

    # Weekly review (Monday 9 AM)
    scheduler.add_job(
        weekly_review,
        CronTrigger(day_of_week="mon", hour=9, minute=0, timezone=Config.TIMEZONE),
        id="weekly_review",
        name="Weekly Review",
        replace_existing=True,
    )

    scheduler.start()
    logger.info(f"⏰ Scheduler started with {len(scheduler.get_jobs())} jobs")
    for job in scheduler.get_jobs():
        logger.info(f"   → {job.name}: {job.trigger}")
