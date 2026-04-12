"""Executive Agent — Configuration."""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Telegram
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_OWNER_ID: int = int(os.getenv("TELEGRAM_OWNER_ID", "0"))

    # Gemini
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_FLASH_MODEL: str = os.getenv("GEMINI_FLASH_MODEL", "gemma-4-31b-it")
    GEMINI_PRO_MODEL: str = os.getenv("GEMINI_PRO_MODEL", "gemini-3.1-pro-preview")

    # Brain directory
    BRAIN_DIR: str = os.getenv("BRAIN_DIR", "./Gemini_Brain")

    # Schedule
    TIMEZONE: str = os.getenv("TIMEZONE", "Asia/Kolkata")
    MORNING_HOUR: int = int(os.getenv("MORNING_BRIEFING_HOUR", "8"))
    MORNING_MINUTE: int = int(os.getenv("MORNING_BRIEFING_MINUTE", "0"))
    EVENING_HOUR: int = int(os.getenv("EVENING_REVIEW_HOUR", "21"))
    EVENING_MINUTE: int = int(os.getenv("EVENING_REVIEW_MINUTE", "0"))

    # Bot
    BOT_MODE: str = os.getenv("BOT_MODE", "polling")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    # Google Calendar
    CALENDAR_ENABLED: bool = os.getenv("CALENDAR_ENABLED", "false").lower() == "true"
    GOOGLE_CREDENTIALS_FILE: str = os.getenv("GOOGLE_CREDENTIALS_FILE", "./credentials.json")
    CALENDAR_ID: str = os.getenv("CALENDAR_ID", "primary")
    MEETING_PREP_MINUTES: int = int(os.getenv("MEETING_PREP_MINUTES", "30"))

    @classmethod
    def validate(cls) -> list[str]:
        errors = []
        if not cls.TELEGRAM_BOT_TOKEN:
            errors.append("TELEGRAM_BOT_TOKEN is not set")
        if not cls.TELEGRAM_OWNER_ID:
            errors.append("TELEGRAM_OWNER_ID is not set")
        if not cls.GEMINI_API_KEY:
            errors.append("GEMINI_API_KEY is not set")
        if not os.path.isdir(cls.BRAIN_DIR):
            errors.append(f"BRAIN_DIR does not exist: {cls.BRAIN_DIR}")
        return errors
