from __future__ import annotations

import base64

from tgbot.config import Settings
from tgbot.services.userbot import UserbotManager, _qr_data_url


class FakeClient:
    def is_connected(self) -> bool:
        return True


def test_qr_png_data_url():
    value = _qr_data_url("tg://login?token=test")
    assert value.startswith("data:image/png;base64,")
    raw = base64.b64decode(value.split(",", 1)[1])
    assert raw.startswith(b"\x89PNG")


def test_userbot_available_requires_connected_status():
    settings = Settings(
        _env_file=None,
        bot_token="",
        run_bot=False,
        userbot_enabled=True,
        telegram_api_id=123456,
        telegram_api_hash="a" * 32,
        rag_enabled=False,
    )
    manager = UserbotManager(settings)
    manager._client = FakeClient()
    manager._status = "qr_pending"
    assert manager.available is False
    manager._status = "connected"
    assert manager.available is True
