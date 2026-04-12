"""Gemini Engine — Thin wrapper around the Gemini API with fallback chain."""

import asyncio
from datetime import datetime, timezone, timedelta

from google import genai
from google.genai import types
from loguru import logger

from config import Config

# IST timezone (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))


class GeminiEngine:
    """Gemini API wrapper with smart model selection and reliable fallback."""

    # Intents that benefit from the Pro model
    PRO_TRIGGERS = [
        "draft", "linkedin", "write", "brief me", "prepare",
        "summarize", "weekly review", "analyze",
    ]

    def __init__(self):
        self.client = genai.Client(
            api_key=Config.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=60_000,  # 60s in milliseconds
                retryOptions=types.HttpRetryOptions(
                    attempts=1,  # No internal retries — our fallback chain handles it
                ),
            ),
        )
        logger.info(f"Gemini initialized (Flash: {Config.GEMINI_FLASH_MODEL})")

    def _pick_model(self, message: str) -> str:
        """Use Pro for content generation tasks, Flash for everything else."""
        msg_lower = message.lower()
        if any(trigger in msg_lower for trigger in self.PRO_TRIGGERS):
            logger.debug("Using Pro model (content/analysis task)")
            return Config.GEMINI_PRO_MODEL
        return Config.GEMINI_FLASH_MODEL

    def _build_contents(self, full_context: str, user_message: str,
                        conversation_history: list[dict] | None = None,
                        audio_data: bytes | None = None) -> list:
        """Build the contents array for a Gemini request."""
        parts = []

        prompt = f"""Here is your complete knowledge base:

{full_context}

---

**Current date/time:** {datetime.now(IST).strftime('%A, %B %d, %Y at %I:%M %p IST')}

**User's message:**
{user_message if user_message else "[User sent a voice message]"}

---

Respond to the user. If any brain files need updating, include FILE_UPDATE or FILE_APPEND blocks AFTER your response.
"""
        parts.append(types.Part.from_text(text=prompt))

        if audio_data:
            parts.append(types.Part.from_bytes(data=audio_data, mime_type="audio/mp3"))

        contents = []
        if conversation_history:
            for msg in conversation_history[-6:]:
                role = "user" if msg["role"] == "user" else "model"
                contents.append(
                    types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])])
                )

        contents.append(types.Content(role="user", parts=parts))
        return contents

    def _get_fallback_models(self, primary_model: str) -> list[str]:
        """Return ordered list of models to try (deduplicated)."""
        return list(dict.fromkeys([
            primary_model,
            "gemini-2.5-flash",
            "gemini-2.0-flash",
        ]))

    async def _try_model(self, model: str, contents: list, config) -> str | None:
        """Try a single model. Returns text on success, None on transient failure."""
        try:
            response = await self.client.aio.models.generate_content(
                model=model, contents=contents, config=config,
            )
            return response.text
        except Exception as e:
            err_str = str(e).lower()
            if any(x in err_str for x in ["503", "unavailable", "429", "resource", "quota", "exhausted"]):
                logger.warning(f"Model {model} unavailable, falling back...")
                return None
            logger.error(f"Gemini API error ({model}): {e}")
            raise

    async def ask(self, system_instruction: str, full_context: str, user_message: str,
                  conversation_history: list[dict] = None, audio_data: bytes = None) -> str:
        """
        Non-streaming call with reliable fallback.
        Tries primary model first, on transient failure fans out to fallbacks in parallel.
        """
        contents = self._build_contents(full_context, user_message, conversation_history, audio_data)
        config = types.GenerateContentConfig(system_instruction=system_instruction, temperature=0.7)
        primary_model = self._pick_model(user_message)
        models = self._get_fallback_models(primary_model)

        # Try primary first
        try:
            result = await self._try_model(models[0], contents, config)
            if result is not None:
                return result
        except Exception:
            pass  # Non-transient error on primary, try fallbacks

        # Primary failed transiently — try remaining models in parallel
        if len(models) > 1:
            logger.info("Primary model failed, trying fallbacks in parallel...")
            tasks = [self._try_model(m, contents, config) for m in models[1:]]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, str) and r is not None:
                    return r

        return "⚠️ All models are currently unavailable. Please try again in a moment."

    async def ask_stream(self, system_instruction: str, full_context: str, user_message: str,
                         conversation_history: list[dict] = None, audio_data: bytes = None):
        """
        Returns an async stream of responses from Gemini.
        Tries primary model first, on failure fans out to fallbacks.
        """
        contents = self._build_contents(full_context, user_message, conversation_history, audio_data)
        config = types.GenerateContentConfig(system_instruction=system_instruction, temperature=0.7)
        primary_model = self._pick_model(user_message)
        models = self._get_fallback_models(primary_model)

        for attempt_model in models:
            try:
                return await self.client.aio.models.generate_content_stream(
                    model=attempt_model, contents=contents, config=config,
                )
            except Exception as e:
                err_str = str(e).lower()
                if any(x in err_str for x in ["503", "unavailable", "429", "resource", "quota", "exhausted"]):
                    logger.warning(f"Stream: Model {attempt_model} unavailable, trying fallback...")
                    continue
                logger.error(f"Gemini streaming error ({attempt_model}): {e}")
                return None

        logger.error("All models unavailable for streaming.")
        return None
