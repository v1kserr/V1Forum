# v1forum

Утилитарное IT-сообщество и блог-платформа на **Django 5 + Channels (Daphne)** в зимней серо-ледяной палитре (`#121315`, `#1B1D20`, `#A3B8CC`, `#E4E6EB`).

## Возможности

- **Статьи и Markdown:** разделённый редактор (ввод слева, живой серверный предпросмотр справа), подсветка кода (`Pygments`), теги, лайки, древовидные комментарии и закрепление статьи в профиле.
- **Общий чат (WebSockets):** живой мессенджер на базе Django Channels с поддержкой вставки фрагментов кода и выбором языка.
- **Аутентификация:** классическая регистрация/вход (Argon2) и вход в 1 клик через **Google OAuth 2.0** (подтягивает имя и аватар).
- **Геймификация и Premium:** ежедневные и разовые квесты, начисление монет `◈`, магазин Premium-подписки, зимние/индустриальные бейджи, рамки, цветные статусы и выделение в чате.
- **Админ-панель и мониторинг (`/panel/` и `/admin/`):** доступна **только** администраторам (`role='admin'` или `superuser`; всем остальным возвращается `403 Forbidden`, кнопка в шапке скрыта). Включает телеметрию по пользователям, постам, комментариям, чату, экономике, динамику за 7 дней, топ авторов/статей, управление ролями/банами, модерацию контента и конструктор квестов.
- **Безопасность:** санитизация Markdown и кода через `nh3`, строгий `CSP` без `unsafe-inline`, параметризованный Django ORM (защита от SQLi), CSRF-токены + `HttpOnly`/`SameSite=Lax` cookies, `Argon2`, rate-limiting на вход, регистрацию, API и WebSocket.

---

## Быстрый локальный запуск

```bash
git clone <URL_ВАШЕГО_РЕПОЗИТОРИЯ> v1forum
cd v1forum

python3 -m venv venv
./venv/bin/pip install -r requirements.txt

cp .env.example .env
# Заполните DJANGO_SECRET_KEY, GOOGLE_OAUTH_CLIENT_ID и GOOGLE_OAUTH_CLIENT_SECRET в .env

./venv/bin/python manage.py migrate
./venv/bin/python manage.py seed_v1forum
./venv/bin/python manage.py createsuperuser
./venv/bin/python manage.py runserver 0.0.0.0:8000
```

Откройте `http://127.0.0.1:8000/`. После входа под суперпользователем в верхнем меню появится кнопка **«Админ-панель»** (`/panel/`).

---

## Настройка Google OAuth 2.0

В [Google Cloud Console → APIs & Services → Credentials](https://console.cloud.google.com/apis/credentials):

1. **Authorized JavaScript origins:**
   - `http://127.0.0.1:8000` (локально)
   - `https://v1-forum.duckdns.org` (продакшен)
2. **Authorized redirect URIs:**
   - `http://127.0.0.1:8000/accounts/google/callback/` (локально)
   - `https://v1-forum.duckdns.org/accounts/google/callback/` (продакшен)
3. На вкладке **OAuth consent screen → Test users** добавьте Google-аккаунты тестировщиков (если приложение в статусе *Testing*).

---

## Деплой через GitHub на сервер Ubuntu 24.04 (`v1-forum.duckdns.org`)

### 1. Подготовка на сервере

```bash
cd /opt
git clone <URL_ВАШЕГО_РЕПОЗИТОРИЯ> v1forum
cd /opt/v1forum

python3 -m venv venv
./venv/bin/pip install -r requirements.txt

cp .env.example .env
nano .env
```

Пример `.env` для продакшена:

```env
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=сгенерируйте-длинную-случайную-строку-64-символа
DJANGO_ALLOWED_HOSTS=v1-forum.duckdns.org,127.0.0.1,localhost
DJANGO_CSRF_TRUSTED_ORIGINS=https://v1-forum.duckdns.org
GOOGLE_OAUTH_CLIENT_ID=<ваш_client_id>
GOOGLE_OAUTH_CLIENT_SECRET=<ваш_client_secret>
```

Сгенерировать `DJANGO_SECRET_KEY`:

```bash
./venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Примените миграции, сидер квестов, создайте администратора и соберите статику:

```bash
./venv/bin/python manage.py migrate
./venv/bin/python manage.py seed_v1forum
./venv/bin/python manage.py createsuperuser
./venv/bin/python manage.py collectstatic --noinput
chown -R www-data:www-data /opt/v1forum
```

### 2. Запуск ASGI-сервера (Daphne) через systemd

```bash
cp /opt/v1forum/deploy/v1forum.service /etc/systemd/system/v1forum.service
systemctl daemon-reload
systemctl enable --now v1forum
systemctl status v1forum
```

Daphne запустится на `127.0.0.1:8001` (HTTP + WebSockets).

### 3. Настройка Nginx и SSL (Certbot)

**Вариант A — стандартный Nginx (порт 80/443 напрямую):**

```bash
cp /opt/v1forum/deploy/nginx-v1forum.conf /etc/nginx/sites-available/v1-forum.duckdns.org
ln -s /etc/nginx/sites-available/v1-forum.duckdns.org /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx -d v1-forum.duckdns.org
```

**Вариант B — если на сервере порт 443 уже занят Nginx `stream` (SNI-роутингом):**

1. Добавьте минимальный HTTP-блок на порт 80 для ACME-проверки (`/var/www/acme`) и редиректа на HTTPS, получите сертификат через:
   ```bash
   certbot certonly --webroot -w /var/www/acme -d v1-forum.duckdns.org
   ```
2. Добавьте в карту `stream` SNI-маршрут `v1-forum.duckdns.org -> 127.0.0.1:9444` (с `proxy_protocol on`), а в `sites-available/v1-forum.duckdns.org` используйте `listen 127.0.0.1:9444 ssl http2 proxy_protocol;` с сертификатами `/etc/letsencrypt/live/v1-forum.duckdns.org/` и проксированием `/` и `/ws/` на `http://127.0.0.1:8001`.
3. Проверьте `nginx -t && systemctl reload nginx`.

---

## Запуск тестов

```bash
./venv/bin/python manage.py test -v 2
```

---

## Масштабирование и резервное копирование

### Подключение PostgreSQL (с морфологическим поиском) и Redis

1. Установите на сервере PostgreSQL и Redis:
```bash
apt install -y postgresql postgresql-contrib redis-server
./venv/bin/python -m pip install "psycopg[binary]" channels-redis
```

2. Создайте базу и пользователя в PostgreSQL:
```bash
sudo -u postgres psql -c "CREATE USER v1forum WITH PASSWORD 'STRONG_DB_PASSWORD';"
sudo -u postgres psql -c "CREATE DATABASE v1forum OWNER v1forum;"
```

3. Добавьте в `/opt/v1forum/.env`:
```env
POSTGRES_DB=v1forum
POSTGRES_USER=v1forum
POSTGRES_PASSWORD=STRONG_DB_PASSWORD
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
REDIS_URL=redis://127.0.0.1:6379/0
```

4. Примените миграции, создайте квесты и перезапустите сервис:
```bash
./venv/bin/python manage.py migrate
./venv/bin/python manage.py seed_v1forum
./venv/bin/python manage.py createsuperuser
systemctl restart v1forum
```
*(При подключении PostgreSQL поиск в `/search/` и `/posts/?q=...` автоматически переключается на полнотекстовый `SearchVector` с русской морфологией, а при подключении `REDIS_URL` и кэш/rate-limiter, и WebSockets Channels автоматически работают через Redis.)*

### Ежедневный бэкап SQLite по cron

```bash
chmod +x /opt/v1forum/deploy/backup_db.sh
crontab -e
# Добавьте строку (ежедневно в 03:30):
30 3 * * * /opt/v1forum/deploy/backup_db.sh >> /var/log/v1forum-backup.log 2>&1
```
