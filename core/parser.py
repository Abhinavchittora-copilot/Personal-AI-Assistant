"""Response parser — Extracts file updates from Gemini output."""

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


def parse_response(raw_response: str) -> tuple[str, list[tuple[str, str, str]]]:
    """
    Parse Gemini's response into:
    1. The user-facing reply text
    2. A list of (action, filename, content) tuples for file operations

    Returns: (reply_text, [(action, filename, content), ...])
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

    reply = FILE_UPDATE_PATTERN.sub("", raw_response)
    reply = FILE_APPEND_PATTERN.sub("", reply)
    reply = reply.strip()

    return reply, file_ops
