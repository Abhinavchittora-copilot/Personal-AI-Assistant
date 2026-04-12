"""Brain — Reads and writes the markdown brain files."""

import asyncio
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

from loguru import logger

# IST timezone (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))

# Allowed brain file patterns (security: prevent path traversal from LLM output)
_ALLOWED_FILES = {
    "TASKS.md", "INBOX.md", "MEMORY.md", "DRAFTS.md",
    "WEEKLY_REVIEW.md", "SOUL.md", "USER_CONTEXT.md",
}
_CRM_PATTERN = re.compile(r"^CRM/[\w\-]+\.md$")


def _is_allowed_file(filename: str) -> bool:
    """Check if a filename is in the allowlist or matches CRM pattern."""
    if filename in _ALLOWED_FILES:
        return True
    if _CRM_PATTERN.match(filename):
        return True
    return False


class Brain:
    """Reads and writes the markdown brain files (local filesystem)."""

    def __init__(self, brain_dir: str):
        self.brain_dir = Path(brain_dir).resolve()
        logger.info(f"Brain directory: {self.brain_dir}")

    def _safe_path(self, filename: str) -> Path | None:
        """Resolve a filename and verify it stays within brain_dir."""
        filepath = (self.brain_dir / filename).resolve()
        if not str(filepath).startswith(str(self.brain_dir)):
            logger.error(f"🚫 Path traversal blocked: {filename}")
            return None
        return filepath

    def read_file(self, filename: str) -> str:
        """Read a brain file. Returns empty string if not found."""
        filepath = self._safe_path(filename)
        if filepath is None:
            return ""
        try:
            return filepath.read_text(encoding="utf-8")
        except FileNotFoundError:
            logger.warning(f"Brain file not found: {filename}")
            return ""
        except Exception as e:
            logger.error(f"Error reading {filename}: {e}")
            return ""

    def write_file(self, filename: str, content: str):
        """Write/overwrite a brain file (with security validation)."""
        if not _is_allowed_file(filename):
            logger.error(f"🚫 Write blocked — file not in allowlist: {filename}")
            return
        filepath = self._safe_path(filename)
        if filepath is None:
            return
        filepath.parent.mkdir(parents=True, exist_ok=True)
        filepath.write_text(content, encoding="utf-8")
        logger.info(f"Updated brain file: {filename}")

    def append_file(self, filename: str, content: str):
        """Append content to a brain file (with security validation)."""
        if not _is_allowed_file(filename):
            logger.error(f"🚫 Append blocked — file not in allowlist: {filename}")
            return
        filepath = self._safe_path(filename)
        if filepath is None:
            return
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "a", encoding="utf-8") as f:
            f.write(content)
        logger.debug(f"Appended to: {filename}")

    def read_selective_crm(self, user_message: str) -> str:
        """
        Smart CRM Loading:
        1. Always reads CRM/_INDEX.md.
        2. Scans user_message for client names.
        3. Only loads .md files that match mentioned names.
        """
        crm_dir = self.brain_dir / "CRM"
        if not crm_dir.exists():
            return ""

        index_content = self.read_file("CRM/_INDEX.md")
        crm_parts = [f"### CLIENT DIRECTORY (_INDEX.md)\n{index_content}"]

        msg_lower = user_message.lower()
        found_any = False

        # Cache the glob result to avoid redundant I/O
        crm_files = [f for f in crm_dir.glob("*.md") if f.name != "_INDEX.md"]

        for md_file in crm_files:
            name_key = md_file.stem.split("_")[0].lower()
            if name_key in msg_lower:
                logger.debug(f"🎯 Selective CRM hit: {md_file.name}")
                content = md_file.read_text(encoding="utf-8")
                crm_parts.append(f"### FULL CLIENT FILE: CRM/{md_file.name}\n{content}")
                found_any = True

        if not found_any and ("client" in msg_lower or "crm" in msg_lower or "summary" in msg_lower):
            logger.debug("📂 Loading all CRM files for general query")
            for md_file in crm_files:
                content = md_file.read_text(encoding="utf-8")
                crm_parts.append(f"### FILE: CRM/{md_file.name}\n{content}")

        return "\n\n---\n\n".join(crm_parts)

    async def load_full_context(self, user_message: str = "", calendar_context: str = "") -> str:
        """
        Load an optimized version of the brain — all files read in parallel.
        Optionally includes calendar context if provided.
        """
        loop = asyncio.get_event_loop()

        # Read all files in parallel using thread pool
        user_ctx, tasks, inbox, drafts, crm, memory = await asyncio.gather(
            loop.run_in_executor(None, self.read_file, "USER_CONTEXT.md"),
            loop.run_in_executor(None, self.read_file, "TASKS.md"),
            loop.run_in_executor(None, self.read_file, "INBOX.md"),
            loop.run_in_executor(None, self.read_file, "DRAFTS.md"),
            loop.run_in_executor(None, self.read_selective_crm, user_message),
            loop.run_in_executor(None, self.read_file, "MEMORY.md"),
        )

        # Memory: only load last ~3000 chars
        if len(memory) > 3000:
            memory = "...(older memories archived)...\n" + memory[-3000:]

        sections = [
            f"## USER CONTEXT\n{user_ctx}",
            f"## CURRENT TASKS\n{tasks}",
            f"## INBOX (Brain Dumps)\n{inbox}",
            f"## LINKEDIN DRAFTS\n{drafts}",
            f"## CLIENT CRM\n{crm}",
            f"## RECENT MEMORY\n{memory}",
        ]

        if calendar_context:
            sections.append(calendar_context)

        full_ctx = "\n\n" + "=" * 60 + "\n\n".join(sections)
        logger.info(f"📊 Context Size: {len(full_ctx)} chars")
        return full_ctx

    def log_interaction(self, user_msg: str, bot_reply: str):
        """Append an interaction to MEMORY.md."""
        now = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
        entry = f"\n\n### {now}\n**User:** {user_msg[:200]}\n**Agent:** {bot_reply[:300]}\n"
        self.append_file("MEMORY.md", entry)
