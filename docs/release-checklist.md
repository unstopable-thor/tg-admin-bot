# Release checklist v1.0

## Автоматические проверки

- [x] `pytest` — 79 backend tests
- [x] `pnpm test` — 7 frontend tests
- [x] `ruff check src tests`
- [x] `ruff format --check src tests`
- [x] `mypy src`
- [x] `tsc --noEmit`
- [x] `vite build`
- [x] `alembic upgrade head` на чистой БД
- [x] `alembic check`
- [x] `hatchling build` (wheel)
- [x] `pnpm install --frozen-lockfile`
- [x] RAG end-to-end (fastembed + локальный Qdrant)
- [x] UI smoke (Chrome headless): login, dashboard, chats, members, tagging, posts, AI, AI-дайджесты, gamification, analytics, invites, logs, system

## Ручная проверка на реальном Telegram

- [x] Токен бота проверен (`getMe`), polling supervisor работает
- [x] Webhook endpoint с секретом принимает обновления; `/start` и `/help` обработаны через authenticated webhook
- [x] `/start` в реальном Telegram: owner-пользователь и username обновлены через webhook
- [x] Бот добавлен в тестовую группу «TEST», права администратора выданы (delete/restrict/invite/pin/post)
- [x] Privacy mode отключён (`can_read_all_group_messages=true`), бот видит обычные сообщения
- [x] Владелец задан (`OWNER_TELEGRAM_IDS=<owner_id>`), owner-запись в веб-панели обновлена
- [x] Тестовое сообщение владельцу доставлено через Bot API
- [x] Приветствие отправлено при входе участника (live, fake join)
- [ ] Служебные сообщения удаляются
- [ ] Капча: мут → кнопка → размут
- [x] Ссылки удаляются и выдаётся предупреждение (live, fake user + реальное сообщение)
- [ ] Антифлуд/стоп-слова: unit-тесты; нужен live-прогон
- [ ] `/warn`, `/mute`, `/ban`, `/kick` работают
- [x] `/settings`, `/stats`, `/achievements`, `/shop`, `/rank` обработаны в живой группе
- [x] Тегалка all: job `tag_broadcast` выполнен (live)
- [ ] Тегалка active/inactive/selected
- [x] Рандомайзер: `/random all` обработан в живой группе
- [x] Очки/уровни: активность +7 очков, `/me` и `/top` обработаны (live)
- [ ] Достижения/сезоны/магазин: unit-тесты; нужен полный live-прогон
- [x] Автопост once: доставлен в живой чат (message_id 119)
- [ ] Автопосты interval/cron, медиа/кнопки
- [ ] Молчуны: предупреждение и удаление
- [x] AI-ответ через сервис/API DeepSeek (модель `deepseek-flash`)
- [x] AI-генерация автопостов (3 варианта)
- [x] AI-дайджесты: 5 карточек, предпросмотр и тест-отправка (local/sandbox)
- [x] AI-общение: частоты, окно активности, rudeness, reply-bypass (unit/API)
- [x] RSS-источники и русский вывод мото-новостей (local preview)
- [ ] Yandex Traffic live: нужен `YANDEX_TRAFFIC_KEY`
- [x] AI-модерация: классификация токсичного сообщения
- [x] AI-ответ в живой группе Telegram (usage 134/266, ответ сохранён)
- [x] RAG + AI: загрузка документа → индексация → ответ по базе знаний (API)
- [ ] Userbot: вход, синхронизация, инвайты
- [x] Userbot QR-вход: endpoint + UI + автообновление QR (нужно отсканировать аккаунтом)
- [x] Web-пользователи: owner + admin, отдельные логины/пароли, Telegram-вход и доступ к выбранным чатам (unit/API)
- [x] AI откликается на имя «бот» отдельным словом, «работа»/«робот» не срабатывают (unit)
- [x] Текстовые модерационные команды для админов/владельца: цель @username/reply, длительность (unit; live-проверка)
- [x] Автопосты: ежедневно/еженедельно/ежемесячно и мультивыбор дат с временем (unit/API)
- [x] AI-контекст: имя и роль автора в каждом сообщении, текущий собеседник (unit)
- [x] QR auto-refresh проверен (токен меняется, статус остаётся qr_pending)
- [ ] Userbot: фактический вход и синхронизация
- [ ] Веб-вход через Telegram Login (HTTPS/домен)

## Инфраструктура

- [x] `hadolint Dockerfile` — без замечаний
- [x] `docker-compose.yml` / CI YAML валидны
- [ ] `docker compose up -d --build` на VPS
- [ ] HTTPS-сертификат Caddy
- [ ] Миграции при старте контейнера
- [ ] Backup/restore на реальных данных
- [ ] Healthcheck и алерты

## Блокеры

- Внешний polling-инстанс (VirtualBox) периодически перехватывает `getUpdates`; для live-проверки временно используется HTTPS webhook через минимальный прокси, веб-панель наружу не открыта.
- Для полноценного live-теста userbot и Docker нужны отдельные доступы/окружение.
- Нет данных userbot-аккаунта.
- [x] Vision: `deepseek-flash` принимает изображения; TEST-фото распознано ответом «Красный»
- Docker в текущем окружении не установлен.

## Быстрый запуск проверки после снятия блокеров

```bash
# 1. Убедиться, что других polling-инстансов нет
# 2. Указать OWNER_TELEGRAM_IDS и RUN_BOT=true в .env
python -m tgbot --host 0.0.0.0 --port 8000
# 3. В Telegram: /start, затем добавить бота в группу и выдать права
# 4. В веб-панели: чаты → настройки → приветствие/модерация → тест
```
