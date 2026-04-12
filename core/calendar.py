"""Google Calendar integration — read/write access with OAuth and GCS token storage."""

import asyncio
import os
import pickle
from datetime import datetime, timedelta, timezone

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from loguru import logger

from config import Config

IST = timezone(timedelta(hours=5, minutes=30))
SCOPES = ["https://www.googleapis.com/auth/calendar"]
TOKEN_FILE = "token.pickle"
TOKEN_GCS_KEY = "calendar_token.pickle"


class CalendarClient:
    """Google Calendar API wrapper with lazy auth and GCS token persistence."""

    def __init__(self, gcs_brain=None):
        self._service = None
        self._gcs_brain = gcs_brain

    def _load_token_local(self) -> Credentials | None:
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE, "rb") as f:
                return pickle.load(f)
        return None

    def _save_token_local(self, creds: Credentials):
        with open(TOKEN_FILE, "wb") as f:
            pickle.dump(creds, f)

    def _load_token_gcs(self) -> Credentials | None:
        if not self._gcs_brain:
            return None
        try:
            blob = self._gcs_brain.bucket.blob(TOKEN_GCS_KEY)
            if not blob.exists():
                return None
            data = blob.download_as_bytes()
            return pickle.loads(data)
        except Exception as e:
            logger.warning(f"Failed to load calendar token from GCS: {e}")
            return None

    def _save_token_gcs(self, creds: Credentials):
        if not self._gcs_brain:
            return
        try:
            blob = self._gcs_brain.bucket.blob(TOKEN_GCS_KEY)
            blob.upload_from_string(pickle.dumps(creds), content_type="application/octet-stream")
            logger.info("Calendar token saved to GCS")
        except Exception as e:
            logger.error(f"Failed to save calendar token to GCS: {e}")

    def _authenticate(self) -> Credentials:
        """Authenticate: try cached token (GCS then local), refresh, or run OAuth flow."""
        creds = self._load_token_gcs() or self._load_token_local()

        if creds and creds.valid:
            return creds

        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                self._save_token_local(creds)
                self._save_token_gcs(creds)
                return creds
            except Exception as e:
                logger.warning(f"Token refresh failed: {e}")

        creds_file = Config.GOOGLE_CREDENTIALS_FILE
        if not os.path.exists(creds_file):
            raise FileNotFoundError(
                f"Google OAuth credentials not found at {creds_file}. "
                f"Download from Google Cloud Console -> APIs & Services -> Credentials -> OAuth 2.0 Client ID."
            )

        flow = InstalledAppFlow.from_client_secrets_file(creds_file, SCOPES)
        creds = flow.run_local_server(port=0)
        self._save_token_local(creds)
        self._save_token_gcs(creds)
        return creds

    @property
    def service(self):
        if self._service is None:
            creds = self._authenticate()
            self._service = build("calendar", "v3", credentials=creds)
        return self._service

    # ─── Read Operations ──────────────────────────────────

    async def get_events(self, start: datetime, end: datetime) -> list[dict]:
        """Fetch events between start and end."""
        def _fetch():
            try:
                result = self.service.events().list(
                    calendarId=Config.CALENDAR_ID,
                    timeMin=start.isoformat(),
                    timeMax=end.isoformat(),
                    singleEvents=True,
                    orderBy="startTime",
                    maxResults=250,
                ).execute()
                return result.get("items", [])
            except Exception as e:
                logger.error(f"Failed to fetch calendar events: {e}")
                return []

        return await asyncio.to_thread(_fetch)

    async def get_today_events(self) -> list[dict]:
        now = datetime.now(IST)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        return await self.get_events(start, end)

    async def get_week_events(self) -> list[dict]:
        now = datetime.now(IST)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=7)
        return await self.get_events(start, end)

    async def get_upcoming_events(self, days: int = 90) -> list[dict]:
        """Fetch events for the next N days (for planning context)."""
        now = datetime.now(IST)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=days)
        return await self.get_events(start, end)

    # ─── Write Operations ─────────────────────────────────

    async def create_event(
        self,
        title: str,
        start_time: datetime,
        end_time: datetime | None = None,
        description: str = "",
        all_day: bool = False,
    ) -> dict | None:
        """Create a calendar event. Returns the created event or None."""
        if end_time is None:
            end_time = start_time + timedelta(hours=1)

        event_body = {
            "summary": title,
            "description": description,
            "reminders": {
                "useDefault": False,
                "overrides": [{"method": "popup", "minutes": 15}],
            },
        }

        if all_day:
            event_body["start"] = {"date": start_time.strftime("%Y-%m-%d")}
            event_body["end"] = {"date": end_time.strftime("%Y-%m-%d")}
        else:
            event_body["start"] = {
                "dateTime": start_time.isoformat(),
                "timeZone": Config.TIMEZONE,
            }
            event_body["end"] = {
                "dateTime": end_time.isoformat(),
                "timeZone": Config.TIMEZONE,
            }

        def _create():
            try:
                created = self.service.events().insert(
                    calendarId=Config.CALENDAR_ID, body=event_body
                ).execute()
                logger.info(f"Created calendar event: {created.get('id')} — {title}")
                return created
            except Exception as e:
                logger.error(f"Failed to create calendar event: {e}")
                return None

        return await asyncio.to_thread(_create)

    async def delete_event(self, event_id: str) -> bool:
        def _delete():
            try:
                self.service.events().delete(
                    calendarId=Config.CALENDAR_ID, eventId=event_id
                ).execute()
                logger.info(f"Deleted calendar event: {event_id}")
                return True
            except Exception as e:
                logger.error(f"Failed to delete calendar event: {e}")
                return False

        return await asyncio.to_thread(_delete)

    async def update_event(self, event_id: str, updates: dict) -> dict | None:
        """Update an existing calendar event. `updates` can contain title, start, end, description."""
        def _update():
            try:
                existing = self.service.events().get(
                    calendarId=Config.CALENDAR_ID, eventId=event_id
                ).execute()

                if "title" in updates:
                    existing["summary"] = updates["title"]
                if "description" in updates:
                    existing["description"] = updates["description"]
                if "start" in updates:
                    start_str = updates["start"]
                    if "T" in start_str:
                        existing["start"] = {"dateTime": start_str, "timeZone": Config.TIMEZONE}
                    else:
                        existing["start"] = {"date": start_str}
                if "end" in updates:
                    end_str = updates["end"]
                    if "T" in end_str:
                        existing["end"] = {"dateTime": end_str, "timeZone": Config.TIMEZONE}
                    else:
                        existing["end"] = {"date": end_str}

                updated = self.service.events().update(
                    calendarId=Config.CALENDAR_ID, eventId=event_id, body=existing
                ).execute()
                logger.info(f"Updated calendar event: {event_id}")
                return updated
            except Exception as e:
                logger.error(f"Failed to update calendar event: {e}")
                return None

        return await asyncio.to_thread(_update)

    # ─── Formatting for Brain Context ─────────────────────

    @staticmethod
    def format_events(events: list[dict], label: str = "CALENDAR") -> str:
        """Format events into markdown for brain context, including event IDs for modification."""
        if not events:
            return f"## {label}\n(No events)"

        lines = [f"## {label}"]
        for event in events:
            event_id = event.get("id", "")
            start = event["start"].get("dateTime", event["start"].get("date", ""))
            summary = event.get("summary", "Untitled")
            description = event.get("description", "")

            try:
                if "T" in start:
                    dt = datetime.fromisoformat(start)
                    time_str = dt.strftime("%a %b %d, %I:%M %p")
                else:
                    time_str = start + " (all day)"
            except Exception:
                time_str = start

            line = f"- [{event_id}] **{time_str}**: {summary}"
            if description:
                line += f" — {description[:100]}"

            attendees = event.get("attendees", [])
            names = [a.get("displayName", a.get("email", "")) for a in attendees if not a.get("self")]
            if names:
                line += f" (with {', '.join(names[:3])})"

            lines.append(line)

        return "\n".join(lines)
