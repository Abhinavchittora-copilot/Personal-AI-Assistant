"""Shared Telegram handlers for Executive Agent."""

import asyncio
import io
import json
import time
from datetime import datetime, timezone, timedelta

from loguru import logger
from pydub import AudioSegment
from telegram import Update
from telegram.ext import ContextTypes, filters

from config import Config
from core.parser import parse_response

# IST timezone (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))


class OwnerFilter(filters.MessageFilter):
    """Only accept messages from the bot owner."""
    def filter(self, message) -> bool:
        if not message.from_user:
            return False
        is_owner = message.from_user.id == Config.TELEGRAM_OWNER_ID
        if not is_owner:
            logger.warning(f"Blocked message from non-owner: {message.from_user.id}")
        return is_owner


# UI update throttle interval (seconds)
STREAM_THROTTLE = 0.6


async def _safe_edit(msg_handle, text: str, with_cursor: bool = False):
    """Edit a message with Markdown fallback."""
    display = (text + " ▌") if with_cursor else text
    try:
        await msg_handle.edit_text(display, parse_mode="Markdown")
    except Exception:
        try:
            await msg_handle.edit_text(display)
        except Exception:
            pass


async def _process_stream(stream, msg_handle) -> tuple[str, str]:
    """Process a Gemini stream, updating Telegram UI progressively.
    Returns (full_response, visible_response).
    Raises on mid-stream errors (caller should handle)."""
    full_response = ""
    visible_response = ""
    last_ui_update = datetime.now()
    is_streaming_files = False
    ttft = None
    stream_start = time.time()

    async for chunk in stream:
        if ttft is None:
            ttft = time.time() - stream_start
            logger.debug(f"⏱️ TTFT: {ttft:.2f}s")

        chunk_text = chunk.text
        full_response += chunk_text

        if "<<<" in chunk_text or is_streaming_files:
            is_streaming_files = True
        else:
            visible_response += chunk_text

        now = datetime.now()
        if (now - last_ui_update).total_seconds() > STREAM_THROTTLE and visible_response.strip():
            await _safe_edit(msg_handle, visible_response, with_cursor=True)
            last_ui_update = now

    return full_response, visible_response


async def _convert_audio(voice_buffer: io.BytesIO) -> bytes:
    """Convert voice audio to MP3 in a thread (non-blocking)."""
    def _do_convert():
        audio = AudioSegment.from_file(voice_buffer)
        mp3_buffer = io.BytesIO()
        audio.export(mp3_buffer, format="mp3")
        return mp3_buffer.getvalue()

    return await asyncio.to_thread(_do_convert)


async def _get_calendar_context(calendar_client) -> str:
    """Load calendar context if calendar is enabled."""
    if not Config.CALENDAR_ENABLED or calendar_client is None:
        return ""
    try:
        today_events = await calendar_client.get_today_events()
        week_events = await calendar_client.get_week_events()
        parts = []
        parts.append(calendar_client.format_events(today_events, "TODAY'S CALENDAR"))
        # Only add week view if there are events beyond today
        if len(week_events) > len(today_events):
            parts.append(calendar_client.format_events(week_events, "THIS WEEK'S CALENDAR"))
        return "\n\n".join(parts)
    except Exception as e:
        logger.warning("Failed to load calendar context: {}".format(e))
        return ""


async def _process_calendar_actions(calendar_client, calendar_actions: list[dict]):
    """Process calendar action blocks — create, delete, or update events."""
    if not Config.CALENDAR_ENABLED or calendar_client is None or not calendar_actions:
        return
    for action_item in calendar_actions:
        action = action_item.get("action")
        data = action_item.get("data", "")
        try:
            if action == "create":
                parsed = json.loads(data)
                title = parsed.get("title", "Untitled")
                start_str = parsed.get("start")
                end_str = parsed.get("end")
                description = parsed.get("description", "")
                all_day = parsed.get("all_day", False)

                start_time = datetime.fromisoformat(start_str) if start_str else None
                end_time = datetime.fromisoformat(end_str) if end_str else None

                if not start_time:
                    logger.warning(f"Skipping calendar event with no start time: {title}")
                    continue

                await calendar_client.create_event(
                    title=title, start_time=start_time, end_time=end_time,
                    description=description, all_day=all_day,
                )

            elif action == "delete":
                event_id = data.strip()
                if event_id:
                    await calendar_client.delete_event(event_id)

            elif action == "update":
                parsed = json.loads(data)
                event_id = parsed.pop("event_id", "")
                if event_id:
                    await calendar_client.update_event(event_id, parsed)

        except (json.JSONDecodeError, ValueError) as e:
            logger.warning("Failed to process calendar action {}: {}".format(action, e))


def make_handle_message(brain, gemini_engine, conversation_history: list, calendar_client=None):
    """Factory that creates a handle_message handler bound to the given brain/engine."""

    async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
        start_time = time.time()

        message = update.message.text
        if not message:
            return

        user = update.effective_user
        logger.info(f"📩 {user.first_name}: {message[:80]}")

        msg_handle = await update.message.reply_text("🤔 *Thinking...*", parse_mode="Markdown")

        # 1. Load brain context + calendar (async parallel I/O)
        soul = brain.read_file("SOUL.md")
        cal_ctx = await _get_calendar_context(calendar_client)
        full_context = await brain.load_full_context(user_message=message, calendar_context=cal_ctx)
        context_load_time = time.time() - start_time

        # 2. Get streaming response, with fallback to non-streaming on mid-stream errors
        stream = await gemini_engine.ask_stream(
            system_instruction=soul,
            full_context=full_context,
            user_message=message,
            conversation_history=conversation_history,
        )

        if not stream:
            await msg_handle.edit_text("⚠️ Couldn't reach the AI backend. Please try again.")
            return

        # 3. Process stream with UI updates
        try:
            full_response, visible_response = await _process_stream(stream, msg_handle)
        except Exception as stream_err:
            logger.warning("Stream failed mid-way, falling back to non-streaming: {}".format(type(stream_err).__name__))
            # Fallback: non-streaming ask()
            full_response = await gemini_engine.ask(
                system_instruction=soul,
                full_context=full_context,
                user_message=message,
                conversation_history=conversation_history,
            )
            visible_response = full_response
            if "<<<" in full_response:
                visible_response = full_response.split("<<<")[0].strip()

        # 4. Final UI update
        if not visible_response.strip():
            visible_response = "I've updated your brain files."
        await _safe_edit(msg_handle, visible_response)

        # 5. Background: Parse and execute file operations + calendar actions
        _, file_ops, calendar_actions = parse_response(full_response)
        for action, filename, content in file_ops:
            if action == "update":
                brain.write_file(filename, content)
            elif action == "append":
                brain.append_file(filename, content)
            logger.info(f"📝 {action}: {filename}")

        await _process_calendar_actions(calendar_client, calendar_actions)

        # 6. Log & update history
        brain.log_interaction(message, visible_response)
        conversation_history.append({"role": "user", "content": message})
        conversation_history.append({"role": "model", "content": full_response})
        conversation_history[:] = conversation_history[-20:]

        total_time = time.time() - start_time
        logger.info(
            f"✅ Complete in {total_time:.2f}s | "
            f"Context: {context_load_time:.2f}s | "
            f"Chars: {len(full_response)}"
        )

    return handle_message


def make_handle_voice(brain, gemini_engine, conversation_history: list, calendar_client=None):
    """Factory that creates a handle_voice handler bound to the given brain/engine."""

    async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
        start_time = time.time()
        user = update.effective_user
        logger.info(f"🎤 {user.first_name} sent a voice message")

        msg_handle = await update.message.reply_text("🎧 *Listening...*", parse_mode="Markdown")

        try:
            # 1. Download voice file
            voice = update.message.voice
            file = await context.bot.get_file(voice.file_id)
            voice_buffer = io.BytesIO()
            await file.download_to_memory(voice_buffer)
            voice_buffer.seek(0)

            # 2. Convert audio in a thread (non-blocking)
            mp3_data = await _convert_audio(voice_buffer)

            # 3. Load brain context + calendar (parallel I/O)
            soul = brain.read_file("SOUL.md")
            cal_ctx = await _get_calendar_context(calendar_client)
            full_context = await brain.load_full_context(user_message="[voice note]", calendar_context=cal_ctx)
            context_load_time = time.time() - start_time

            # 4. Get streaming response, with fallback to non-streaming
            await msg_handle.edit_text("🧠 *Processing voice...*", parse_mode="Markdown")
            stream = await gemini_engine.ask_stream(
                system_instruction=soul,
                full_context=full_context,
                user_message="",
                conversation_history=conversation_history,
                audio_data=mp3_data,
            )

            if not stream:
                await msg_handle.edit_text("⚠️ Couldn't process that voice note. Please try again.")
                return

            # 5. Process stream with UI updates
            try:
                full_response, visible_response = await _process_stream(stream, msg_handle)
            except Exception as stream_err:
                logger.warning("Voice stream failed, falling back: {}".format(type(stream_err).__name__))
                full_response = await gemini_engine.ask(
                    system_instruction=soul,
                    full_context=full_context,
                    user_message="",
                    conversation_history=conversation_history,
                    audio_data=mp3_data,
                )
                visible_response = full_response
                if "<<<" in full_response:
                    visible_response = full_response.split("<<<")[0].strip()

            # 6. Final UI update
            if not visible_response.strip():
                visible_response = "I've updated your brain files."
            await _safe_edit(msg_handle, visible_response)

            # 7. File operations + calendar actions
            _, file_ops, calendar_actions = parse_response(full_response)
            for action, filename, content in file_ops:
                if action == "update":
                    brain.write_file(filename, content)
                elif action == "append":
                    brain.append_file(filename, content)
                logger.info(f"📝 {action}: {filename}")

            await _process_calendar_actions(calendar_client, calendar_actions)

            # 8. Memory & history
            brain.log_interaction("[Voice Note]", visible_response)
            conversation_history.append({"role": "user", "content": "[Sent a voice note]"})
            conversation_history.append({"role": "model", "content": full_response})
            conversation_history[:] = conversation_history[-20:]

            total_time = time.time() - start_time
            logger.info(f"✅ Voice processed in {total_time:.2f}s | Context: {context_load_time:.2f}s")

        except Exception as e:
            logger.error(f"Voice processing error: {e}")
            await msg_handle.edit_text("⚠️ Couldn't process that voice note. Please try again.")

    return handle_voice


def make_commands(brain, gemini_engine, conversation_history: list, calendar_client=None):
    """Create all slash command handlers bound to the given brain/engine."""

    async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "🧠 *Executive Agent — Online*\n\n"
            "I'm your personal Chief of Staff. Just talk to me naturally.\n\n"
            "• Add tasks: _\"Send invoice to Rahul by Friday\"_\n"
            "• Brain dump: _\"Idea: PM to AI PM transition playbook\"_\n"
            "• CRM: _\"Had a call with Priya, she wants...\"_\n"
            "• LinkedIn: _\"Draft a post about agentic AI\"_\n"
            "• Voice: Send a voice note and I'll process it\n\n"
            "/help for more | /today for agenda | /status for health check",
            parse_mode="Markdown",
        )

    async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "🧠 *Executive Agent*\n\n"
            "*Just talk naturally.* I understand context.\n\n"
            "📋 *Tasks:* \"Add X\", \"Done with X\", \"What's due today?\"\n"
            "💡 *Ideas:* \"Idea: ...\" or any freeform thought\n"
            "🧑‍💼 *CRM:* \"Met Rahul, he wants...\", \"Brief me on Priya\"\n"
            "✍️ *LinkedIn:* \"Draft a post about X\"\n"
            "🎤 *Voice:* Send a voice note\n\n"
            "*Commands:*\n"
            "/today — Today's agenda\n"
            "/inbox — Unprocessed brain dumps\n"
            "/tasks — Current task board\n"
            "/reset — Clear chat context\n"
            "/status — Bot health check\n"
            "/soul — View current protocols",
            parse_mode="Markdown",
        )

    async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.chat.send_action("typing")
        soul = brain.read_file("SOUL.md")
        cal_ctx = await _get_calendar_context(calendar_client)
        full_context = await brain.load_full_context(user_message="briefing summary today", calendar_context=cal_ctx)
        raw = await gemini_engine.ask(
            system_instruction=soul,
            full_context=full_context,
            user_message="Give me my daily briefing. What's on my plate today? Any overdue tasks? Any meetings to prep for? Include calendar events.",
        )
        reply, file_ops, calendar_events = parse_response(raw)
        for action, filename, content in file_ops:
            if action == "update":
                brain.write_file(filename, content)
            elif action == "append":
                brain.append_file(filename, content)
        try:
            await update.message.reply_text(reply, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(reply)

    async def cmd_inbox(update: Update, context: ContextTypes.DEFAULT_TYPE):
        inbox = brain.read_file("INBOX.md")
        if inbox.strip().endswith("---"):
            await update.message.reply_text("📥 Inbox is empty. Your mind is clear 🧘")
        else:
            try:
                await update.message.reply_text(f"📥 *INBOX*\n\n{inbox[-3000:]}", parse_mode="Markdown")
            except Exception:
                await update.message.reply_text(f"📥 INBOX\n\n{inbox[-3000:]}")

    async def cmd_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
        tasks = brain.read_file("TASKS.md")
        try:
            await update.message.reply_text(tasks[:4000], parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(tasks[:4000])

    async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
        conversation_history.clear()
        await update.message.reply_text("🔄 Chat context cleared. Fresh start.")

    async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
        cal_status = "📅 Calendar: ON" if Config.CALENDAR_ENABLED and calendar_client else "📅 Calendar: OFF"
        await update.message.reply_text(
            f"🟢 *Agent Online*\n"
            f"💬 Context: {len(conversation_history)} messages\n"
            f"🧠 Model: {Config.GEMINI_FLASH_MODEL}\n"
            f"{cal_status}\n"
            f"🕐 {datetime.now(IST).strftime('%I:%M %p IST')}",
            parse_mode="Markdown",
        )

    async def cmd_soul(update: Update, context: ContextTypes.DEFAULT_TYPE):
        soul = brain.read_file("SOUL.md")
        try:
            await update.message.reply_text(soul[:4000], parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(soul[:4000])

    async def cmd_calendar(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not Config.CALENDAR_ENABLED or calendar_client is None:
            await update.message.reply_text("📅 Calendar integration is not enabled. Set CALENDAR_ENABLED=true in .env")
            return
        await update.message.chat.send_action("typing")
        try:
            week_events = await calendar_client.get_week_events()
            formatted = calendar_client.format_events(week_events, "THIS WEEK'S CALENDAR")
            try:
                await update.message.reply_text(formatted[:4000], parse_mode="Markdown")
            except Exception:
                await update.message.reply_text(formatted[:4000])
        except Exception as e:
            logger.error("Calendar command failed: {}".format(e))
            await update.message.reply_text("⚠️ Couldn't fetch calendar events. Please try again.")

    return {
        "start": cmd_start,
        "help": cmd_help,
        "today": cmd_today,
        "inbox": cmd_inbox,
        "tasks": cmd_tasks,
        "reset": cmd_reset,
        "status": cmd_status,
        "soul": cmd_soul,
        "calendar": cmd_calendar,
    }


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Global error handler — log everything, only show generic message to user."""
    err_str = str(context.error)
    # Silently log transient network errors
    if any(x in err_str for x in [
        "ConnectError", "NetworkError", "getaddrinfo", "ReadError",
        "TimeoutError", "Timeout", "RetryAfter", "Flood control",
    ]):
        logger.warning(f"Transient error (silenced): {context.error}")
        return

    logger.error("Unhandled error: {}".format(repr(context.error)))
    if update and update.effective_message:
        try:
            await update.effective_message.reply_text("⚠️ Something went wrong. Please try again.")
        except Exception:
            pass
