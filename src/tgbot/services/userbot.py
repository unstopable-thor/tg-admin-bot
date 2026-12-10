from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.base import utcnow
from tgbot.db.models import Chat, ChatMember, InviteTarget, Job, User, UserbotState
from tgbot.services import common
from tgbot.utils.security import decrypt_secret, encrypt_secret
from tgbot.utils.time import day_bounds_utc, now_utc

if TYPE_CHECKING:
    from tgbot.db.session import Database

try:  # pragma: no cover - optional dependency
    from telethon import TelegramClient, errors, functions
    from telethon.sessions import StringSession

    TELETHON_AVAILABLE = True
except ImportError:  # pragma: no cover
    TelegramClient = None  # type: ignore[assignment]
    errors = None  # type: ignore[assignment]
    functions = None  # type: ignore[assignment]
    StringSession = None  # type: ignore[assignment]
    TELETHON_AVAILABLE = False


class UserbotUnavailable(RuntimeError):
    pass


def _qr_data_url(url: str) -> str:
    import base64
    import io

    import qrcode

    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


class UserbotManager:
    def __init__(self, settings: Settings, db: Database | None = None) -> None:
        self.settings = settings
        self.db = db
        self._client: Any = None
        self._phone: str | None = None
        self._code_hash: str | None = None
        self._status = "disconnected"
        self._last_error: str | None = None
        self._qr: Any = None
        self._qr_url: str | None = None
        self._qr_expires: str | None = None
        self._qr_task: asyncio.Task | None = None

    @property
    def available(self) -> bool:
        return bool(
            TELETHON_AVAILABLE
            and self.settings.userbot_configured
            and self._client is not None
            and self._client.is_connected()
            and self._status == "connected"
        )

    async def _state(self, session: AsyncSession) -> UserbotState:
        state = await session.get(UserbotState, 1)
        if state is None:
            state = UserbotState(id=1, status="disconnected")
            session.add(state)
            await session.flush()
        return state

    async def status(self, session: AsyncSession) -> dict[str, Any]:
        state = await self._state(session)
        configured = self.settings.userbot_configured
        return {
            "available": self.available,
            "configured": configured,
            "telethon_installed": TELETHON_AVAILABLE,
            "status": self._status if self.available else state.status,
            "phone": state.phone,
            "connected_at": state.connected_at.isoformat() if state.connected_at else None,
            "last_error": self._last_error or state.last_error,
            "has_session": bool(state.session_string),
        }

    async def start(self, session: AsyncSession) -> None:
        if not self.settings.userbot_configured or not TELETHON_AVAILABLE:
            self._status = "disabled"
            return
        if self._qr is not None:
            self._status = "qr_pending"
            return
        if self.available:
            self._status = "connected"
            return
        state = await self._state(session)
        if not state.session_string:
            self._status = "disconnected"
            if state.status != "disconnected":
                state.status = "disconnected"
                state.pending_code_hash = None
                await session.flush()
            return
        try:
            session_string = decrypt_secret(state.session_string, self.settings.encryption_key)
            self._client = TelegramClient(
                StringSession(session_string),
                self.settings.telegram_api_id,
                self.settings.telegram_api_hash,
                device_model="TG Admin Bot",
                system_version="1.0",
            )
            await self._client.connect()
            if not await self._client.is_user_authorized():
                self._status = "disconnected"
                return
            me = await self._client.get_me()
            self._status = "connected"
            state.status = "connected"
            state.connected_at = utcnow()
            state.last_error = None
            if me and me.username:
                state.phone = state.phone or self._phone
            await session.flush()
        except Exception as exc:  # noqa: BLE001
            self._status = "error"
            self._last_error = str(exc)
            state.status = "error"
            state.last_error = str(exc)[:1000]

    async def stop(self) -> None:
        if self._qr_task is not None:
            self._qr_task.cancel()
            self._qr_task = None
        self._qr = None
        self._qr_url = None
        self._qr_expires = None
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:
                pass
        self._client = None
        self._status = "disconnected"

    def _new_client(self) -> Any:
        if not TELETHON_AVAILABLE:
            raise UserbotUnavailable("Telethon не установлен")
        if not self.settings.userbot_configured:
            raise UserbotUnavailable("Userbot не настроен: нужны TELEGRAM_API_ID/HASH")
        return TelegramClient(
            StringSession(),
            self.settings.telegram_api_id,
            self.settings.telegram_api_hash,
            device_model="TG Admin Bot",
            system_version="1.0",
        )

    async def login_start(self, session: AsyncSession, phone: str) -> dict[str, Any]:
        if not TELETHON_AVAILABLE:
            raise UserbotUnavailable("Telethon не установлен")
        if not self.settings.userbot_configured:
            raise UserbotUnavailable("Заполните TELEGRAM_API_ID и TELEGRAM_API_HASH")
        if self._client is not None:
            await self.stop()
        self._client = self._new_client()
        await self._client.connect()
        sent = await self._client.send_code_request(phone)
        self._phone = phone
        self._code_hash = sent.phone_code_hash
        state = await self._state(session)
        state.phone = phone
        state.pending_phone = phone
        state.pending_code_hash = sent.phone_code_hash
        state.status = "code_sent"
        await session.flush()
        self._status = "code_sent"
        return {"status": "code_sent", "phone": phone}

    async def login_code(self, session: AsyncSession, code: str) -> dict[str, Any]:
        state = await self._state(session)
        phone = self._phone or state.pending_phone
        code_hash = self._code_hash or state.pending_code_hash
        if not phone or not code_hash:
            raise UserbotUnavailable("Сначала запросите код")
        if self._client is None:
            self._client = self._new_client()
            await self._client.connect()
        try:
            await self._client.sign_in(phone=phone, code=code, phone_code_hash=code_hash)
        except errors.SessionPasswordNeededError:
            self._status = "password_required"
            state.status = "password_required"
            await session.flush()
            return {"status": "password_required"}
        await self._save_session(session)
        return {"status": "connected"}

    async def login_password(self, session: AsyncSession, password: str) -> dict[str, Any]:
        if self._client is None:
            raise UserbotUnavailable("Сначала запросите код")
        await self._client.sign_in(password=password)
        await self._save_session(session)
        return {"status": "connected"}

    async def qr_start(self, session: AsyncSession) -> dict[str, Any]:
        if not TELETHON_AVAILABLE:
            raise UserbotUnavailable("Telethon не установлен")
        if not self.settings.userbot_configured:
            raise UserbotUnavailable("Заполните TELEGRAM_API_ID и TELEGRAM_API_HASH")
        if self.db is None:
            raise UserbotUnavailable("QR-вход недоступен без базы данных")
        await self.stop()
        self._client = self._new_client()
        await self._client.connect()
        qr = await self._client.qr_login()
        self._qr = qr
        self._qr_url = qr.url
        self._qr_expires = qr.expires.isoformat()
        self._status = "qr_pending"
        state = await self._state(session)
        state.status = "qr_pending"
        state.last_error = None
        await session.flush()
        self._qr_task = asyncio.create_task(self._qr_wait_loop())
        return {
            "status": "qr_pending",
            "url": qr.url,
            "qr_png": _qr_data_url(qr.url),
            "expires": self._qr_expires,
        }

    async def qr_status(self, session: AsyncSession) -> dict[str, Any]:
        state = await self._state(session)
        active = self._qr is not None
        return {
            "status": self._status if active else state.status,
            "url": self._qr_url if active else None,
            "qr_png": _qr_data_url(self._qr_url) if active and self._qr_url else None,
            "expires": self._qr_expires if active else None,
            "error": self._last_error or state.last_error,
        }

    async def _qr_wait_loop(self) -> None:
        assert self.db is not None
        while self._qr is not None:
            try:
                await self._qr.wait(timeout=30)
            except TimeoutError:
                try:
                    await self._qr.recreate()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    await self._qr_fail(str(exc))
                    return
                self._qr_url = self._qr.url
                self._qr_expires = self._qr.expires.isoformat()
                continue
            except errors.SessionPasswordNeededError:
                self._status = "password_required"
                async with self.db.session() as session:
                    state = await self._state(session)
                    state.status = "password_required"
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                await self._qr_fail(str(exc))
                return
            try:
                async with self.db.session() as session:
                    await self._save_session(session)
            except Exception as exc:  # noqa: BLE001
                await self._qr_fail(str(exc))
                return
            self._qr = None
            self._qr_url = None
            self._qr_expires = None
            return

    async def _qr_fail(self, message: str) -> None:
        self._status = "error"
        self._last_error = message
        if self.db is None:
            return
        async with self.db.session() as session:
            state = await self._state(session)
            state.status = "error"
            state.last_error = message[:1000]
        self._qr = None
        self._qr_url = None

    async def _save_session(self, session: AsyncSession) -> None:
        if self._client is None:
            raise UserbotUnavailable("Нет клиента")
        value = StringSession.save(self._client.session)
        encrypted = encrypt_secret(value, self.settings.encryption_key)
        state = await self._state(session)
        state.session_string = encrypted
        state.status = "connected"
        state.connected_at = utcnow()
        state.last_error = None
        state.pending_code_hash = None
        await session.flush()
        self._status = "connected"
        self._code_hash = None

    async def logout(self, session: AsyncSession) -> None:
        await self.stop()
        state = await self._state(session)
        state.session_string = None
        state.status = "disconnected"
        state.pending_code_hash = None
        state.pending_phone = None
        await session.flush()

    async def send_dm(self, tg_user_id: int, text: str) -> bool:
        if not self.available:
            return False
        try:
            await self._client.send_message(int(tg_user_id), text)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def sync_participants(self, session: AsyncSession, chat: Chat) -> dict[str, int]:
        if not self.available:
            raise UserbotUnavailable("Userbot не подключён")
        entity = await self._client.get_entity(chat.tg_id)
        participants = await self._client.get_participants(entity, limit=10000)
        added = 0
        updated = 0
        for participant in participants:
            if getattr(participant, "bot", False):
                continue
            user = await common.upsert_user(session, participant)
            member = await common.ensure_member(session, chat, user, status="member")
            if member is not None:
                updated += 1
            else:
                added += 1
        chat.member_count = len(participants)
        chat.last_synced_at = now_utc()
        await session.flush()
        return {"participants": len(participants), "updated": updated, "added": added}

    async def run_invite_job(self, session: AsyncSession, job: Job, event_sink=None) -> None:
        if not self.available:
            raise UserbotUnavailable("Userbot не подключён")
        chat = await session.get(Chat, job.chat_id)
        if chat is None:
            raise RuntimeError("Чат не найден")
        entity = await self._client.get_entity(chat.tg_id)
        targets = (
            await session.execute(
                select(InviteTarget)
                .where(InviteTarget.job_id == job.id, InviteTarget.status.in_(["pending", "retry"]))
                .order_by(InviteTarget.id.asc())
            )
        ).scalars()
        pending = list(targets)
        job.total = len(pending)
        await session.flush()

        day_start, day_end = day_bounds_utc(now_utc().date(), "UTC")
        invited_today = (
            await session.execute(
                select(func.count(InviteTarget.id)).where(
                    InviteTarget.chat_id == chat.id,
                    InviteTarget.status == "invited",
                    InviteTarget.invited_at >= day_start,
                )
            )
        ).scalar_one()
        remaining_quota = max(0, self.settings.invite_daily_limit - int(invited_today or 0))
        processed = 0

        for target in pending:
            if remaining_quota <= 0:
                target.error = "Дневная квота приглашений исчерпана"
                continue
            value = target.username or target.raw_value
            try:
                user = await self._client.get_entity(value.lstrip("@"))
            except errors.UsernameNotOccupiedError:
                target.status = "not_found"
                target.error = "Username не существует"
                continue
            except errors.UsernameInvalidError:
                target.status = "invalid"
                target.error = "Некорректный username"
                continue
            except Exception as exc:  # noqa: BLE001
                target.status = "failed"
                target.error = str(exc)[:500]
                continue
            target.tg_user_id = int(user.id)
            target.username = user.username or target.username

            already = await self._is_participant(entity, user.id)
            if already:
                target.status = "already_member"
                continue
            try:
                await self._client(functions.channels.InviteToChannelRequest(channel=entity, users=[user]))
                target.status = "invited"
                target.invited_at = now_utc()
                remaining_quota -= 1
                processed += 1
            except errors.FloodWaitError as exc:
                target.status = "retry"
                target.error = f"FloodWait {exc.seconds}s"
                job.error = f"FloodWait {exc.seconds}s"
                if event_sink:
                    await event_sink("userbot.flood", {"job_id": job.id, "seconds": exc.seconds})
                break
            except errors.UserPrivacyRestrictedError:
                target.status = "privacy"
                target.error = "Пользователь запретил добавлять себя"
            except errors.UserNotMutualContactError:
                target.status = "privacy"
                target.error = "Нужен общий контакт"
            except errors.UserChannelsTooMuchError:
                target.status = "failed"
                target.error = "Слишком много каналов у пользователя"
            except errors.UserAlreadyParticipantError:
                target.status = "already_member"
            except Exception as exc:  # noqa: BLE001
                target.status = "failed"
                target.error = str(exc)[:500]
            job.progress = processed
            await session.flush()
            if event_sink:
                await event_sink(
                    "job.progress",
                    {"job_id": job.id, "type": job.type, "progress": processed, "total": job.total},
                )
            await asyncio.sleep(max(5, self.settings.invite_delay_seconds))
        job.progress = processed
        await session.flush()
        if job.error and job.error.startswith("FloodWait"):
            raise RuntimeError(job.error)

    async def _is_participant(self, entity: Any, user_id: int) -> bool:
        try:
            await self._client(functions.channels.GetParticipantRequest(channel=entity, participant=user_id))
            return True
        except errors.UserNotParticipantError:
            return False
        except Exception:  # noqa: BLE001
            return False

    async def run_backfill_job(self, session: AsyncSession, job: Job, event_sink=None) -> None:
        if not self.available:
            raise UserbotUnavailable("Userbot не подключён")
        chat = await session.get(Chat, job.chat_id)
        if chat is None:
            raise RuntimeError("Чат не найден")
        await self.sync_participants(session, chat)
        payload = job.payload or {}
        days = int(payload.get("days", 14))
        limit = int(payload.get("messages_limit", 5000))
        entity = await self._client.get_entity(chat.tg_id)
        cutoff = now_utc() - timedelta(days=days)
        from tgbot.db.models import ActivityDaily

        processed = 0
        async for message in self._client.iter_messages(entity, limit=limit):
            if message.date and message.date.replace(tzinfo=None) < cutoff:
                break
            sender_id = getattr(message, "sender_id", None)
            if not sender_id or getattr(message, "action", None):
                continue
            user = (
                await session.execute(select(User).where(User.tg_id == int(sender_id)))
            ).scalar_one_or_none()
            if user is None:
                continue
            member = (
                await session.execute(
                    select(ChatMember).where(ChatMember.chat_id == chat.id, ChatMember.user_id == user.id)
                )
            ).scalar_one_or_none()
            if member is None:
                continue
            created = message.date.replace(tzinfo=None)
            if member.last_activity_at is None or member.last_activity_at < created:
                member.last_activity_at = created
            day = created.date()
            row = await session.get(ActivityDaily, (chat.id, user.id, day))
            if row is None:
                row = ActivityDaily(
                    chat_id=chat.id,
                    user_id=user.id,
                    day=day,
                    messages=0,
                    chars=0,
                    first_at=created,
                    last_at=created,
                )
                session.add(row)
            row.messages += 1
            processed += 1
            if processed % 200 == 0:
                job.progress = processed
                await session.flush()
                if event_sink:
                    await event_sink(
                        "job.progress",
                        {"job_id": job.id, "type": job.type, "progress": processed, "total": limit},
                    )
        job.progress = processed
        job.total = processed
        await session.flush()
