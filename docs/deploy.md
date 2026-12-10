# Деплой

> Подробная пошаговая инструкция для чистого VPS: [vps-deployment.md](vps-deployment.md).

## Требования

- VPS с Linux, Docker Engine 24+ и Docker Compose v2.
- Домен и DNS A-запись на IP сервера (для HTTPS и Telegram Login).
- Открытые порты 80 и 443.
- 2 ГБ RAM минимум (RAG/fastembed может потребовать 3–4 ГБ), 2 vCPU, 10+ ГБ диска.

## Шаги

1. Клонируйте репозиторий:

```bash
git clone <repo> tg-admin-bot
cd tg-admin-bot
```

2. Создайте `.env`:

```bash
cp .env.example .env
```

Заполните:

```env
ENV=production
DOMAIN=bot.example.com
WEB_PUBLIC_URL=https://bot.example.com
APP_SECRET_KEY=<длинная случайная строка>
BOT_TOKEN=123456:ABC...
BOT_USERNAME=my_admin_bot
OWNER_TELEGRAM_IDS=123456789
ADMIN_PASSWORD_HASH=<argon2-хэш или оставьте пустым>
COOKIE_SECURE=true
```

Сгенерировать хэш пароля можно локально:

```bash
python -m tgbot.tools password
```

3. Настройте BotFather:

- `/setprivacy` → бот → `Disable` (обязательно для активности и модерации ссылок).
- `/setdomain` → `bot.example.com` (для входа через Telegram).
- `/setcommands` — можно установить команды из README.

4. Создайте каталог данных и выдайте права пользователю контейнера (UID 10001):

```bash
mkdir -p data
sudo chown -R 10001:10001 data
```

5. Запустите:

```bash
docker compose up -d --build
docker compose logs -f app
```

5. Откройте `https://bot.example.com`, войдите через Telegram или пароль.

6. Добавьте бота в чат, выдайте права администратора и завершите онбординг в панели.

## Режимы получения обновлений

По умолчанию — long polling (`BOT_MODE=polling`), работает за NAT и не требует публичного URL.

Webhook (`BOT_MODE=webhook`) включается автоматически, если `WEB_PUBLIC_URL` начинается с `https://`. Секрет webhook вычисляется из `APP_SECRET_KEY`; смена ключа требует перезапуска и повторной установки webhook.

## Миграции

В Docker миграции применяются на старте (`RUN_MIGRATIONS=true`). Если база ранее была создана через `AUTO_CREATE_TABLES=true`, отметьте текущую ревизию:

```bash
docker compose exec app alembic stamp head
```

Иначе `alembic upgrade head` попытается создать существующие таблицы.

Для локальной разработки можно оставить `AUTO_CREATE_TABLES=true`; для production рекомендуется `AUTO_CREATE_TABLES=false`.

## Обновление

```bash
git pull
docker compose build
docker compose up -d
docker compose logs -f app
```

Перед обновлением сделайте бэкап: «Система → Скачать бэкап» или `python -m tgbot.tools backup`.

## HTTPS и прокси

Caddy в compose автоматически получает сертификат Let's Encrypt. Если используете свой reverse proxy, направьте его на `app:8000` и включите передачу заголовков `X-Forwarded-For`, `X-Forwarded-Proto`.

Модель эмбеддингов RAG скачивается при первом обращении и кэшируется в named volume `hf_cache` (переживает пересборку). Для RAG включите `RAG_ENABLED=true` и оставьте `EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.

## Проверка

```bash
curl -fsS https://bot.example.com/healthz
curl -fsS https://bot.example.com/api/v1/auth/config
```

`/healthz` должен вернуть `{"ok":true}`.

## Частые проблемы

- **Бот не видит сообщения** — включён privacy mode или бот не админ. Отключите privacy mode в BotFather.
- **Не приходит Telegram Login** — домен не указан в BotFather, нет HTTPS или неверный `BOT_USERNAME`.
- **Не работают автопосты** — бот не админ в целевом чате/канале или нет права публикации.
- **Инвайты недоступны** — не настроен/не подключён userbot, либо `TELEGRAM_API_ID/HASH` не заданы.
- **RAG отвечает «модуль не установлен»** — образ собран с `INSTALL_RAG=false` или extras не установлены.
- **Ошибка миграций** — см. раздел «Миграции» и `docker compose logs app`.
