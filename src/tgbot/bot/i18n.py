from __future__ import annotations

TRANSLATIONS: dict[str, dict[str, str]] = {
    "ru": {
        "start": "Привет, {name}! 👋\n\nЯ — админ-бот для Telegram-чатов: модерирую, тегаю, считаю активность, провожу розыгрыши, публикую посты и общаюсь с помощью AI.",
        "start_admin": "Привет, {name}! 👋\n\nПанель управления: {url}\n\nДобавьте меня в чат и назначьте администратором, чтобы включить модерацию.",
        "open_panel": "Открыть панель",
        "help": "Команды:\n/start — приветствие\n/help — помощь\n/id — показать ID\n/rank — мой ранг\n/top — топ участников\n/me — карточка профиля\n/tag — тегнуть участников\n/random — розыгрыш\n/ai — спросить AI\n/summary — выжимка чата\n\nМодерация: /warn /mute /unmute /ban /unban /kick",
        "no_access": "Недостаточно прав.",
        "only_group": "Команда доступна только в группе.",
        "target_missing": "Ответьте на сообщение или укажите @username / ID.",
        "protected": "Этот участник защищён от действий.",
        "settings": "Настройки чата",
        "done": "Готово.",
        "error": "Не удалось выполнить действие.",
    },
    "en": {
        "start": "Hi, {name}! 👋\n\nI'm an admin bot for Telegram chats: moderation, tagging, activity stats, giveaways, scheduled posts and AI chat.",
        "start_admin": "Hi, {name}! 👋\n\nControl panel: {url}\n\nAdd me to a chat and grant admin rights to enable moderation.",
        "open_panel": "Open panel",
        "help": "Commands:\n/start — welcome\n/help — help\n/id — show IDs\n/rank — my rank\n/top — leaderboard\n/me — profile card\n/tag — tag members\n/random — giveaway\n/ai — ask AI\n/summary — chat digest\n\nModeration: /warn /mute /unmute /ban /unban /kick",
        "no_access": "Not enough permissions.",
        "only_group": "This command works in groups only.",
        "target_missing": "Reply to a message or specify @username / ID.",
        "protected": "This member is protected.",
        "settings": "Chat settings",
        "done": "Done.",
        "error": "Action failed.",
    },
}


def normalize_locale(value: str | None) -> str:
    return "en" if (value or "").lower().startswith("en") else "ru"


def t(key: str, locale: str = "ru", **kwargs) -> str:
    catalog = TRANSLATIONS.get(normalize_locale(locale), TRANSLATIONS["ru"])
    template = catalog.get(key) or TRANSLATIONS["ru"].get(key, key)
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        return template
