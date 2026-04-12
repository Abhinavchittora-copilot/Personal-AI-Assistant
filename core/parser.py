"""Response parser — Extracts file updates, calendar events/deletes/updates from Gemini output."""

import re

# Pattern for full file updates: <<<FILE_UPDATE: filename>>>content<<<END_UPDATE>>>
FILE_UPDATE_PATTERN = re.compile(
    r"<<<FILE_UPDATE:\s*(.+?)>>>\n(.*?)<<<END_UPDATE>>>",
    re.DOTALL,
)

# Pattern for appends: <<<FILE_APPEND: filename>>>content<<<END_APPEND>>>
FILE_APPEND_PATTERN = re.compile(
    r"<<<FILE_APPEND:\s*(.+?)>>>\n(.*?)<<<END_APPEND>>>",
    re.DOTALL,
)

# Calendar patterns
CALENDAR_EVENT_PATTERN = re.compile(
    r"<<<CALENDAR_EVENT>>>\n(.*?)<<<END_CALENDAR_EVENT>>>",
    re.DOTALL,
)
CALENDAR_DELETE_PATTERN = re.compile(
    r"<<<CALENDAR_DELETE>>>\n(.*?)<<<END_CALENDAR_DELETE>>>",
    re.DOTALL,
)
CALENDAR_UPDATE_PATTERN = re.compile(
    r"<<<CALENDAR_UPDATE>>>\n(.*?)<<<END_CALENDAR_UPDATE>>>",
    re.DOTALL,
)


def parse_response(raw_response: str) -> tuple[str, list[tuple[str, str, str]], list[dict]]:
    """
    Parse Gemini's response into:
    1. The user-facing reply text
    2. A list of (action, filename, content) tuples for file operations
    3. A list of calendar action dicts: {"action": "create"|"delete"|"update", "data": "..."}

    Returns: (reply_text, file_ops, calendar_actions)
    """
    file_ops = []

    for match in FILE_UPDATE_PATTERN.finditer(raw_response):
        filename = match.group(1).strip()
        content = match.group(2).strip()
        file_ops.append(("update", filename, content))

    for match in FILE_APPEND_PATTERN.finditer(raw_response):
        filename = match.group(1).strip()
        content = match.group(2).strip()
        file_ops.append(("append", filename, content))

    calendar_actions = []
    for match in CALENDAR_EVENT_PATTERN.finditer(raw_response):
        calendar_actions.append({"action": "create", "data": match.group(1).strip()})
    for match in CALENDAR_DELETE_PATTERN.finditer(raw_response):
        calendar_actions.append({"action": "delete", "data": match.group(1).strip()})
    for match in CALENDAR_UPDATE_PATTERN.finditer(raw_response):
        calendar_actions.append({"action": "update", "data": match.group(1).strip()})

    reply = FILE_UPDATE_PATTERN.sub("", raw_response)
    reply = FILE_APPEND_PATTERN.sub("", reply)
    reply = CALENDAR_EVENT_PATTERN.sub("", reply)
    reply = CALENDAR_DELETE_PATTERN.sub("", reply)
    reply = CALENDAR_UPDATE_PATTERN.sub("", reply)
    reply = reply.strip()

    return reply, file_ops, calendar_actions
