from __future__ import annotations

import hashlib
import hmac
import time

from tgbot.utils.security import (
    decrypt_secret,
    encrypt_secret,
    hash_password,
    hash_token,
    new_token,
    verify_password,
    verify_telegram_login,
)


def test_password_hashing():
    value = hash_password("super-secret")
    assert value != "super-secret"
    assert verify_password("super-secret", value) is True
    assert verify_password("wrong", value) is False
    assert verify_password("super-secret", None) is False


def test_session_tokens_and_encryption():
    token = new_token()
    assert len(token) > 20
    assert hash_token(token) == hashlib.sha256(token.encode()).hexdigest()
    key = hashlib.sha256(b"test-key").digest()
    encrypted = encrypt_secret("session-string", key)
    assert encrypted != "session-string"
    assert decrypt_secret(encrypted, key) == "session-string"


def _telegram_payload(bot_token: str, auth_date: int | None = None) -> dict[str, str]:
    payload = {
        "id": "123456789",
        "first_name": "Test",
        "username": "tester",
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
    }
    check = "\n".join(f"{key}={payload[key]}" for key in sorted(payload))
    secret = hashlib.sha256(bot_token.encode()).digest()
    payload["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return payload


def test_telegram_login_hmac():
    token = "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi"
    payload = _telegram_payload(token)
    assert verify_telegram_login(payload, token) is True
    assert verify_telegram_login(payload, "wrong-token") is False
    payload["first_name"] = "Changed"
    assert verify_telegram_login(payload, token) is False
    expired = _telegram_payload(token, auth_date=int(time.time()) - 3600)
    assert verify_telegram_login(expired, token) is False
