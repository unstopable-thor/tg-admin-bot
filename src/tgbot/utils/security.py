from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from urllib.parse import parse_qsl

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

_hasher = PasswordHasher()


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def constant_compare(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, ValueError):
        return False


def _fernet(key: bytes) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value: str, key: bytes) -> str:
    return _fernet(key).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str, key: bytes) -> str:
    try:
        return _fernet(key).decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Cannot decrypt secret") from exc


def verify_telegram_login(payload: dict[str, str], bot_token: str, max_age_seconds: int = 300) -> bool:
    """Validate Telegram Login Widget payload (HMAC-SHA256 with bot token)."""
    import time

    received_hash = payload.get("hash", "")
    if not received_hash or not bot_token:
        return False
    try:
        auth_date = int(payload.get("auth_date", "0"))
    except ValueError:
        return False
    if auth_date <= 0 or abs(time.time() - auth_date) > max_age_seconds:
        return False

    pairs = sorted((key, value) for key, value in payload.items() if key != "hash")
    check_string = "\n".join(f"{key}={value}" for key, value in pairs)
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    expected = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received_hash)


def parse_telegram_login_payload(raw: str) -> dict[str, str]:
    return dict(parse_qsl(raw, keep_blank_values=True))
