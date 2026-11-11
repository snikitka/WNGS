# Крылья (WNGS)

Сайт проекта «Крылья» (wngs.by) — Flask-приложение с API-архитектурой,
админ-панелью, анкетированием, новостями, музыкой и очередями фоновых задач.

## Стек

| Компонент | Технология |
|-----------|-----------|
| Backend | Python 3.12, Flask 2.3, SQLAlchemy 2.x |
| БД | MariaDB/MySQL (`bnteamby_wings`) |
| Кэш/сессии/очереди | Redis 7 (Flask-Session, кэш, rate-limit, rq) |
| Фоновые задачи | rq + `run_worker.py` (очередь `wings_tasks`) |
| Прод-сервер | gunicorn (4 воркера × 4 потока `gthread`), systemd |
| Frontend | Jinja2-шаблоны, Tailwind CSS, локальные CDN-файлы |

## Быстрый старт (локально)

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # Linux/macOS: .venv/bin/pip
cp .env.example .env                           # заполните секреты
.venv\Scripts\python run_local.py              # dev-сервер
```

Локальные тесты: `python -m pytest` (если есть тесты) или `python test_smoke_ui.py`.

## Структура

```
app.py            — создание Flask-приложения, before_request-хуки, роуты
auth.py           — регистрация, вход, подтверждение email
admin.py          — админ-панель (пользователи, анкеты, новости)
models.py         — модели SQLAlchemy
database.py       — init_db / демо-данные
forms.py          — WTForms
config.py         — конфигурация (секреты через .env)
extensions.py     — инициализация расширений
session_security.py, redis_client.py, redis_tokens.py — сессии/безопасность/Redis
logger.py, log_client.py, log_collector.py — логирование (фоновое, в rq)
tasks.py, task_queue.py, async_tasks.py — фоновые задачи (rq)
geo_blocker.py    — гео-фильтр по IP (BY/RU/LV)
templates/        — Jinja2-шаблоны (133 шаблон)
static/           — CSS/JS/картинки/аватары
gunicorn.conf.py  — прод-конфиг gunicorn (порт 8095)
run_worker.py     — rq-воркер очереди wings_tasks
```

## Деплой на сервер

Деплой выполняется поэтапно скриптом `deploy_wngs.py`:

```bash
python deploy_wngs.py infra     # Redis, MariaDB, пользователь wngs
python deploy_wngs.py files     # раскладка кода + .env
python deploy_wngs.py venv      # Python 3.12 + зависимости
python deploy_wngs.py db        # схема, импорт данных, root-аккаунт
python deploy_wngs.py services  # systemd-юниты wngs-app, wngs-worker
python deploy_wngs.py status    # проверка здоровья
```

Секреты SSH/БД для деплоя — в `deploy_secrets.py` (не коммитится) или в
переменных окружения `WNGS_DEPLOY_*`.

Сервисы:

```bash
systemctl status wngs-app wngs-worker redis-server mariadb
journalctl -u wngs-app -f
```

Приложение слушает `127.0.0.1:8095` — снаружи его отдаёт nginx (см. пример
ниже).

### Пример nginx

```nginx
server {
    listen 443 ssl http2;
    server_name wngs.by;

    ssl_certificate     /etc/ssl/beadmin/wngs.by/wngs.by.crt;
    ssl_certificate_key /etc/ssl/beadmin/wngs.by/wngs.by.key;

    # Сжатие (HTML/CSS/JS отдаётся в 3-5 раз меньше)
    gzip on;
    gzip_comp_level 5;
    gzip_min_length 1024;
    gzip_types text/plain text/css application/json application/javascript
               text/xml image/svg+xml;

    # Статика — напрямую с диска, без Python
    location /static/ {
        alias /var/www/wngs-app/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
        access_log off;
    }

    location / {
        proxy_pass http://127.0.0.1:8095;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}

server {
    listen 80;
    server_name wngs.by;
    return 301 https://$host$request_uri;
}
```

## Тестирование

```bash
# смоук-тест на временном инстансе :8096 (systemd-юнит wngs-smoke)
python run_smoke.py all          # start + test + stop

# нагрузочный тест боевого :8095 (40 потоков × 25 запросов)
python loadtest.py http://127.0.0.1:8095 40 25
```

Последний прогон: смоук **18/18 OK**; нагрузка **1000/1000 запросов,
181 RPS, avg 185 мс, p95 427 мс**.

## Ветки

- `stable` — рабочая прод-ветка (то, что развёрнуто на сервере);
- `test` — стенд для проверки изменений перед слиянием в `stable`.
