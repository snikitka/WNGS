# Документация проекта «Крылья» (wngs.by)

> Сайт-воронка набора в волонтёрский отряд «Крылья» при НДЦ «Зубренок» (Беларусь).
> Аудитория: школьники 14–18 лет, набор на летние смены 2026.
> Документ подготовлен автоматически по результатам аудита кодовой базы (ноябрь 2026).

---

## 1. Стек технологий

| Слой | Технология |
|---|---|
| Язык / фреймворк | Python 3, **Flask 2.3.3** |
| Авторизация | Flask-Login 0.6.3 (cookie-сессии, remember-me 7 дней) |
| Формы / CSRF | Flask-WTF 1.1.1 + глобальный `CSRFProtect` |
| ORM | Flask-SQLAlchemy 3.0.5 → **MySQL/MariaDB** (PyMySQL) |
| Сессии | **Flask-Session в Redis** (`SESSION_TYPE=redis`) |
| Кэш | Flask-Caching → Redis (`wings_*`), собственный декоратор `cache_page()` |
| Файлы | **Локальное хранилище** `static/s3/<bucket>/` (бывший S3 `storage-623.s3hoster.by` больше не используется, boto3 удалён) |
| Почта | Flask-Mail → SMTP `smtp.hoster.by:587` |
| Уведомления | Telegram Bot API (параллельно с email) |
| Рендер | **Jinja2, серверный рендеринг** (большинство страниц) |
| CSS | **Tailwind CDN** (Play) + инлайновый неоморфизм в `base.html`; тема dark/light по классу `.dark` |
| Иконки | Iconify CDN (lucide) |
| JS | Vanilla JS инлайном в шаблонах; единый API-клиент **не подключён** |
| Фоновые задачи | 3 механизма одновременно: потоки `async_tasks.py`, RQ (`task_queue.py`), (Celery — только в мёртвой FastAPI-ветке) |
| Мониторинг | `/health*`, `health_monitor.py`, `server_monitor.py` (таблица `server_logs`), удалённый Log Server |
| Запуск (прод) | pm2 → **gunicorn 4 воркера** на `127.0.0.1:6060` (`ecosystem.config.js`) |
| Домены | `wngs.by`, `old.wngs.by`, `api.wngs.by` (внешний FastAPI, кода в репо нет), `help.wngs.by`, S3, uptime |

**Важно:** `requirements.txt` неполон — реально используются ещё `rq`, `python-dotenv`, `Flask-Session`, `gunicorn`.

---

## 2. Архитектура кода

```
app.py            (~4450 строк) — главный модуль: app, before/after_request, большинство маршрутов
auth.py           — blueprint auth: регистрация, вход, пароли, Telegram (12 маршрутов)
admin.py          — blueprint admin: админка (58 маршрутов)
test_routes.py    — /task5 + /api/task5/* (регистрируется в app.py)
new_ui.py         — blueprint new_ui (/new) — МЁРТВЫЙ ПРОТОТИП (см. §7)
models.py         — ~28 моделей SQLAlchemy
forms.py          — все WTForms
config.py         — Config (обязательные env-переменные, окна анкет, S3, SMTP)
decorators.py     — rate_limit, check_account_active, root_required, protect_user_management
session_security.py / session_manager.py — «мягкая» защита сессии, retry при ошибках БД
email_sender.py / async_tasks.py / task_queue.py / tasks.py — письма и фон
file_validator.py — валидация загрузок (magic bytes, MIME, размер)
geo_blocker.py    — НЕ подключён (логика продублирована в app.py)
redis_tokens.py   — НЕ подключён
templates/        — ~170 шаблонов Jinja2
static/           — css/js/fonts/audio (большинство файлов-сироты, не подключаются)
```

### 2.1 Глобальные хуки (порядок выполнения)

`before_request`:
1. `ensure_clean_session` — rollback «грязной» сессии SQLAlchemy.
2. `log_page_view` — remote-логи просмотров (кроме `/static`, `/api`).
3. `gentle_session_security` — проверка сессии (смена UA → предупреждение, не разлогин).
4. `restrict_by_ip_and_country` — **гео-фильтр**: разрешены `BY, RU, LV` + белый список IP; определение страны через `ip-api.com` (кэш Redis 24 ч); отказ → **451** (HTML или JSON для `/api/*`).
5. `check_server_status` — **maintenance-режим** через `Config.STATUS_SERVER` → 503 `server_off.html`.

`after_request`:
- cookie `csrf_token` в каждый ответ;
- служебные cookie `SoftStream-*`.

`errorhandlers`: 404/403/413/503 (для `/api/*` — JSON, иначе HTML-шаблоны).

### 2.2 Роли и доступ

`user` → `admin` → `root`, плюс `ice` (замороженный аккаунт).
- Весь `/admin/*` — два `before_request` в `admin.py` + `admin_required`.
- `root_required` — новости, логи, рассылка, песни, приглашения, S3, сброс пароля.
- ⚠️ Часть `/api/admin/*` в `app.py` проверяет роль **инлайном** (`current_user.role not in ['admin','root']`) вместо декоратора — расхождение логики.
- `check_account_active` — `is_deleted` → 403.
- ⚠️ **Rate-limit** (`decorators.rate_limit`) работает **в памяти процесса** → неэффективен с 4 gunicorn-воркерами; применён только к 2 Telegram-эндпоинтам.

---

## 3. Предметная логика (механики)

### 3.1 Воронка отбора: «Школа волонтёра» = 5 заданий

```
Регистрация → код подтверждения email → Вход (пароль | Telegram Widget)
   ↓
Задание 1: Основная анкета        /anketa            (OneTimeToken)
Задание 2: Достижения             /second-anketa     (OneTimeToken + файлы в S3)
Задание 3: «Зубренок и Крылья»    /third-anketa      (OneTimeToken)
Задание 4: Сочинение              /fourth-anketa     (OneTimeToken)
Задание 5: Итоговый тест          /task5             (10 вопросов из 50, 15 минут)
   ↓
Проверка админами: статусы (sent → under_review → stage1..4_passed → approved/rejected)
                   баллы (ball), admin_rating
   ↓
Отбор → Смены (1–5): предварительный список → основной ShiftParticipant
```

**Ключевые правила доступа:**
- Каждая анкета открывается **только по одноразовой ссылке** (`OneTimeToken`, uuid4, 24 ч), которая генерится кнопкой в профиле (`/api/generate-*-anketa-token`) и гасится при отправке (`used=True`).
- Окна дат: `ANKETA_ONE_START/STOP` … `ANKETA_SIX_*` в `.env`, проверка `is_anketa_available(n)` по минскому времени.
- Цепочка: анкета 3 требует 1+2; анкета 4 требует 1+3; тест требует 1+2+3+4.
- `rejected` на первой анкете блокирует 2/3/4.
- Ответы хранятся как **JSON-строка** в `response_data` (Text), отдельные колонки `ball`, `ball_1..4`, `status`.

### 3.2 Тест (Задание 5) — `test_routes.py`
- `can_access_test`: окно дат №5 + все 4 анкеты + не пройден.
- `POST /api/task5/start` — `random.sample` ровно 10 вопросов → `UserTestAttempt` + 10 `UserTestAnswer`.
- `POST /api/task5/submit` — подсчёт по `correct_option`, `score 0–10`, `test_completed=True`.
- Таймер 15 минут: по истечении авто-завершение с `score=0` (`/api/task5/expire`).

### 3.3 Профиль (`/profile` → `profile_new.html`)
Статусы всех 5 заданий, причина отказа, зачисленные смены, привязка Telegram, кнопки генерации токенов, выбор аватара, история входов (`/profile/login-history` — клиентский рендер).

### 3.4 Смены (Shifts)
- `ShiftParticipant(user_id, shift_number 1..N)` — UNIQUE(user_id, shift_number).
- `PreliminaryShiftParticipant` — предварительный список; перенос через `move-to-main`.
- Подбор из approved-пользователей с фильтром по желаемым сменам (**MySQL `JSON_CONTAINS`** по `$.desired_shifts`).
- Экспорт таблицы смены → одноразовая ссылка `SharedReport` (7 дней, 1 использование) → `/share/shift-export/<token>`.

### 3.5 Тикеты поддержки
Пользователь: `/support` (создание), `/support/tickets`, `/support/ticket/<id>` (переписка).
Админ: `/admin/support` (root), ответ `is_admin_reply=True`, статусы `new/in_progress/closed/rejected`.
Письма уведомлений уходят в фон через `async_tasks` (потоки).

### 3.6 Прочее
- **Приглашения (`Invitation`)** — код+пароль, `max_uses`, срок; использование через `POST /api/verify-volunteer` → `profile_completed=True` (это верификация волонтёра, а не регистрация).
- **Короткие ссылки** (`/s/<token>`) — пароль, срок, click_count, буферная страница с предупреждением о домене (`TRUSTED_DOMAINS`).
- **Новости** (`NewsPost`) — CRUD в `/admin/news` (root), публичный `/news`.
- **Галерея** — `GalleryPhoto` (внешние URL) + `/api/gallery/<category>` проксирует сервис Яндекс-диска на `adp.wngs.by`.
- **Песенник** (`Song`) — свой аудиоплеер, тексты; `/track/<id>`.
- **Волонтёры** (`Volunteer`) — справочник, клиентский рендер через `/api/volunteers`.
- **S3-менеджер** в админке (root): list/upload/delete/rename/create-folder.
- **Рассылки** — `/admin/broadcast` (**сломан**, см. §6) + `/admin/send-message/<id>`.

---

## 4. Карта страниц

### 4.1 Публичные
| URL | Шаблон | Примечание |
|---|---|---|
| `/` | `index.html` | Лендинг, FAQ (кэш 3 с) |
| `/about`, `/archive` | audio | Аудио-сообщения |
| `/songs`, `/track/<id>` | песенник | кэш 60 с |
| `/gallery`, `/photo/<cat>/<name>` | галерея | **клиентский рендер** `/api/gallery/photos` |
| `/volunteers`, `/volunteer/<id>` | справочник | **клиентский рендер** `/api/volunteers` |
| `/volunteer-school` | Школа волонтёра | кнопки заданий |
| `/news`, `/news/<id>` | новости | |
| `/docs`, `/docs/*`, `/helpcenter/*`, `/help/` | документы/справка | |
| `/sitemap`, `/credits`, `/offline` | служебные | |
| `/status-board` | статус-борд | **полностью клиентский** (`/health/detailed`) |
| `/s/<token>`, `/share/shift-export/<token>` | шорт-линки | |
| `/health*`, ошибки 404/410/451/503 | мониторинг | |

### 4.2 Аутентификация (`auth.py`)
`/register`, `/login`, `/logout`, `/verify-email/<id>`, `/resend-verification/<id>`, `/forgot-password`, `/reset-password/<token>`, `/change-password`, `/telegram-callback`; JSON: `/api/link-telegram`, `/api/unlink-telegram`, `/api/telegram/widget-auth`.

### 4.3 Пользовательские
`/profile`, `/profile/login-history`, `/anketa`, `/second-anketa`, `/third-anketa`, `/fourth-anketa`, `/task/1..4`, `/task5`, `/support*`, `/approved-users`.

### 4.4 Админка
`/admin` (дашборд), `/admin/users`, `/admin/user/<id>`, `/admin/anketas`, `/admin/anketa/<id>`, `/admin/logs` (root), `/admin/server`, `/admin/support*`, `/admin/send-message/<id>`, `/admin/broadcast` (root), `/admin/songs` (root), `/admin/invitations` (root), `/admin/s3` (root), `/avolunteers*`, `/admin/task5*`, `/admin/shifts*`, `/admin/news*` (root), `/admin/gallery`, `/admin/short-links`, `/approved-users`.

---

## 5. Существующий API (JSON)

Формат ответа — единый `{"success": bool, "message": ...}` + HTTP-код.

**Единый клиент:** `static/js/api.js` (ES-модуль, подключён в `base.html`, глобально `window.WingsAPI`) — `apiGet/apiPost/apiPut/apiDelete`, CSRF из мета-тега (`X-CSRFToken`), `getCSRFToken()`, `showToast()`, `getCurrentUser()`, `logout()`. Cookie-сессии, Bearer не используется.

### Публичные
`GET /health`, `/health/detailed|readiness|liveness`, `/api/status/system-info`, `POST /api/status/authenticate`, `GET /api/gallery/photos`, `/api/gallery/<category>`, `/api/volunteers`, `/api/volunteer/<id>`, `POST /api/wngs/create-session` (внешний JWT → автологин), `GET /api/get-token` (JWT HS256, 24 ч).

### Авторизация (новые, этап API)
`GET /api/auth/me` → `{success, user}` (401, если не вошёл);
`POST /api/auth/login` `{username, password[, remember]}` → 200 `{user}`, 400 (пустые поля), 401 (неверные данные), 403 (удалён/забанен/неподтверждён email → `needs_verification`);
`POST /api/auth/logout` → `{success}`.
Серверные `/login`, `/register`, `/logout` оставлены — API добавлен параллельно.

### Пользовательские (login)
`/api/user/profile`, `/api/user/login-history`, `/api/user/anketa-data`, `/api/user/profile-data`, `/api/user/avatars`, `POST /api/user/set-avatar`, `/api/user/verification-status`, `POST /api/feedback`, `POST /api/verify-volunteer`.

### Тикеты (новые, этап API; серверные `/support/*` оставлены)
`GET /api/tickets` → список, `POST /api/tickets` `{subject, message}` → 201, `GET /api/tickets/<id>` → с сообщениями (403 чужой), `POST /api/tickets/<id>/messages` `{message}` → 201 (409 — тикет закрыт).
Админка: `GET /api/admin/tickets[?status=]`, `GET /api/admin/tickets/<id>`, `POST .../messages` `{message}`, `POST .../status` `{status}` (400 при неверном статусе). Для `/api/admin/*` хуки `admin.py` отдают JSON 401/403 вместо HTML-редиректа.

### Анкеты
`POST /api/generate-{,second-,third-,fourth-}anketa-token` → `{anketa_url}`;
`POST /api/{custom,second,third,fourth}-anketa?token=...` → `{success, redirect}`;
`POST /api/upload-second-anketa-file` → S3 URL.

### Тест
`POST /api/task5/{start,submit,expire}`.

### Админские
Оценки: `/api/admin/update-{main,second,third,fourth}-anketa-ball`;
пользователи: `/api/admin/{verify,unverify}-user-profile`, `freeze/unfreeze-user-account`, `update-user`, `soft-delete-user`, `restore-user`, `block-user`, `unblock-user`, `update-user-rating`, `/api/admin/users/filter`, `/api/admin/search-users`;
анкеты: `/api/admin/reset-anketa`, `delete-anketa`, `update-anketa-status`, `/api/admin/anketas/filter`;
смены: `/api/shifts/<n>/participants[/<id>]`, `/api/admin/shifts/<n>/users|remove-user|generate-link`, `/api/approved-users[/<id>]`, `.../add-to-shift`, `.../remove-from-shift`, preliminary-*;
галерея: `/admin/api/gallery/photos` (CRUD), `clear-cache`;
S3: `/api/admin/s3/{list,upload,delete,rename,create-folder}`;
прочее: `/api/admin/songs*`, `/api/admin/invitations*`, `/api/admin/short-links*`, `/api/admin/news/<id>` (DELETE), `/api/admin/recent-activities`, `users-same-ip`, `same-ip-addresses`, `check-telegram-bot`, `send-password-reset`, `clear-cache`, `cache-stats`.

---

## 6. Известные баги и проблемы

### Критичные
1. **`new_ui.py` сломан полностью**: `before_request` перехватывает всё под `/new`, требует логин и рендерит **несуществующий** шаблон `new_ui/dashboard.html` (реальные лежат в `news/new_ui/` и сами битые: `url_for('custom_anketa')` — такого endpoint нет) → 500.
2. **`abort` не импортирован в `app.py`**, но вызывается в 4 местах (`/admin/shifts/<int>`, `/export`, `/s/<token>`, `/s/<token>/verify`) → `NameError` вместо 404.
3. **`/admin/broadcast` нерабочий**: импорт `users` из `sqlalchemy.testing.suite.test_reflection` + нет `validate_on_submit()`.
4. **RQ-очереди рассинхронизированы**: `task_queue.py` → `wings_tasks`, `worker.py` → `email_tasks`, `run_worker.py` → `default`; в pm2 воркеры не прописаны → часть задач не выполняется.
5. **Нет `MAX_CONTENT_LENGTH`** при наличии handler 413.
6. **Секреты захардкожены** в `ecosystem*.config.js`, `passenger_wsgi.py` и `.env` в репозитории; `STATUS_BOARD_PASSWORD` фолбэком = `admin123`.
7. **`/debug/session` публичный** — дамп сессии без авторизации.
8. **`/api/status/authenticate`** — фолбэк пароля `admin123`.

### Высокие (безопасность)
9. Нет rate-limit на `/login`, `/register`, `/forgot-password`, `/resend-verification` (и он in-memory → не работает с 4 воркерами).
10. **Telegram Login Widget: криптоподпись `hash` не валидируется** (в `telegram_widget_auth`).
11. Срок действия кода подтверждения email не проверяется (`verification_code_sent_at` не используется), хотя в письме заявлено «24 часа».
12. `geo_blocker.py` не подключён; гео-запрос к `ip-api.com` синхронный в `before_request` на **каждый** запрос.
13. Рассинхрон гео-списков: `BY/RU/LV` (app.py) vs `RU/BY` (geo_blocker.py).
14. Нет CSP/security-headers; `X-Forwarded-For` доверяется без прокси-валидации.

### Средние
15. `/api/admin/approved-users/<id>/remove-from-shift` читает `user_id` **из тела**, игнорируя URL.
16. `get_anketa_dates()` возвращает множества `{...}`, а не строки.
17. Дубль `cache.init_app` (строки 65–66), дубль SQL-запроса в `login`.
18. Маршруты оценки/заморозки проверяют роль инлайном, а не `admin_required`.
19. Роль/статусы — строки, а не Enum; `response_data` — JSON в Text (сложные фильтры через `JSON_CONTAINS`).
20. `admin.py:15` подозрительный импорт `sqlalchemy.testing...`.

### Дизайн/фронтенд
21. **Bootstrap не подключён в `base.html`**, но десятки шаблонов используют его классы и `new bootstrap.Modal()` → `ReferenceError`, нестилизованный текст (админка, support, songs, helpcenter, profile).
22. 4 конфликтующие палитры: оранжевый неоморф (актуальный), фиолетовый `custom.css`, индиговый `news/new_ui`, тёмно-синий `status_board`.
23. **`static/js/api.js` не подключён ни разу** — `API_BASE='https://api.wngs.by'`, Bearer-токены; каждая страница пишет свой `fetch` + свой `getCSRFToken()`.
24. `toast.js`, `main.js`, `telegram.js`, `sw-gallery.js`, `neuromorphic.css`, `tailwind.css`, `custom.css` — сироты (не подключаются).
25. Нет `manifest.json` → PWA-установка не работает (`install_app.html` недостижим).
26. **32 битых/неиспользуемых шаблона** + указания на несуществующие `errors/403.html`, `errors/413.html`, `errors/retry_page.html`, `admin/base.html`.
27. `{% block styles %}` в `documents/base_document.html` не существует в `base.html` → стили документов теряются.
28. Font Awesome не подключён, но используется в легаси-шаблонах → иконки невидимы.

### Исправлено (этап 1 — критичные баги и безопасность)

**Критичные (№1–8 выше):**
- **№2** — `abort` импортирован в `app.py` (4 места больше не падают с `NameError` → отдают 404).
- **№3** — `admin.py: broadcast_message` переписан: убран импорт из `sqlalchemy.testing...`, добавлен `validate_on_submit()`, фильтрация по `target_group`, реальный `User.query`, flash/redirect.
- **№4** — очереди RQ приведены к `wings_tasks` в `worker.py` и `run_worker.py`; в `ecosystem.config.js` добавлен процесс `newwngs-worker`.
- **№5** — в `config.py` добавлен `MAX_CONTENT_LENGTH` (16 МБ, настраивается `MAX_CONTENT_LENGTH_MB`).
- **№7** — `/debug/session` закрыт: `@login_required` + 403 для не-админов.
- **№8** — у `/api/status/authenticate` убран фолбэк пароля `admin123` (503, если не настроен).
- **№1 (частично)** — `new_ui.py` оставлен заглушкой (редирект на `/new/` + `login_required`): безусловный рендер несуществующего шаблона убран, 500 на всё под `/new/` устранён. Полное восстановление «нового дизайна» — отдельный этап.
- Обработчик `@app.errorhandler(500)` включён обратно.
- Созданы отсутствующие шаблоны: `templates/errors/403.html`, `413.html`, `retry_page.html`; в `templates/admin/task5_results.html` исправлено `extends "admin/base.html"` → `extends "base.html"`.

**Безопасность (№9–14):**
- **№9** — `decorators.rate_limit` переписан: скользящее окно в Redis (общее для 4 gunicorn-воркеров) с откатом на in-memory при недоступности, `Retry-After`, лог Redis-ошибки один раз на процесс. На формах `/login`, `/register`, `/forgot-password` — `count_get=False` (лимит тратится только на POST, GET-просмотр страницы не блокируется).
- **№10** — `auth._verify_telegram_widget_hash()`: HMAC-SHA256-подпись Telegram Login Widget + проверка `auth_date` (≤24 ч).
- **№11** — срок действия кода подтверждения email (24 ч) теперь реально проверяется; rate-limit добавлен и на `/resend-verification`.
- **№12** — `geo`-проверка переведена в fail-open при недоступности GeoIP; `get_country_code` кэширует неизвестный результат (`__UNKNOWN__`, раньше кэш `None` не срабатывал), таймауты/комментарии приведены в соответствие.
- **№14** — добавлен `after_request set_security_headers` (X-Frame-Options, X-Content-Type-Options, Referrer-Policy, X-Permitted-Cross-Domain-Policies).

**Прочее:**
- **№15** — `api_remove_from_shift`: `user_id` берётся из URL, `shift_number` валидируется как int.
- **№16** — `get_anketa_dates()`: множества `{...}` → строки, добавлены `five_*`/`six_*`.
- **№17** — убран двойной `cache.init_app`; `cache_config` настраивается через `CACHE_TYPE`.
- **№20** — импорт `sqlalchemy.testing...` удалён.
- **№26** — созданы `errors/403.html`, `errors/413.html`, `errors/retry_page.html` (см. выше).
- `log_collector.py`: `from utils import ...` → `from logger import ...` (логгер падал на каждом запросе) + try/except.
- `config.py`: `load_dotenv()` до чтения env; `SQLALCHEMY_DATABASE_URI` переопределяемый через env (`SQLALCHEMY_DATABASE_URI`/`DATABASE_URL`); пул-опции SQLAlchemy применяются только для MySQL (на sqlite падали); `SESSION_TYPE`/`CACHE_TYPE` настраиваются env.
- `app.py`: UTF-8 reconfigure stdout/stderr (на Windows cp1251 `print()` с эмодзи из `database.py` ронял процесс).
- `admin.py:15` — см. №20.

**Этап 2 — API-слой (начат):**
- `static/js/api.js` переписан: был настроен на внешний `https://api.wngs.by` с Bearer-токенами и не подключался — теперь same-origin клиент для Flask `/api/*` (cookie-сессии, CSRF из мета-тега), подключён в `base.html` как ES-модуль, глобально `window.WingsAPI`; унифицированы `getCSRFToken()`/`showToast()`.
- Новые JSON-эндпоинты: `/api/auth/{me,login,logout}`, `/api/tickets*` (пользователь), `/api/admin/tickets*` (админка). Серверные маршруты оставлены — переход инкрементальный.
- `admin.py`: для `/api/*` хуки доступа отдают JSON 401/403 вместо HTML-редиректа.
- `email_sender.absolute_url()`: фоновые (thread) уведомления больше не падают с «Unable to build URLs outside an active request» — путь строится через `url_map`, база — `SITE_BASE_URL` (env, по умолчанию `https://wngs.by`).

**Локальная разработка:** создан `run_local.py` (sqlite + filesystem-сессии + simple-кэш, без Redis/MySQL) и `.gitignore`.

---

## 7. Мёртвый код (кандидаты на удаление/переписывание)

- `new_ui.py` + `templates/news/new_ui/*` — незавершённый «новый дизайн» (прототип, см. баг №1).
- `templates/profile.html`, `anketa.html` (Яндекс.Форма), `custom_anketa_air.html`, `anketas.html`, `tasks.html`, `admin_login.html`, `admin/base_admin.html`, `partials/navigation.html`, `install_app.html` и др. (список в §6.26).
- `geo_blocker.py`, `redis_tokens.py`, `session_manager.Session`-модель, `BlockedIP` — не задействованы в рантайме.
- `telegram.js` (Mini App → `/api/telegram/auth`, роута нет), `/telegram-widget` (заглушка).
- `tasks.py` (RQ-обёртки) vs `async_tasks.py` (потоки) — дублирование.

---

## 8. Направления работы (план на предстоящие правки)

### 8.1 Перевод логики на API (серверный рендер → JSON + JS)
Сейчас гибрид: страницы рендерятся на сервере, но отправка данных уже часто через `fetch`. Цель — единый REST-слой.

**Приоритет 1 — пользовательская часть:**
- `GET/POST /api/profile` (данные + настройки), вместо серверного `profile_new.html`-контекста.
- Авторизация полностью на API: ✅ `/login`, `/logout`, `/me` готовы; остаются `register`, `verify-email`, `forgot-password`, `reset-password`, `change-password`.
- Тикеты: ✅ `GET/POST /api/tickets`, `GET /api/tickets/<id>`, `POST /api/tickets/<id>/messages` + админские `/api/admin/tickets*` готовы.
- Анкеты: уже API, но переход на чистый SPA-подобный рендер формы (убрать серверные проверки-редиректы в `errors/*.html` → JSON-коды `anketa_not_available` и т.п.).

**Приоритет 2 — админка:** почти все данные уже отдаются JSON (`/api/admin/*`), осталось убрать серверный рендер списков.

**Приоритет 3 — публичные страницы:** новости, галерея, волонтёры, песни → JSON + клиентский рендер.

**Единый API-клиент:** ✅ `static/js/api.js` переписан и подключён в `base.html` (same-origin, cookie-сессии + CSRF, `window.WingsAPI`), `getCSRFToken()`/`showToast()` вынесены туда. Старые локальные копии в шаблонах можно постепенно заменять на `WingsAPI.*`.

**Соглашения по ответам (введено):** неаутентифицированный доступ к `/api/*` → JSON `401 {"success":false,"message":"Требуется вход."}` (а не редирект на `/login`); не-админ на `/api/admin/*` → JSON `403`; удалённый аккаунт на API → JSON `403`. Страницы по-прежнему получают редирект/HTML.

### 8.2 Исправление багов (§6) — ✅ этап 1 выполнен: критичные 1–8 и безопасность 9–14 отработаны (см. «Исправлено» в §6), остаются средние 15–20 и дизайн 21–28.

### 8.3 Дизайн
- Привести `base.html` к единой системе (Tailwind + неоморф — актуальная линия), убрать 3 конкурирующие палитры.
- Решить вопрос Bootstrap: либо подключить, либо переписать легаси-шаблоны (support, songs, helpcenter, админка).
- `base_document.html` — добавить блок `styles` в `base.html`.
- Иконки: оставить Iconify, переписать FA-использования.
- Мёртвые CSS/JS — удалить или подключить осознанно.

### 8.4 Новый функционал (идеи на основе сути сайта)
1. **Кабинет кандидата**: прогресс-бар 5 заданий, дедлайны, уведомления о новых статусах (push/email/Telegram), «что делать дальше».
2. **Уведомления в реальном времени** — WebSocket/SSE для статусов анкет и тикетов.
3. **Этапы отбора в админке**: канбан `sent → under_review → stage*_passed → approved/rejected`, bulk-действия, массовая оценка.
4. **Расписание смен**: календарь смен для волонтёров (кто, где, какая смена), автозачисление по желаемым сменам + резерв.
5. **Коммуникация**: общий чат/анонсы смены, рассылка по смене (сейчас только email/Telegram вручную).
6. **Рейтинг и бейджи волонтёров**: публичный профиль с `admin_rating`, достижениями (задания, смены), лидерборд.
7. **Запись на смену самим пользователем** (сейчас только админ добавляет): заявка → подтверждение.
8. **Push-уведомления PWA** + недостающий `manifest.json`.
9. **Экспорт отчётов**: CSV/XLSX участников смен, статистика набора (воронка: регистрации → анкеты → тест → отбор → смена).
10. **Антифрод анкет**: дедупликация по IP/устройству (уже есть `users-same-ip` — сделать алертами).
11. **2FA / подтверждение входа** по email для админов.
12. **API-документация** (Swagger) при переходе на API-архитектуру.

---

## 9. Запуск локально

```bash
# вариант 1: полный стек (нужны MySQL + Redis)
pip install -r requirements.txt rq python-dotenv Flask-Session gunicorn
# заполнить .env (см. §1 и config.py: обязательны SECRET_KEY, JWT_SECRET_KEY,
# TELEGRAM_BOT_TOKEN, MAIL_PASSWORD, STATUS_BOARD_PASSWORD, MYSQL_*)
flask seed-questions   # наполнить банк вопросов теста
python app.py          # http://localhost:6060

# вариант 2: без Redis/MySQL (для проверки правок)
.venv\Scripts\python.exe run_local.py   # sqlite:///local_dev.db,
                                        # filesystem-сессии, simple-кэш
```
Прод: pm2 → `gunicorn -w 4 -b 127.0.0.1:6060 app:app`.

⚠️ **Не запускать `migrate_tables.py`** — он делает `drop_all()` и уничтожает данные.
