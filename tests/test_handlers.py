"""Tests for core/handlers.py — OwnerFilter and handler factories."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.handlers import OwnerFilter


class TestOwnerFilter:
    def test_allows_owner(self):
        filt = OwnerFilter()
        msg = MagicMock()
        msg.from_user.id = 12345

        with patch("core.handlers.Config") as mock_config:
            mock_config.TELEGRAM_OWNER_ID = 12345
            assert filt.filter(msg) is True

    def test_blocks_non_owner(self):
        filt = OwnerFilter()
        msg = MagicMock()
        msg.from_user.id = 99999

        with patch("core.handlers.Config") as mock_config:
            mock_config.TELEGRAM_OWNER_ID = 12345
            assert filt.filter(msg) is False

    def test_blocks_no_user(self):
        filt = OwnerFilter()
        msg = MagicMock()
        msg.from_user = None

        assert filt.filter(msg) is False
