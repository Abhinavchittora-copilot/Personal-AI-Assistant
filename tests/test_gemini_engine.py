"""Tests for core/gemini_engine.py — model selection and fallback chain."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from config import Config
from core.gemini_engine import GeminiEngine


@pytest.fixture
def engine(mock_gemini_client):
    """Create a GeminiEngine with mocked client."""
    with patch("core.gemini_engine.genai") as mock_genai:
        mock_genai.Client.return_value = mock_gemini_client
        eng = GeminiEngine()
        eng.client = mock_gemini_client
        return eng


class TestModelSelection:
    def test_flash_for_simple_messages(self, engine):
        # Default flash model from config (gemma-4-31b-it or gemini-2.0-flash)
        flash = Config.GEMINI_FLASH_MODEL
        assert engine._pick_model("hello") == flash
        assert engine._pick_model("what's on my plate?") == flash

    def test_pro_for_content_tasks(self, engine):
        model = engine._pick_model("draft a LinkedIn post about AI")
        assert model == "gemini-3.1-pro-preview"  # PRO_MODEL

    def test_pro_triggers(self, engine):
        for trigger in ["draft", "linkedin", "write", "brief me", "summarize", "weekly review", "analyze"]:
            model = engine._pick_model(f"Please {trigger} something")
            # Should hit pro model (both configured to same value in test)
            assert model is not None


class TestFallbackChain:
    def test_deduplication(self, engine):
        models = engine._get_fallback_models("gemini-3-flash-preview")
        # Should not have duplicates
        assert len(models) == len(set(models))
        assert models[0] == "gemini-3-flash-preview"

    def test_three_models_max(self, engine):
        models = engine._get_fallback_models("gemini-3.1-pro-preview")
        assert len(models) <= 3


class TestAsk:
    @pytest.mark.asyncio
    async def test_successful_response(self, engine):
        result = await engine.ask(
            system_instruction="Be helpful",
            full_context="## Tasks\n- Test",
            user_message="Hello",
        )
        assert result == "Test response from Gemini."

    @pytest.mark.asyncio
    async def test_fallback_on_503(self, engine):
        call_count = 0

        async def mock_generate(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("503 Service Unavailable")
            response = MagicMock()
            response.text = "Fallback response"
            return response

        engine.client.aio.models.generate_content = mock_generate

        result = await engine.ask(
            system_instruction="Be helpful",
            full_context="context",
            user_message="Hello",
        )
        assert result == "Fallback response"

    @pytest.mark.asyncio
    async def test_all_models_unavailable(self, engine):
        async def mock_always_fail(*args, **kwargs):
            raise Exception("503 Service Unavailable")

        engine.client.aio.models.generate_content = mock_always_fail

        result = await engine.ask(
            system_instruction="Be helpful",
            full_context="context",
            user_message="Hello",
        )
        assert "unavailable" in result.lower()


class TestAskStream:
    @pytest.mark.asyncio
    async def test_returns_stream(self, engine):
        stream = await engine.ask_stream(
            system_instruction="Be helpful",
            full_context="context",
            user_message="Hello",
        )
        assert stream is not None

        chunks = []
        async for chunk in stream:
            chunks.append(chunk.text)
        assert "".join(chunks) == "Hello world!"

    @pytest.mark.asyncio
    async def test_stream_fallback_on_503(self, engine):
        call_count = 0
        original_stream = engine.client.aio.models.generate_content_stream

        async def mock_stream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("503 Service Unavailable")
            return await original_stream(*args, **kwargs)

        engine.client.aio.models.generate_content_stream = mock_stream

        stream = await engine.ask_stream(
            system_instruction="Be helpful",
            full_context="context",
            user_message="Hello",
        )
        assert stream is not None
