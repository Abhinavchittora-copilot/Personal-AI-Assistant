"""Shared test fixtures."""

import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def brain_dir(tmp_path):
    """Create a temporary brain directory with sample files."""
    # Create brain files
    (tmp_path / "SOUL.md").write_text("You are a test agent.", encoding="utf-8")
    (tmp_path / "TASKS.md").write_text("## Tasks\n- [ ] Test task P1", encoding="utf-8")
    (tmp_path / "INBOX.md").write_text("## Inbox\n### Idea 1\nSome idea", encoding="utf-8")
    (tmp_path / "DRAFTS.md").write_text("## Drafts\nNo drafts.", encoding="utf-8")
    (tmp_path / "MEMORY.md").write_text("## Memory\n### 2026-04-10\nTest memory", encoding="utf-8")
    (tmp_path / "USER_CONTEXT.md").write_text("Name: Test User", encoding="utf-8")
    (tmp_path / "WEEKLY_REVIEW.md").write_text("", encoding="utf-8")

    # Create CRM directory with sample files
    crm_dir = tmp_path / "CRM"
    crm_dir.mkdir()
    (crm_dir / "_INDEX.md").write_text("## Clients\n- Rahul: Design", encoding="utf-8")
    (crm_dir / "Rahul_DesignCo.md").write_text(
        "# Rahul — DesignCo\n## Status: Active\nLast call: 2026-04-08",
        encoding="utf-8",
    )

    return tmp_path


@pytest.fixture
def mock_gemini_client():
    """Create a mock Gemini client."""
    client = MagicMock()
    response = MagicMock()
    response.text = "Test response from Gemini."

    # Mock async generate_content
    client.aio.models.generate_content = AsyncMock(return_value=response)

    # Mock async streaming
    async def mock_stream(*args, **kwargs):
        class MockChunk:
            def __init__(self, text):
                self.text = text

        class MockStream:
            def __init__(self):
                self.chunks = [MockChunk("Hello "), MockChunk("world!")]
                self.index = 0

            def __aiter__(self):
                return self

            async def __anext__(self):
                if self.index >= len(self.chunks):
                    raise StopAsyncIteration
                chunk = self.chunks[self.index]
                self.index += 1
                return chunk

        return MockStream()

    client.aio.models.generate_content_stream = mock_stream
    return client
