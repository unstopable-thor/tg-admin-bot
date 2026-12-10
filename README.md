# TG Admin Bot

Современный Telegram-бот администрирования с веб-панелью: модерация, ранги и геймификация, тегалка, аналитика активности, AI-ассистент с памятью и мультимодальностью, автопосты и опциональный userbot.

**Стек:** Python 3.12 · aiogram 3 (Bot API 10.4) · FastAPI · SQLAlchemy 2 · Alembic · React 19 + Vite + Tailwind 4 · DeepSeek (OpenAI-совместимый API) · Telethon · SQLite/PostgreSQL.

## Возможности

- **Приветствие** с переменными, медиа, inline-кнопками и соцсетями; автоудаление; встроенная капча.
- **Очистка служебных сообщений** (вход/выход, название, фото, закрепления, видеочаты, миграция).
- **Модерация:** капча, антифлуд, дубликаты, стоп-слова, фильтр ссылок с allowlist, ограничения новых аккаунтов, глобальный бан-лист, анти-рейд, ручные warn/mute/ban/kick/unban.
- **Ранги и геймификация:** очки за активность, ранги с правами, достижения, серии, сезоны, репутация, магазин наград, лидерборды.
- **Тегалка:** все / активные / неактивные / выбранные, батчи с защитой от флуд-лимитов, прогресс в вебе.
- **Рандомайзер** с историей и исключением админов.
- **Инвайты по @username** через userbot: очередь, дневные квоты, FloodWait, отчёт по каждому нику.
- **Парсинг активности:** сообщения, агрегаты по дням, тепловая карта, топы, молчуны, экспорт CSV/XLSX-совместимый.
- **Автопредупреждение и удаление молчунов** с исключениями и DM через userbot.
- **AI:** диалог в группах и личке с контекстом и персонами, RAG-база знаний, vision (при наличии vision-модели), саммари/дайджесты, AI-модерация, генерация автопостов, бюджеты токенов; отклик по имени «бот» отдельным словом; в контексте каждый автор подписан именем и ролью (владелец/админ/участник).
- **Текстовая модерация:** админы чата и владелец могут писать без слэша: «мут @user 10», «бан @user 60», «кик», «варн», «размут», «разбан», reply + длительность. Временный бан поддерживается.
- **AI-дайджесты:** пять ежедневных автопостов по МСК — погода Москвы и МО (Open-Meteo), пробки (Yandex Traffic API), официальные праздники (Nager.Date), мото- и мировые новости из RSS. Все посты формирует AI, все включаются и настраиваются в веб-панели; по умолчанию выключены.
- **AI-общение:** инициативные сообщения с частотой 1/час, 10/час, 30/час или 1/мин, настройка «наглости» 0–5, ответы на реплаи боту всегда. Инициатива включается только при активности в чате; окно настраивается.
- **Автопосты:** текст/медиа/альбомы/кнопки, once/interval/cron, ежедневно/еженедельно/ежемесячно, несколько выбранных дат с отдельным временем, несколько чатов, превью, тест, ретраи, календарь.
- **Веб-панель:** дашборд, настройки чатов, участники, тегалка, посты, AI, аналитика, геймификация, инвайты, журнал, системные настройки, бэкапы.
- **Многопользовательская веб-панель:** владелец создаёт администраторов и наблюдателей с отдельными логинами/паролями, Telegram-входом и доступом только к выбранным чатам; управление в разделе «Система».
- **RU/EN**, тёмная/светлая тема, адаптив, SSE-обновления, OpenAPI, аудит, CSRF, Argon2id, HttpOnly-сессии.

## Быстрый старт (локально)

Требования: Python 3.12+, Node.js 24+, pnpm 10+.

```bash
cp .env.example .env
# Заполните BOT_TOKEN и OWNER_TELEGRAM_IDS, либо оставьте BOT_TOKEN пустым
# и используйте ADMIN_PASSWORD для входа в веб-панель.

python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # Linux/macOS
pip install -e ".[dev]"
python -m tgbot.tools password    # сгенерировать ADMIN_PASSWORD_HASH (опционально)

cd web
pnpm install
pnpm build
cd ..
python -m tgbot --host 127.0.0.1 --port 8000
```

Откройте http://127.0.0.1:8000. Для разработки фронтенда: `cd web && pnpm dev` (Vite на 5173 проксирует API на 8000).

Для локального просмотра с демо-данными (отдельная БД):

```bash
set DATABASE_URL=sqlite+aiosqlite:///.tmp/demo.db
python -m tgbot.tools demo
python -m tgbot --port 8000
```

## Быстрый старт (Docker / VPS)

1. Скопируйте репозиторий на сервер, создайте `.env` из `.env.example`.
2. Укажите `DOMAIN`, `WEB_PUBLIC_URL=https://<domain>`, `APP_SECRET_KEY`, `BOT_TOKEN`, `OWNER_TELEGRAM_IDS`.
3. Настройте DNS A-запись на IP сервера.
4. Запустите:

```bash
docker compose up -d --build
docker compose logs -f app
```

Caddy автоматически получит HTTPS-сертификат. Приложение применит миграции Alembic и запустится на `https://<domain>`.

## Настройка Telegram

- Создайте бота через [@BotFather](https://t.me/BotFather), получите токен и username.
- Добавьте бота в группу и выдайте права: удаление сообщений, ограничение участников, приглашения, публикация сообщений.
- **Отключите privacy mode**: BotFather → `/setprivacy` → бот → `Disable`. Иначе бот не видит обычные сообщения и не считает активность.
- Для Telegram Login Widget укажите домен: BotFather → `/setdomain` → `<domain>` (нужен HTTPS).
- Для автопостов в канале бот должен быть админом с правом публикации.
- Userbot включается отдельно: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `USERBOT_ENABLED=true`, затем вход в разделе «Система» по QR-коду (рекомендуется) или по телефону/коду.

## Команды бота

| Команда | Назначение |
|---|---|
| `/start`, `/help`, `/id` | Приветствие, помощь, ID |
| `/settings` | Ссылка на настройки чата |
| `/warn`, `/mute [10m]`, `/unmute`, `/ban`, `/unban`, `/kick` | Модерация |
| `/del` | Удалить сообщение (reply) |
| `/tag all\|active\|inactive\|selected [текст]`, `/all`, `/active`, `/inactive`, `/selected` | Тегалка |
| `/select`, `/select_clear`, `/tagstats` | Выбранные участники |
| `/random [N] [audience]`, `/roll` | Рандомайзер |
| `/me`, `/rank`, `/top [day\|week\|month]`, `/stats` | Профиль и статистика |
| `/achievements`, `/streak`, `/season`, `/shop`, `/redeem <id>`, `/rep` | Геймификация |
| `/ai <вопрос>`, `/summary [N]` | AI |
| `/ping` | Проверка |

## Архитектура

```
Telegram ──updates──▶ aiogram (polling/webhook)
                         │ middlewares: DB, settings, activity, antispam
                         ▼
React SPA ──REST/SSE──▶ FastAPI ──▶ services ──▶ SQLAlchemy ──▶ SQLite/PostgreSQL
                         │                              └── Qdrant local + fastembed (RAG)
                         ├── scheduler (posts, captcha, inactivity, seasons)
                         ├── job queue (tag broadcast, invites, backfill, RAG)
                         └── userbot (Telethon, optional)
```

Один asyncio-процесс запускает бота, API, планировщик и очередь. Это упрощает деплой и исключает дубли задач; при росте можно перейти на PostgreSQL и вынести воркеры.

## Конфигурация

Все настройки — через `.env` (см. `.env.example`). Ключевые:

- `BOT_TOKEN`, `BOT_USERNAME`, `OWNER_TELEGRAM_IDS`
- `WEB_PUBLIC_URL`, `APP_SECRET_KEY`, `ADMIN_PASSWORD` / `ADMIN_PASSWORD_HASH`
- `DATABASE_URL` (пусто = SQLite `data/bot.db`)
- `AI_API_KEY`, `AI_MODEL` (`deepseek-flash`), `AI_REASONING_MODEL` (`deepseek-v4-pro`), `AI_VISION_MODEL` (`deepseek-flash`), `AI_DAILY_TOKEN_CAP`
- `RAG_ENABLED`, `EMBEDDING_MODEL` (нужен extras `.[rag]`)
- `YANDEX_TRAFFIC_KEY` (опционально; публичный информер пробок работает без ключа), `TRAFFIC_PROVIDER=yandex`, `DIGEST_CATCH_UP_MINUTES`
- `USERBOT_ENABLED`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`

## Тесты и качество

```bash
pytest
ruff check src tests
ruff format --check src tests
mypy src
cd web && pnpm exec tsc --noEmit && pnpm test && pnpm build
```

CI: `.github/workflows/ci.yml` (backend, frontend, миграции, Docker).

## Ограничения Telegram (важно)

- Bot API не отдаёт точную дату регистрации аккаунта: ограничение «возраст» — эвристика по Telegram ID и первому появлению в чате.
- Бот не видит историю до добавления и не получает полный список участников — для этого нужен userbot.
- Удаление сообщений ограничено ~48 часами; бот не может писать первым пользователю, который не запускал его.
- Лимиты упоминаний и FloodWait обрабатываются батчами и повторами, но массовые действия всегда рискованны.
- Userbot — отдельный аккаунт с риском ограничений; используйте его осознанно и с соблюдением правил Telegram.

## Документация

- [Деплой](docs/deploy.md)
- [Пошаговое развёртывание на VPS](docs/vps-deployment.md)
- [Эксплуатация](docs/operations.md)
- [Приватность и данные](docs/privacy.md)
- [Гайд владельца](docs/user-guide.md)
- [Release checklist](docs/release-checklist.md)

## Лицензия

MIT. Используйте ответственно и соблюдайте [Terms of Service Telegram](https://telegram.org/tos).

