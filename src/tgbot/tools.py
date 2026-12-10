from __future__ import annotations

import argparse
import asyncio
import getpass
import random
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select

from tgbot.config import get_settings
from tgbot.db.base import utcnow
from tgbot.db.models import ActivityDaily, Chat, ChatMember, ChatSettings, PostTarget, ScheduledPost, User
from tgbot.db.session import Database
from tgbot.services.ranks import seed_ranks
from tgbot.services.seed import seed_all, seed_globals
from tgbot.utils.security import hash_password


async def cmd_password() -> None:
    value = getpass.getpass("Password: ")
    if len(value) < 8:
        raise SystemExit("Password must be at least 8 characters")
    if value != getpass.getpass("Repeat: "):
        raise SystemExit("Passwords do not match")
    print(hash_password(value))


async def cmd_backup(output: str | None) -> None:
    from tgbot.services.backup import create_backup_bytes

    settings = get_settings()
    data = create_backup_bytes(settings)
    path = Path(output or f"backup-{utcnow():%Y%m%d-%H%M%S}.zip")
    path.write_bytes(data)
    print(f"Backup written to {path} ({len(data)} bytes)")


async def cmd_demo() -> None:
    settings = get_settings()
    settings.ensure_dirs()
    db = Database(settings.resolved_database_url)
    await db.create_all()
    demo_tg_id = -100999000111
    async with db.session() as session:
        await seed_globals(session, settings)
        chat = (await session.execute(select(Chat).where(Chat.tg_id == demo_tg_id))).scalar_one_or_none()
        if chat is None:
            chat = Chat(
                tg_id=demo_tg_id,
                type="supergroup",
                title="Demo Community",
                username="demo_community",
                member_count=24,
            )
            session.add(chat)
            await session.flush()
            session.add(ChatSettings(chat_id=chat.id, timezone="Europe/Moscow"))
            await session.flush()
            await seed_ranks(session, chat.id)

        names = [
            "Алексей",
            "Мария",
            "Дмитрий",
            "Ольга",
            "Иван",
            "Анна",
            "Сергей",
            "Екатерина",
            "Михаил",
            "Татьяна",
            "Павел",
            "София",
            "Артём",
            "Ирина",
            "Никита",
            "Юлия",
            "Роман",
            "Наталья",
            "Владимир",
            "Ксения",
            "Егор",
            "Алиса",
            "Максим",
            "Вера",
        ]
        for index, name in enumerate(names, start=1):
            user = (
                await session.execute(select(User).where(User.tg_id == 700000000 + index))
            ).scalar_one_or_none()
            if user is None:
                user = User(tg_id=700000000 + index, first_name=name, username=f"demo_{index}")
                session.add(user)
                await session.flush()
            member = (
                await session.execute(
                    select(ChatMember).where(ChatMember.chat_id == chat.id, ChatMember.user_id == user.id)
                )
            ).scalar_one_or_none()
            if member is None:
                member = ChatMember(
                    chat_id=chat.id,
                    user_id=user.id,
                    points=random.choice([0, 30, 80, 220, 1100]),
                    reputation=random.randint(0, 20),
                    messages_count=random.randint(0, 800),
                    last_activity_at=utcnow() - timedelta(days=random.randint(0, 45)),
                    joined_at=utcnow() - timedelta(days=random.randint(60, 500)),
                )
                session.add(member)
                for offset in range(0, 20):
                    day = date.today() - timedelta(days=offset)
                    if random.random() < 0.5:
                        session.add(
                            ActivityDaily(
                                chat_id=chat.id,
                                user_id=user.id,
                                day=day,
                                messages=random.randint(1, 40),
                                chars=random.randint(10, 900),
                                first_at=utcnow(),
                                last_at=utcnow(),
                            )
                        )
        await seed_all(session, settings)
        exists = (
            await session.execute(select(ScheduledPost).where(ScheduledPost.title == "Demo: weekly digest"))
        ).scalar_one_or_none()
        if exists is None:
            post = ScheduledPost(
                title="Demo: weekly digest",
                content_html="<b>Добро пожаловать в Demo Community!</b>\n\nЗдесь будет еженедельный дайджест.",
                schedule_kind="cron",
                cron_expr="0 10 * * 1",
                timezone="Europe/Moscow",
                next_run_at=utcnow() + timedelta(days=1),
                status="scheduled",
            )
            session.add(post)
            await session.flush()
            session.add(PostTarget(post_id=post.id, chat_id=chat.id))
    await db.dispose()
    print(f"Demo chat created: {chat.title} (tg_id={demo_tg_id}, local id={chat.id})")


async def cmd_check() -> None:
    settings = get_settings()
    print("database:", settings.resolved_database_url)
    print("bot token:", "set" if settings.bot_token else "missing")
    print("owners:", settings.owners)
    print("web:", settings.web_public_url)
    print("ai:", "set" if settings.ai_available else "missing")
    print("userbot:", "configured" if settings.userbot_configured else "disabled")
    print("rag:", "enabled" if settings.rag_enabled else "disabled")


def main() -> None:
    parser = argparse.ArgumentParser(description="TG Admin Bot utilities")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("password", help="Generate Argon2 password hash")
    backup = sub.add_parser("backup", help="Create a backup archive")
    backup.add_argument("--output", "-o", default=None)
    sub.add_parser("demo", help="Seed a demo chat")
    sub.add_parser("check", help="Print effective configuration")
    args = parser.parse_args()
    if args.command == "password":
        asyncio.run(cmd_password())
    elif args.command == "backup":
        asyncio.run(cmd_backup(args.output))
    elif args.command == "demo":
        asyncio.run(cmd_demo())
    elif args.command == "check":
        asyncio.run(cmd_check())


if __name__ == "__main__":
    main()
