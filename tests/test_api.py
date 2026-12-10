from __future__ import annotations

from fastapi.testclient import TestClient

from tgbot.app import create_app
from tgbot.config import Settings


def make_client(settings: Settings) -> TestClient:
    app = create_app(settings)
    return TestClient(app)


def test_health_and_auth_flow(settings: Settings):
    with make_client(settings) as client:
        assert client.get("/healthz").json()["ok"] is True
        assert client.get("/api/v1/auth/me").status_code == 401
        config = client.get("/api/v1/auth/config").json()
        assert config["flags"]["password_login"] is True

        bad = client.post("/api/v1/auth/login", json={"password": "wrong"})
        assert bad.status_code == 401

        login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        assert login.status_code == 200
        payload = login.json()
        assert payload["user"]["role"] == "owner"
        csrf = payload["csrf_token"]

        assert client.get("/api/v1/chats").json() == []
        assert client.get("/api/v1/system/health").json()["database"] is True

        forbidden = client.patch("/api/v1/system/settings", json={"global_blacklist": []})
        assert forbidden.status_code == 403

        allowed = client.patch(
            "/api/v1/system/settings",
            json={"global_blacklist": []},
            headers={"X-CSRF-Token": csrf},
        )
        assert allowed.status_code == 200

        logout = client.post("/api/v1/auth/logout")
        assert logout.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401


def test_protected_routes_require_auth(settings: Settings):
    with make_client(settings) as client:
        for path in ("/api/v1/chats", "/api/v1/posts", "/api/v1/system/audit", "/api/v1/userbot/status"):
            assert client.get(path).status_code in {401, 403}


def test_spa_index_served(settings: Settings):
    with make_client(settings) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert '<div id="root">' in response.text


def test_webhook_requires_secret(settings: Settings):
    import hashlib

    with make_client(settings) as client:
        assert client.post("/tg/webhook", json={}).status_code == 403
        secret = hashlib.sha256(settings.app_secret_key.encode()).hexdigest()[:48]
        response = client.post(
            "/tg/webhook",
            json={},
            headers={"X-Telegram-Bot-Api-Secret-Token": secret},
        )
        # No bot token in tests, so the webhook cannot process updates.
        assert response.status_code == 503
