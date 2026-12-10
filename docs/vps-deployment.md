# Пошаговое развёртывание TG Admin Bot на VPS

Инструкция рассчитана на чистый VPS с **Ubuntu 24.04 LTS** и Docker Compose. В результате приложение будет доступно по HTTPS, бот — получать обновления Telegram, панель — открываться в браузере, данные — сохраняться в `./data`.

## 0. Что понадобится

- VPS: минимум **2 vCPU / 4 ГБ RAM / 40 ГБ SSD**. Для RAG (fastembed) 4 ГБ — практический минимум, лучше 4–8 ГБ.
- Домен или поддомен, например `bot.example.com`, с доступом к DNS.
- Токен бота от [@BotFather](https://t.me/BotFather).
- Ваш Telegram ID (узнать у [@userinfobot](https://t.me/userinfobot)).
- Доступ к VPS по SSH-ключу.
- Опционально: ключ DeepSeek, API ID/hash для userbot.

### Архитектура

```text
Интернет
   │ 80/443
   ▼
Caddy (контейнер) ──► app:8000 (FastAPI + aiogram + воркеры)
                         │
                         ├── ./data/bot.db        (SQLite)
                         ├── ./data/media/        (медиа)
                         ├── ./data/qdrant/       (RAG-индекс)
                         └── named volume hf_cache (модель эмбеддингов)
```

Наружу открыты только **80** и **443**. Порт приложения `8000` не публикуется.

---

## 1. Создание VPS и DNS

1. Создайте VPS с Ubuntu 24.04 LTS, укажите SSH-ключ.
2. Запишите публичный IP.
3. В DNS создайте запись:

   | Тип | Имя | Значение |
   |---|---|---|
   | A | `bot` | `<IP_VPS>` |
   | AAAA | `bot` | IPv6, если он есть у VPS |

4. Проверьте распространение DNS:

```bash
dig +short bot.example.com
```

Должен вернуться IP VPS. Если используете Cloudflare, на первом запуске проще включить **DNS only** (серое облако), чтобы Caddy смог получить Let's Encrypt. Позже можно включить проксирование, выбрав SSL/TLS **Full (strict)**.

---

## 2. Первый вход и базовая защита сервера

Подключитесь:

```bash
ssh root@<IP_VPS>
```

### 2.1. Обновление и время

```bash
apt-get update && apt-get upgrade -y
apt-get install -y curl ca-certificates gnupg ufw fail2ban unattended-upgrades jq rsync
timedatectl set-timezone Europe/Moscow   # или UTC, если удобнее
timedatectl
```

Часовой пояс сервера не влияет на расписание постов: у каждого чата есть свой часовой пояс в настройках.

### 2.2. Пользователь deploy

```bash
adduser deploy
usermod -aG sudo deploy

mkdir -p /home/deploy/.ssh
cp /root/.ssh/authorized_keys /home/deploy/.ssh/authorized_keys
chown -R deploy:deploy /home/deploy/.ssh
chmod 700 /home/deploy/.ssh
chmod 600 /home/deploy/.ssh/authorized_keys
```

Проверьте вход в **новом** терминале:

```bash
ssh deploy@<IP_VPS>
```

Если у root не было `authorized_keys`, скопируйте свой ключ с локальной машины:

```bash
ssh-copy-id deploy@<IP_VPS>
```

### 2.3. SSH hardening

Только после успешного входа под `deploy`:

```bash
sudo nano /etc/ssh/sshd_config.d/99-hardening.conf
```

```sshconfig
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
```

Проверьте и перезагрузите SSH, **не закрывая текущую сессию**:

```bash
sudo sshd -t
sudo systemctl reload ssh
```

В новом терминале снова проверьте `ssh deploy@<IP_VPS>`.

### 2.4. Firewall

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status verbose
```

Важно: Docker может обходить UFW для опубликованных портов. В проекте публикуются только 80/443 у Caddy; порт приложения наружу не публикуется. Дополнительно закройте лишнее в firewall панели провайдера.

### 2.5. Swap (если RAM ≤ 4 ГБ)

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swap.conf
sudo sysctl --system
```

### 2.6. Автообновления и fail2ban

```bash
sudo dpkg-reconfigure --priority=low unattended-upgrades
sudo systemctl enable --now fail2ban
sudo fail2ban-client status
```

---

## 3. Установка Docker

Официальный репозиторий Docker:

```bash
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
  sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y \
  docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
```

Проверка:

```bash
sudo docker run --rm hello-world
docker --version
docker compose version
```

Разрешите `deploy` работать с Docker:

```bash
sudo usermod -aG docker deploy
```

Выйдите и зайдите снова, затем проверьте `docker ps` без `sudo`.

> Членство в группе `docker` фактически равно root-доступу. Не добавляйте туда посторонних пользователей.

---

## 4. Клонирование проекта

```bash
sudo mkdir -p /opt/tg-admin-bot
sudo chown deploy:deploy /opt/tg-admin-bot

git clone https://github.com/unstopable-thor/tg-admin-bot.git /opt/tg-admin-bot
cd /opt/tg-admin-bot
git log --oneline -3
```

Если репозиторий приватный, используйте deploy key:

```bash
ssh-keygen -t ed25519 -C "tg-admin-bot-vps" -f ~/.ssh/tg_admin_bot
cat ~/.ssh/tg_admin_bot.pub
```

Публичный ключ добавьте в GitHub: **Repository → Settings → Deploy keys → Add deploy key** (только read). Затем:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/tg_admin_bot" \
  git clone git@github.com:unstopable-thor/tg-admin-bot.git /opt/tg-admin-bot
```

---

## 5. Настройка `.env`

```bash
cd /opt/tg-admin-bot
cp .env.example .env
chmod 600 .env
nano .env
```

### 5.1. Сгенерируйте секреты

```bash
openssl rand -hex 32   # APP_SECRET_KEY
openssl rand -hex 32   # USERBOT_SESSION_KEY (если нужен userbot)
```

`APP_SECRET_KEY` подписывает сессии и webhook-секрет. После его смены все веб-сессии инвалидируются, а webhook нужно переустановить (в webhook-режиме приложение сделает это само при старте).

### 5.2. Пример production `.env`

```env
ENV=production
LOG_LEVEL=INFO
DATA_DIR=data

# --- Telegram ---
BOT_TOKEN=123456789:AA...ваш_токен
BOT_USERNAME=my_admin_bot
OWNER_TELEGRAM_IDS=123456789
RUN_BOT=true
BOT_MODE=webhook

# --- Web ---
DOMAIN=bot.example.com
WEB_PUBLIC_URL=https://bot.example.com
APP_SECRET_KEY=<64-символьный-hex>
# Оставьте ADMIN_PASSWORD пустым, если используете хэш ниже
ADMIN_PASSWORD=
ADMIN_PASSWORD_HASH=<argon2-хэш>
COOKIE_SECURE=true

# --- База ---
# Пусто = SQLite в data/bot.db
DATABASE_URL=
AUTO_CREATE_TABLES=false

# --- AI ---
AI_ENABLED=true
AI_API_KEY=<ключ DeepSeek>
AI_BASE_URL=https://api.deepseek.com
AI_MODEL=deepseek-flash
AI_REASONING_MODEL=deepseek-v4-pro
AI_VISION_MODEL=deepseek-flash
AI_DAILY_TOKEN_CAP=100000

# --- AI-дайджесты ---
# Публичный информер Яндекс.Пробок работает без ключа; ключ опционален.
TRAFFIC_PROVIDER=yandex
YANDEX_TRAFFIC_KEY=
DIGEST_CATCH_UP_MINUTES=120

# --- RAG ---
RAG_ENABLED=true
EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
EMBEDDING_CACHE_DIR=

# --- Userbot (опционально) ---
USERBOT_ENABLED=false
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
USERBOT_SESSION_KEY=<второй-64-символьный-hex>

# --- Лимиты ---
TAG_BATCH_SIZE=5
TAG_DELAY_MS=1500
INVITE_DAILY_LIMIT=40
INVITE_DELAY_SECONDS=30
MESSAGES_RETENTION_DAYS=30
BACKUP_KEEP=7
```

Пояснения:

- `DOMAIN` — домен для Caddy, **без** `https://`.
- `WEB_PUBLIC_URL` — полный HTTPS-URL панели, **с** `https://`, без слэша на конце.
- `BOT_USERNAME` — без `@`, должен совпадать с username бота.
- `OWNER_TELEGRAM_IDS` — один или несколько ID через запятую.
- `BOT_MODE=webhook` рекомендуется на VPS с доменом. Для polling используйте `BOT_MODE=polling`; публичный URL всё равно нужен для панели и Telegram Login.
- `AUTO_CREATE_TABLES=false` — в Docker схема создаётся миграциями.
- `AI_VISION_MODEL=deepseek-flash` включает Vision; если у провайдера нет vision-модели, оставьте поле пустым.
- Для RAG нужен образ, собранный с `INSTALL_RAG=true` (так задано в `docker-compose.yml`).

### 5.3. Хэш пароля

Способ 1 — на компьютере, где установлены зависимости:

```bash
python -m tgbot.tools password
```

Способ 2 — после первой сборки образа:

```bash
docker compose build
docker compose run --rm -it --no-deps --entrypoint python app -m tgbot.tools password
```

Вставьте полученный `argon2`-хэш в `ADMIN_PASSWORD_HASH`. После этого `ADMIN_PASSWORD` можно оставить пустым.

Важно: в Argon2-хэше есть символы `$`. В `.env` заключите значение в **одинарные кавычки**, чтобы Docker Compose не попытался интерполировать `$v`/`$m`:

```env
ADMIN_PASSWORD_HASH='$argon2id$v=19$m=65536,t=3,p=4$...'
```

### 5.4. Права на данные

```bash
mkdir -p data
sudo chown -R 10001:10001 data
sudo chmod 600 .env
```

Контейнер работает от UID/GID `10001`. Если права неверные, приложение не сможет создать `bot.db`.

---

## 6. Настройка бота в BotFather

1. `/newbot` → имя и username → сохраните токен в `BOT_TOKEN`.
2. `/setprivacy` → выберите бота → **Disable**.
   - Без этого бот не видит обычные сообщения и не может модерировать.
   - После смены privacy **удалите и заново добавьте бота** в существующие группы.
3. `/setdomain` → `bot.example.com`.
   - Нужно для Telegram Login Widget.
   - Домен должен открываться по HTTPS.
4. `/setcommands` не обязательно: при старте приложение само устанавливает меню команд.
5. Добавьте бота в тестовую группу.
6. Выдайте права администратора:
   - удаление сообщений;
   - ограничение участников;
   - приглашения;
   - публикация сообщений;
   - закрепление сообщений.

Проверка прав:

```bash
# после запуска приложения
curl -fsS https://bot.example.com/healthz
```

В панели: **Чаты → тестовый чат → «Права бота»**.

---

## 7. Сборка и первый запуск

```bash
cd /opt/tg-admin-bot
docker compose config          # проверка подстановки .env
docker compose build           # первый раз 5–15 минут, качает зависимости
docker compose up -d
docker compose ps
```

Смотрите логи:

```bash
docker compose logs -f app
```

Ожидаемые сообщения:

- `Running database migrations...`
- `Application startup complete`
- `Bot polling started` **или** `Webhook configured`
- отсутствие `TelegramConflictError`.

Проверьте health:

```bash
curl -fsS https://bot.example.com/healthz
# {"ok":true,"service":"TG Admin Bot"}
```

Если Caddy ещё получает сертификат, подождите 1–2 минуты:

```bash
docker compose logs -f caddy
```

### Если 502 Bad Gateway

```bash
docker compose ps
docker compose logs --tail=200 app
docker compose logs --tail=100 caddy
```

Частые причины:

- приложение ещё запускается;
- миграции упали;
- нет прав на `data`;
- контейнер `app` не healthy.

Не удаляйте `data/` и не делайте `docker compose down -v` — это может уничтожить базу.

---

## 8. Проверка Telegram webhook

В webhook-режиме приложение само вызывает `setWebhook`, если `WEB_PUBLIC_URL` начинается с `https://`.

```bash
cd /opt/tg-admin-bot
set -a
. ./.env
set +a

curl -sS "https://api.telegram.org/bot${BOT_TOKEN}/getWebhookInfo" | jq .
```

Ожидаемо:

- `url` = `https://bot.example.com/tg/webhook`;
- `pending_update_count` = 0;
- `last_error_message` отсутствует.

Если URL пустой:

- проверьте `RUN_BOT=true`;
- `BOT_MODE=webhook`;
- `WEB_PUBLIC_URL=https://...`;
- `docker compose logs app` на ошибки `setWebhook`.

Если `last_error_message` содержит `Wrong response from the webhook`:

- `curl -I https://bot.example.com/tg/webhook` должен вернуть не 5xx;
- проверьте Caddy и `docker compose logs app`;
- секрет webhook вычисляется из `APP_SECRET_KEY`; после его смены перезапустите приложение.

### Переключение webhook ↔ polling

Одновременно можно использовать только один способ.

В polling:

- `BOT_MODE=polling`;
- webhook должен быть удалён.

Удалить webhook можно так (токен не попадает в историю, если использовать переменную):

```bash
set -a; . ./.env; set +a
curl -sS "https://api.telegram.org/bot${BOT_TOKEN}/deleteWebhook?drop_pending_updates=false" | jq .
```

Затем:

```bash
docker compose restart app
```

Polling-режим работает за NAT и не требует публичного URL для получения обновлений, но публичный HTTPS всё равно нужен для панели и Telegram Login.

---

## 9. Первый вход в панель

Откройте:

```text
https://bot.example.com
```

Варианты входа:

1. **Telegram Login** — если `BOT_USERNAME`, домен в BotFather и `OWNER_TELEGRAM_IDS` настроены.
2. **Пароль** — если задан `ADMIN_PASSWORD_HASH` (или временно `ADMIN_PASSWORD`).

После входа:

- проверьте **Дашборд**;
- откройте **Система** — статусы БД, бота, AI, RAG;
- смените временный пароль;
- создайте отдельных веб-администраторов, если нужно.

Если Telegram Login не появляется:

- в BotFather `/setdomain` указан **точный** домен;
- сайт открыт по HTTPS;
- `BOT_USERNAME` без `@`;
- ваш Telegram ID есть в `OWNER_TELEGRAM_IDS`;
- cookies не блокируются;
- `WEB_PUBLIC_URL` совпадает с адресом в браузере.

---

## 10. Подключение группы и первичная настройка

1. Добавьте бота в группу.
2. Выдайте права администратора.
3. Отключите privacy mode и **пере-добавьте** бота, если меняли настройку.
4. Отправьте в группе:

```text
/id
```

5. В панели откройте **Чаты** — группа должна появиться.
6. Настройте:
   - приветствие и кнопки;
   - captcha;
   - антифлуд;
   - фильтр ссылок;
   - стоп-слова;
   - ранги и геймификацию;
   - автопосты.

Проверьте на тестовом участнике, прежде чем включать жёсткие наказания.

---

## 11. AI и RAG

### AI

Заполните:

```env
AI_ENABLED=true
AI_API_KEY=...
AI_MODEL=deepseek-flash
AI_REASONING_MODEL=deepseek-v4-pro
```

Перезапустите:

```bash
docker compose up -d
```

В панели **AI-центр** доступны персона, триггеры, RAG, модерация и генерация постов.

### RAG

В `docker-compose.yml` уже задано:

```yaml
build:
  args:
    INSTALL_RAG: "true"
```

Включите:

```env
RAG_ENABLED=true
```

Первый запрос скачает модель эмбеддингов в named volume `hf_cache`. Это может занять несколько минут и 1–2 ГБ RAM. Для комфортной работы RAG рекомендуется 4–8 ГБ RAM.

Документы загружаются в **AI-центр → RAG**, после чего AI отвечает по базе знаний. Локальный Qdrant хранится в `data/qdrant`; при backup копируйте весь `data/`, а не только `bot.db`.

### Vision

Vision работает с моделью, поддерживающей изображения. Для DeepSeek используется `deepseek-flash`; если у провайдера её нет, оставьте `AI_VISION_MODEL` пустым — переключатель Vision будет недоступен.

---

## 12. Userbot (опционально)

Нужен для:

- полного списка участников;
- истории сообщений;
- инвайтов по `@username`;
- DM-рассылок.

1. Получите `API_ID` и `API_HASH` на [my.telegram.org](https://my.telegram.org) → API development tools.
2. Заполните:

```env
USERBOT_ENABLED=true
TELEGRAM_API_ID=...
TELEGRAM_API_HASH=...
USERBOT_SESSION_KEY=<64-символьный-hex>
```

3. Перезапустите:

```bash
docker compose up -d
```

4. В панели **Система → Userbot** нажмите **«Войти по QR»**.
5. На телефоне: **Telegram → Настройки → Устройства → Подключить устройство**.
6. Отсканируйте QR.
7. При 2FA введите пароль.

После подключения:

- **Чаты → Синхронизировать** — подтянет участников;
- **Инвайты** — добавление по username;
- **Участники** — полный список.

Userbot — отдельный аккаунт с риском ограничений. Соблюдайте лимиты Telegram и используйте отдельный аккаунт.

---

## 13. Бэкапы

### Встроенные

Приложение раз в сутки пишет ZIP в `data/backups/` и хранит `BACKUP_KEEP` последних архивов. В архив входят SQLite-снимок и медиа.

Ручной бэкап:

- панель **Система → Скачать бэкап**;
- или:

```bash
docker compose exec app python -m tgbot.tools backup
```

### Внешний бэкап

Храните копии **вне VPS**. Рекомендуется шифровать архив, потому что в него входит `.env` с токенами.

Самый простой вариант — `age` с публичным ключом. Приватный ключ создайте **на своём компьютере**, а на VPS храните только публичный recipient:

```bash
# на своём компьютере
age-keygen -o age-key.txt
# скопируйте публичный ключ (age1...)
```

На VPS:

```bash
sudo apt-get install -y age
sudo mkdir -p /var/backups/tg-admin-bot
sudo tar -czf - -C /opt/tg-admin-bot data .env | \
  age -r age1ВАШ_ПУБЛИЧНЫЙ_КЛЮЧ > /var/backups/tg-admin-bot/tgab-$(date +%F).tar.gz.age
```

Cron (подставьте публичный ключ; приватный ключ на VPS **не** храните):

```cron
15 3 * * * root tar -czf - -C /opt/tg-admin-bot data .env | age -r age1ВАШ_ПУБЛИЧНЫЙ_КЛЮЧ > /var/backups/tg-admin-bot/tgab-$(date +\%F).tar.gz.age
```

Альтернатива — `rclone` с отдельным encrypted remote. Настройте `rclone`/S3/внешний диск и retention. Проверяйте восстановление раз в месяц.

### Восстановление

```bash
cd /opt/tg-admin-bot
docker compose down

# Расшифруйте внешний архив (ключ — на вашем компьютере)
mkdir -p /tmp/tgab-restore
age -d -i /path/to/age-key.txt /var/backups/tg-admin-bot/tgab-YYYY-MM-DD.tar.gz.age | \
  tar -xzf - -C /tmp/tgab-restore

# Верните data и .env, затем проверьте права
sudo rsync -a --delete /tmp/tgab-restore/data/ /opt/tg-admin-bot/data/
sudo cp /tmp/tgab-restore/.env /opt/tg-admin-bot/.env
sudo chown -R 10001:10001 /opt/tg-admin-bot/data
sudo chmod 600 /opt/tg-admin-bot/.env

docker compose up -d
docker compose logs -f app
```

Если восстанавливаете старую БД, приложение применит миграции при старте. Перед восстановлением сохраните текущую БД.

> `rsync --delete` удаляет файлы в `data/`, которых нет в архиве. Убедитесь, что архив полный. Для первого раза можно заменить на `rsync -a` без `--delete`.

---

## 14. Обновление проекта

Всегда делайте бэкап перед обновлением.

```bash
cd /opt/tg-admin-bot
git pull --ff-only
docker compose build
docker compose up -d
docker compose logs -f app
curl -fsS https://bot.example.com/healthz
```

Миграции применяются автоматически (`RUN_MIGRATIONS=true`). Не удаляйте `data/`.

### Откат

```bash
git log --oneline -10
git checkout <предыдущий-коммит>
docker compose build
docker compose up -d
```

Если новая версия изменила схему БД, откат кода без восстановления БД может быть несовместим. Держите бэкап перед обновлением.

Не используйте `docker compose down -v` без понимания последствий: `-v` удаляет named volumes (`caddy_data`, `hf_cache`).

---

## 15. Мониторинг и логи

```bash
docker compose ps
docker compose logs --tail=200 app
docker compose logs --tail=100 caddy
docker stats
df -h
free -h
curl -fsS https://bot.example.com/healthz
```

Рекомендуется:

- внешний uptime-монитор на `/healthz` (Uptime Kuma, Healthchecks.io);
- алерт на диск > 80%;
- алерт на `app` unhealthy;
- ротация Docker-логов. Пример `/etc/docker/daemon.json`:

```json
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "20m",
    "max-file": "5"
  }
}
```

После изменения:

```bash
sudo systemctl restart docker
```

---

## 16. Безопасность: чек-лист

- [ ] SSH только по ключам, root-вход запрещён.
- [ ] UFW: открыты только 22/80/443.
- [ ] Docker и ОС обновляются.
- [ ] `.env` имеет права `600` и не попадает в git.
- [ ] `APP_SECRET_KEY` и `USERBOT_SESSION_KEY` — случайные, разные.
- [ ] `COOKIE_SECURE=true`, HTTPS работает.
- [ ] Бот — администратор только с нужными правами.
- [ ] Owner ID ограничен доверенными людьми.
- [ ] Бэкапы шифруются и хранятся вне VPS.
- [ ] Токены/ключи, попавшие в чаты или логи, перевыпущены.
- [ ] Userbot — отдельный аккаунт с соблюдением лимитов Telegram.
- [ ] Caddy автоматически продлевает сертификат; проверьте `docker compose logs caddy`.

---

## 17. Диагностика

### 502 Bad Gateway

```bash
docker compose ps
docker compose logs --tail=200 app
docker compose logs --tail=100 caddy
```

Проверьте:

- `app` healthy;
- порт 8000 слушается внутри контейнера;
- права на `data` (`10001:10001`);
- миграции не упали.

### Бот не отвечает

- `BOT_TOKEN` верный;
- `RUN_BOT=true`;
- `BOT_MODE` соответствует способу доставки;
- нет второго экземпляра с тем же токеном;
- privacy mode отключён;
- бот администратор;
- в webhook-режиме `getWebhookInfo` без ошибок.

Конфликт:

```text
TelegramConflictError: terminated by other getUpdates request
```

Остановите другой экземпляр (старый контейнер, копию на другом сервере, VM). В polling-режиме одновременно может работать только один потребитель.

### Telegram Login не работает

- `/setdomain` в BotFather = точный домен;
- HTTPS валиден;
- `BOT_USERNAME` без `@`;
- ваш ID в `OWNER_TELEGRAM_IDS`;
- `WEB_PUBLIC_URL` совпадает с URL;
- cookies не блокируются.

### Webhook 401/403/500

- `APP_SECRET_KEY` не менялся после установки webhook;
- Caddy проксирует `/tg/webhook` без переписывания пути;
- `docker compose logs app`;
- проверьте `getWebhookInfo.last_error_message`;
- при необходимости перезапустите `app` — в webhook-режиме он переустановит webhook.

### Миграции

```bash
docker compose exec app alembic current
docker compose exec app alembic heads
docker compose logs app | grep -i migration
```

Если БД ранее создавалась через `AUTO_CREATE_TABLES=true` и миграции падают:

```bash
docker compose exec app alembic stamp head
```

Делайте это только после бэкапа и если схема действительно соответствует моделям.

### RAG не работает

- образ собран с `INSTALL_RAG=true`;
- `RAG_ENABLED=true`;
- хватает RAM;
- модель скачалась в `hf_cache`;
- документ в статусе `ready`;
- `data/qdrant` не повреждён.

### Userbot

- `TELEGRAM_API_ID/HASH` заданы;
- `USERBOT_ENABLED=true`;
- QR отсканирован;
- 2FA подтверждён;
- `USERBOT_SESSION_KEY` не менялся после входа (иначе сессия не расшифруется).

### Нет места на диске

```bash
df -h
docker system df
docker compose logs --tail=100 app
```

Не удаляйте `data/` и named volumes без бэкапа.

### SQLite locked

Убедитесь, что запущен **один** экземпляр приложения. Не запускайте второй контейнер/локальную копию на той же БД.

---

## 18. Быстрый чек-лист запуска

```bash
# 1. DNS
dig +short bot.example.com

# 2. Код
cd /opt/tg-admin-bot
git pull --ff-only

# 3. Конфигурация
nano .env
chmod 600 .env
mkdir -p data
sudo chown -R 10001:10001 data

# 4. Запуск
docker compose config
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f app

# 5. Проверка
curl -fsS https://bot.example.com/healthz
set -a; . ./.env; set +a
curl -sS "https://api.telegram.org/bot${BOT_TOKEN}/getWebhookInfo" | jq .

# 6. Панель
# https://bot.example.com
```

После первого запуска:

1. Войдите в панель.
2. Добавьте бота в группу и выдайте права.
3. Настройте приветствие, капчу и модерацию.
4. Подключите AI/RAG.
5. При необходимости подключите userbot по QR.
6. Настройте внешние бэкапы.
