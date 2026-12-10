from datetime import timedelta

import pytest

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatMember, Message, User
from tgbot.services.ai import AIService


@pytest.mark.asyncio
async def test_ai_context_labels_authors_and_roles(session, settings: Settings):
    chat = Chat(tg_id=-100800000040, type="supergroup", title="Context Chat")
    session.add(chat)
    await session.flush()
    owner = User(tg_id=100, first_name="Владелец")
    admin = User(tg_id=101, first_name="Дэн")
    member = User(tg_id=102, first_name="Гость")
    session.add_all([owner, admin, member])
    await session.flush()
    session.add_all(
        [
            ChatMember(chat_id=chat.id, user_id=owner.id, status="creator"),
            ChatMember(chat_id=chat.id, user_id=admin.id, status="administrator"),
            ChatMember(chat_id=chat.id, user_id=member.id, status="member"),
        ]
    )
    base = __import__("datetime").datetime(2026, 12, 10, 10, 0, 0)
    for index, (user, text) in enumerate(
        [
            (owner, "Я владелец"),
            (admin, "Я админ"),
            (member, "Я просто участник"),
        ]
    ):
        session.add(
            Message(
                chat_id=chat.id,
                tg_message_id=index + 1,
                user_id=user.id,
                role="user",
                text=text,
                created_at=base + timedelta(minutes=index),
            )
        )
    await session.flush()
    service = AIService(settings.model_copy(update={"owner_telegram_ids": "100", "rag_enabled": False}))
    context = await service._context(session, chat, 10)
    contents = [item["content"] for item in context]
    assert any("Владелец (владелец): Я владелец" in text for text in contents)
    assert any("Дэн (админ): Я админ" in text for text in contents)
    assert any("Гость (участник): Я просто участник" in text for text in contents)
