"""Tests for core/parser.py — parse_response and file operation extraction."""

from core.parser import parse_response


class TestParseResponse:
    def test_plain_text_no_file_ops(self):
        raw = "Hello! How are you today?"
        reply, file_ops, calendar_events = parse_response(raw)
        assert reply == "Hello! How are you today?"
        assert file_ops == []

    def test_file_update_extraction(self):
        raw = (
            "I've updated your tasks.\n\n"
            "<<<FILE_UPDATE: TASKS.md>>>\n"
            "## Tasks\n- [ ] New task\n"
            "<<<END_UPDATE>>>"
        )
        reply, file_ops, calendar_events = parse_response(raw)
        assert reply == "I've updated your tasks."
        assert len(file_ops) == 1
        assert file_ops[0] == ("update", "TASKS.md", "## Tasks\n- [ ] New task")

    def test_file_append_extraction(self):
        raw = (
            "Noted.\n\n"
            "<<<FILE_APPEND: MEMORY.md>>>\n"
            "### 2026-04-11\nSome memory entry\n"
            "<<<END_APPEND>>>"
        )
        reply, file_ops, calendar_events = parse_response(raw)
        assert reply == "Noted."
        assert len(file_ops) == 1
        assert file_ops[0] == ("append", "MEMORY.md", "### 2026-04-11\nSome memory entry")

    def test_multiple_file_ops(self):
        raw = (
            "Done!\n\n"
            "<<<FILE_UPDATE: TASKS.md>>>\n"
            "Updated tasks\n"
            "<<<END_UPDATE>>>\n\n"
            "<<<FILE_APPEND: MEMORY.md>>>\n"
            "Memory entry\n"
            "<<<END_APPEND>>>\n\n"
            "<<<FILE_UPDATE: CRM/Rahul_DesignCo.md>>>\n"
            "Updated CRM\n"
            "<<<END_UPDATE>>>"
        )
        reply, file_ops, calendar_events = parse_response(raw)
        assert reply == "Done!"
        assert len(file_ops) == 3
        # FILE_UPDATEs are extracted first, then FILE_APPENDs
        assert file_ops[0] == ("update", "TASKS.md", "Updated tasks")
        assert file_ops[1] == ("update", "CRM/Rahul_DesignCo.md", "Updated CRM")
        assert file_ops[2] == ("append", "MEMORY.md", "Memory entry")

    def test_empty_response(self):
        reply, file_ops, calendar_events = parse_response("")
        assert reply == ""
        assert file_ops == []

    def test_only_file_ops_no_text(self):
        raw = (
            "<<<FILE_UPDATE: TASKS.md>>>\n"
            "New content\n"
            "<<<END_UPDATE>>>"
        )
        reply, file_ops, calendar_events = parse_response(raw)
        assert reply == ""
        assert len(file_ops) == 1

    def test_malformed_blocks_ignored(self):
        raw = "Some text <<<FILE_UPDATE: missing closing"
        reply, file_ops, calendar_events = parse_response(raw)
        assert "Some text" in reply
        assert file_ops == []

    def test_whitespace_in_filename(self):
        raw = (
            "OK\n\n"
            "<<<FILE_UPDATE:  TASKS.md >>>\n"
            "content\n"
            "<<<END_UPDATE>>>"
        )
        reply, file_ops, calendar_events = parse_response(raw)
        assert file_ops[0][1] == "TASKS.md"

    def test_multiline_content_preserved(self):
        content = "# Title\n\n## Section 1\n- Item 1\n- Item 2\n\n## Section 2\nParagraph text."
        raw = f"Reply\n\n<<<FILE_UPDATE: TASKS.md>>>\n{content}\n<<<END_UPDATE>>>"
        reply, file_ops, calendar_events = parse_response(raw)
        assert file_ops[0][2] == content

    def test_calendar_event_extraction(self):
        raw = (
            "Meeting scheduled!\n\n"
            '<<<CALENDAR_EVENT>>>\n'
            '{"title": "Meeting with Rahul", "start": "2026-04-15T10:00:00+05:30", "end": "2026-04-15T11:00:00+05:30"}\n'
            '<<<END_CALENDAR_EVENT>>>'
        )
        reply, file_ops, calendar_actions = parse_response(raw)
        assert reply == "Meeting scheduled!"
        assert len(calendar_actions) == 1
        assert calendar_actions[0]["action"] == "create"
        assert "Rahul" in calendar_actions[0]["data"]

    def test_calendar_delete_extraction(self):
        raw = (
            "Deleted!\n\n"
            "<<<CALENDAR_DELETE>>>\nabc123eventid\n<<<END_CALENDAR_DELETE>>>"
        )
        reply, file_ops, calendar_actions = parse_response(raw)
        assert reply == "Deleted!"
        assert len(calendar_actions) == 1
        assert calendar_actions[0]["action"] == "delete"
        assert calendar_actions[0]["data"] == "abc123eventid"

    def test_calendar_update_extraction(self):
        raw = (
            "Rescheduled!\n\n"
            '<<<CALENDAR_UPDATE>>>\n'
            '{"event_id": "abc123", "title": "New Title"}\n'
            '<<<END_CALENDAR_UPDATE>>>'
        )
        reply, file_ops, calendar_actions = parse_response(raw)
        assert reply == "Rescheduled!"
        assert len(calendar_actions) == 1
        assert calendar_actions[0]["action"] == "update"

    def test_mixed_file_ops_and_calendar(self):
        raw = (
            "Done!\n\n"
            "<<<FILE_UPDATE: TASKS.md>>>\nUpdated\n<<<END_UPDATE>>>\n\n"
            '<<<CALENDAR_EVENT>>>\n{"title": "Test", "start": "2026-04-15"}\n<<<END_CALENDAR_EVENT>>>'
        )
        reply, file_ops, calendar_actions = parse_response(raw)
        assert reply == "Done!"
        assert len(file_ops) == 1
        assert len(calendar_actions) == 1

    def test_no_calendar_events(self):
        raw = "Just a message"
        reply, file_ops, calendar_actions = parse_response(raw)
        assert calendar_actions == []
