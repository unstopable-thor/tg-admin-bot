from __future__ import annotations

import asyncio
import shutil
import uuid
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tgbot.app import create_app
from tgbot.config import Settings
from tgbot.db.models import ActivityDaily, Chat, ChatMember, ChatSettings, User
from tgbot.db.session import Database
from tgbot.services.ranks import seed_ranks
from tgbot.services.seed import seed_globals
from tgbot.utils.time import now_utc


@pytest.fixture
def seeded_settings() -> Settings:
    base = Path(".tmp") / f"api-{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        data_dir=base,
        admin_password="test-password",
        app_secret_key="test-secret",
        bot_token="",
        run_bot=False,
        run_scheduler=False,
        rag_enabled=False,
        database_url=f"sqlite+aiosqlite:///{(base / 'test.db').as_posix()}",
    )

    async def seed() -> None:
        db = Database(settings.resolved_database_url)
        await db.create_all()
        async with db.session_factory() as session:
            await seed_globals(session, settings)
            chat = Chat(tg_id=-100777000111, type="supergroup", title="API Chat")
            session.add(chat)
            await session.flush()
            session.add(ChatSettings(chat_id=chat.id, timezone="Europe/Moscow"))
            await session.flush()
            await seed_ranks(session, chat.id)
            user = User(tg_id=777000111, first_name="Alice", username="alice")
            session.add(user)
            await session.flush()
            session.add(
                ChatMember(
                    chat_id=chat.id,
                    user_id=user.id,
                    points=150,
                    messages_count=10,
                    last_activity_at=now_utc(),
                )
            )
            session.add(
                ActivityDaily(
                    chat_id=chat.id,
                    user_id=user.id,
                    day=date.today(),
                    messages=10,
                    chars=100,
                    first_at=now_utc(),
                    last_at=now_utc(),
                )
            )
            await session.commit()
        await db.dispose()

    asyncio.run(seed())
    try:
        yield settings
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_chat_dashboard_and_settings_flow(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}

        chats = client.get("/api/v1/chats").json()
        assert len(chats) == 1
        chat_id = chats[0]["id"]
        assert chats[0]["title"] == "API Chat"
        assert chats[0]["counts"]["members"] == 1

        detail = client.get(f"/api/v1/chats/{chat_id}")
        assert detail.status_code == 200
        assert detail.json()["settings"]["timezone"] == "Europe/Moscow"

        updated = client.patch(
            f"/api/v1/chats/{chat_id}/settings",
            json={"welcome_enabled": True, "welcome_text": "Hi {name}", "stopwords": ["spam"]},
            headers=headers,
        )
        assert updated.status_code == 200
        assert updated.json()["welcome_text"] == "Hi {name}"
        assert updated.json()["stopwords"] == ["spam"]

        members = client.get(f"/api/v1/chats/{chat_id}/members").json()
        assert members["total"] == 1
        assert members["items"][0]["display_name"] == "Alice"

        assert client.get(f"/api/v1/chats/{chat_id}/inactive").status_code == 200
        assert client.get(f"/api/v1/chats/{chat_id}/analytics?days=7").status_code == 200
        assert client.get(f"/api/v1/chats/{chat_id}/gamification").status_code == 200
        assert client.get(f"/api/v1/chats/{chat_id}/ai").status_code == 200
        assert client.post(f"/api/v1/chats/{chat_id}/refresh", headers=headers).status_code == 503
        assert client.post(f"/api/v1/chats/{chat_id}/sync", headers=headers).status_code == 503


def test_posts_and_tagging_flow(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        login = client.post("/api/v1/auth/login", json={"password": "test-password"}).json()
        headers = {"X-CSRF-Token": login["csrf_token"]}
        chat_id = client.get("/api/v1/chats").json()[0]["id"]

        audience = client.get(f"/api/v1/chats/{chat_id}/audience-count?audience=active")
        assert audience.json()["count"] == 1

        created = client.post(
            "/api/v1/posts",
            headers=headers,
            json={
                "title": "Hello",
                "content_html": "<b>Hello</b>",
                "schedule_kind": "once",
                "run_at": "2030-01-01T10:00",
                "timezone": "Europe/Moscow",
                "target_chat_ids": [chat_id],
            },
        )
        assert created.status_code == 200
        post_id = created.json()["id"]
        assert created.json()["status"] == "scheduled"
        assert len(client.get("/api/v1/posts").json()) == 1
        assert client.post(f"/api/v1/posts/{post_id}/pause", headers=headers).status_code == 200
        assert client.post(f"/api/v1/posts/{post_id}/resume", headers=headers).status_code == 200

        tag_run = client.post(
            f"/api/v1/chats/{chat_id}/tag-runs",
            headers=headers,
            json={"audience": "active", "text": "ping"},
        )
        assert tag_run.status_code == 200
        assert tag_run.json()["recipients"] == 1

        draw = client.post(
            f"/api/v1/chats/{chat_id}/randomize",
            headers=headers,
            json={"audience": "active", "count": 1},
        )
        assert draw.status_code == 200
        assert len(draw.json()["winners"]) == 1

        assert client.delete(f"/api/v1/posts/{post_id}", headers=headers).status_code == 200


def test_digest_settings_api_flow(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        assert login.status_code == 200
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        chat_id = client.get("/api/v1/chats").json()[0]["id"]

        response = client.get(f"/api/v1/chats/{chat_id}/digests")
        assert response.status_code == 200
        items = response.json()["items"]
        assert len(items) == 5
        assert {item["kind"] for item in items} == {
            "weather",
            "traffic",
            "holidays",
            "moto_news",
            "world_news",
        }
        assert all(item["enabled"] is False for item in items)

        weather = next(item for item in items if item["kind"] == "weather")
        assert weather["time_local"] == "07:00"
        assert weather["settings"]["cities"][0] == "Москва"

        patched = client.patch(
            f"/api/v1/chats/{chat_id}/digests/weather",
            headers=headers,
            json={
                "enabled": True,
                "time_local": "06:30",
                "settings": {**weather["settings"], "cities": ["Москва"]},
            },
        )
        assert patched.status_code == 200
        assert patched.json()["enabled"] is True
        assert patched.json()["time_local"] == "06:30"
        assert patched.json()["next_run_at"]

        invalid = client.patch(
            f"/api/v1/chats/{chat_id}/digests/weather",
            headers=headers,
            json={"time_local": "25:00"},
        )
        assert invalid.status_code == 422

        preview = client.post(
            f"/api/v1/chats/{chat_id}/digests/weather/test",
            headers=headers,
            json={"dry_run": True},
        )
        assert preview.status_code == 200
        assert preview.json()["ok"] is False


def test_digest_patch_requires_csrf(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        client.post("/api/v1/auth/login", json={"password": "test-password"})
        chat_id = client.get("/api/v1/chats").json()[0]["id"]
        response = client.patch(f"/api/v1/chats/{chat_id}/digests/weather", json={"enabled": True})
        assert response.status_code == 403


def test_ai_proactive_config_api(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        chat_id = client.get("/api/v1/chats").json()[0]["id"]

        response = client.patch(
            f"/api/v1/chats/{chat_id}/ai",
            headers=headers,
            json={
                "enabled": True,
                "proactive_enabled": True,
                "proactive_frequency": "10h",
                "proactive_active_window_minutes": 45,
                "rudeness": 4,
            },
        )
        assert response.status_code == 200
        assert response.json()["proactive_frequency"] == "10h"
        assert response.json()["rudeness"] == 4
        detail = client.get(f"/api/v1/chats/{chat_id}/ai").json()
        assert detail["config"]["proactive_enabled"] is True
        assert detail["proactive"]["next_at"]

        invalid = client.patch(
            f"/api/v1/chats/{chat_id}/ai",
            headers=headers,
            json={"proactive_frequency": "every-minute"},
        )
        assert invalid.status_code == 422


def test_owner_creates_admin_and_admin_logs_in(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        owner_login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        owner_headers = {"X-CSRF-Token": owner_login.json()["csrf_token"]}
        chat_id = client.get("/api/v1/chats").json()[0]["id"]

        created = client.post(
            "/api/v1/system/web-users",
            headers=owner_headers,
            json={
                "login": "ivan",
                "password": "strong-pass-123",
                "display_name": "Иван",
                "role": "admin",
                "chat_ids": [chat_id],
            },
        )
        assert created.status_code == 200
        admin_id = created.json()["id"]
        assert created.json()["login"] == "ivan"
        assert created.json()["chat_ids"] == [chat_id]
        assert created.json()["has_password"] is True

        users = client.get("/api/v1/system/web-users").json()
        assert any(item["id"] == admin_id and item["login"] == "ivan" for item in users)

        client.post("/api/v1/auth/logout")
        admin_login = client.post("/api/v1/auth/login", json={"login": "ivan", "password": "strong-pass-123"})
        assert admin_login.status_code == 200
        assert admin_login.json()["user"]["role"] == "admin"
        assert client.get("/api/v1/chats").json()[0]["id"] == chat_id
        assert client.get("/api/v1/system/web-users").status_code == 403

        # Owner can disable the admin; active sessions are revoked.
        client.post("/api/v1/auth/logout")
        owner_login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        owner_headers = {"X-CSRF-Token": owner_login.json()["csrf_token"]}
        assert (
            client.patch(
                f"/api/v1/system/web-users/{admin_id}",
                headers=owner_headers,
                json={"is_active": False},
            ).status_code
            == 200
        )
        client.post("/api/v1/auth/logout")
        assert (
            client.post(
                "/api/v1/auth/login", json={"login": "ivan", "password": "strong-pass-123"}
            ).status_code
            == 401
        )


def test_owner_user_creation_validation(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        base = {"login": "new-admin", "password": "strong-pass-123", "display_name": "New", "role": "admin"}

        assert (
            client.post(
                "/api/v1/system/web-users", headers=headers, json={**base, "role": "owner"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/system/web-users", headers=headers, json={**base, "password": "short"}
            ).status_code
            == 422
        )
        assert client.post("/api/v1/system/web-users", headers=headers, json=base).status_code == 200
        assert (
            client.post(
                "/api/v1/system/web-users", headers=headers, json={**base, "login": "NEW-ADMIN"}
            ).status_code
            == 409
        )


def test_create_post_with_selected_dates(seeded_settings: Settings):
    with TestClient(create_app(seeded_settings)) as client:
        login = client.post("/api/v1/auth/login", json={"password": "test-password"})
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        chat_id = client.get("/api/v1/chats").json()[0]["id"]
        created = client.post(
            "/api/v1/posts",
            headers=headers,
            json={
                "title": "Multi dates",
                "content_html": "<b>Dates</b>",
                "schedule_kind": "dates",
                "run_dates": ["2030-01-01T10:00", "2030-01-05T18:30"],
                "timezone": "Europe/Moscow",
                "target_chat_ids": [chat_id],
            },
        )
        assert created.status_code == 200
        data = created.json()
        assert data["schedule_kind"] == "dates"
        assert len(data["run_dates"]) == 2
        assert data["next_run_at"]
        assert client.delete(f"/api/v1/posts/{data['id']}", headers=headers).status_code == 200
