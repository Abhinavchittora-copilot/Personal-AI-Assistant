"""Tests for core/brain.py — Brain file I/O, security, and context loading."""

import asyncio
from pathlib import Path

import pytest

from core.brain import Brain, _is_allowed_file


class TestAllowedFiles:
    def test_standard_files_allowed(self):
        assert _is_allowed_file("TASKS.md")
        assert _is_allowed_file("INBOX.md")
        assert _is_allowed_file("MEMORY.md")
        assert _is_allowed_file("DRAFTS.md")
        assert _is_allowed_file("WEEKLY_REVIEW.md")
        assert _is_allowed_file("SOUL.md")
        assert _is_allowed_file("USER_CONTEXT.md")

    def test_crm_files_allowed(self):
        assert _is_allowed_file("CRM/Rahul_DesignCo.md")
        assert _is_allowed_file("CRM/Priya.md")
        assert _is_allowed_file("CRM/John-Doe.md")

    def test_arbitrary_files_blocked(self):
        assert not _is_allowed_file("../../etc/passwd")
        assert not _is_allowed_file("config.py")
        assert not _is_allowed_file("agent.py")
        assert not _is_allowed_file("../secret.md")
        assert not _is_allowed_file("CRM/../../../etc/passwd")
        assert not _is_allowed_file("random.txt")
        assert not _is_allowed_file("CRM/sub/deep.md")

    def test_crm_index_allowed(self):
        # _INDEX.md matches CRM pattern and is writable
        assert _is_allowed_file("CRM/_INDEX.md")


class TestBrainReadWrite:
    def test_read_existing_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        content = brain.read_file("TASKS.md")
        assert "Test task" in content

    def test_read_missing_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        content = brain.read_file("NONEXISTENT.md")
        assert content == ""

    def test_write_allowed_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.write_file("TASKS.md", "## Updated Tasks\n- [ ] New task")
        content = brain.read_file("TASKS.md")
        assert "New task" in content
        assert "Test task" not in content

    def test_write_blocked_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.write_file("../../etc/passwd", "malicious content")
        # File should NOT be created
        assert not (brain_dir / "../../etc/passwd").exists()

    def test_write_blocked_arbitrary_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.write_file("config.py", "import os; os.system('rm -rf /')")
        assert not (brain_dir / "config.py").exists()

    def test_append_allowed_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        original = brain.read_file("MEMORY.md")
        brain.append_file("MEMORY.md", "\n### New Entry\nAppended content")
        updated = brain.read_file("MEMORY.md")
        assert "Appended content" in updated
        assert original in updated

    def test_append_blocked_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.append_file("agent.py", "malicious code")
        assert not (brain_dir / "agent.py").exists()

    def test_write_crm_file(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.write_file("CRM/NewClient.md", "# New Client\nDetails here")
        content = brain.read_file("CRM/NewClient.md")
        assert "New Client" in content

    def test_path_traversal_via_crm(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.write_file("CRM/../../etc/passwd", "malicious")
        # The path validation in _is_allowed_file should block this
        # because it doesn't match CRM/[\w\-]+\.md pattern


class TestSelectiveCRM:
    def test_loads_index_always(self, brain_dir):
        brain = Brain(str(brain_dir))
        crm = brain.read_selective_crm("hello")
        assert "CLIENT DIRECTORY" in crm

    def test_loads_matching_client(self, brain_dir):
        brain = Brain(str(brain_dir))
        crm = brain.read_selective_crm("What about Rahul?")
        assert "Rahul" in crm
        assert "DesignCo" in crm

    def test_no_match_no_full_load(self, brain_dir):
        brain = Brain(str(brain_dir))
        crm = brain.read_selective_crm("random unrelated message")
        assert "FULL CLIENT FILE" not in crm

    def test_generic_query_loads_all(self, brain_dir):
        brain = Brain(str(brain_dir))
        crm = brain.read_selective_crm("show me all clients")
        assert "Rahul" in crm


class TestLoadFullContext:
    @pytest.mark.asyncio
    async def test_loads_all_sections(self, brain_dir):
        brain = Brain(str(brain_dir))
        ctx = await brain.load_full_context(user_message="test")
        assert "USER CONTEXT" in ctx
        assert "CURRENT TASKS" in ctx
        assert "INBOX" in ctx
        assert "LINKEDIN DRAFTS" in ctx
        assert "CLIENT CRM" in ctx
        assert "RECENT MEMORY" in ctx

    @pytest.mark.asyncio
    async def test_memory_cap(self, brain_dir):
        brain = Brain(str(brain_dir))
        # Write a large memory file
        brain.write_file("MEMORY.md", "x" * 5000)
        ctx = await brain.load_full_context()
        # Memory should be capped
        assert "older memories archived" in ctx

    @pytest.mark.asyncio
    async def test_context_not_empty(self, brain_dir):
        brain = Brain(str(brain_dir))
        ctx = await brain.load_full_context()
        assert len(ctx) > 100  # Should have substantial content


class TestLogInteraction:
    def test_logs_to_memory(self, brain_dir):
        brain = Brain(str(brain_dir))
        brain.log_interaction("Hello bot", "Hi there!")
        memory = brain.read_file("MEMORY.md")
        assert "Hello bot" in memory
        assert "Hi there!" in memory
