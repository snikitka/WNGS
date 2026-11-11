# РУКОВОДСТВО ПО ПРИМЕНЕНИЮ ИСПРАВЛЕНИЙ БЕЗОПАСНОСТИ
## Дата: 28.04.2026
## Версия: 1.0

---

## 🎯 ЦЕЛЬ

Это пошаговое руководство для применения всех критических и высоких исправлений безопасности, выявленных в аудите.

---

## ✅ УЖЕ ПРИМЕНЕНО

1. ✅ Замена `datetime.utcnow()` на `datetime.now(timezone.utc)`
2. ✅ Добавлены константы в `constants.py`
3. ✅ Защита от race condition в коде (требуется миграция БД)
4. ✅ Транзакции при сохранении ответов теста

---

## 🔴 КРИТИЧЕСКИЕ ИСПРАВЛЕНИЯ (ПРИМЕНИТЬ НЕМЕДЛЕННО)

### ШАГ 1: Применить миграцию БД для race condition

**Время:** 5 минут  
**Риск:** Низкий (только добавление триггеров)

```bash
# 1. Сделать backup базы данных
mysqldump -u bnteamby_wings_host -p bnteamby_wings > backup_$(date +%Y%m%d_%H%M%S).sql

# 2. Применить миграцию
mysql -u bnteamby_wings_host -p bnteamby_wings < migrations/add_unique_constraint_test_attempts.sql

# 3. Проверить, что триггеры созданы
mysql -u bnteamby_wings_host -p bnteamby_wings -e "SHOW TRIGGERS LIKE 'user_test_attempts';"

# 4. Проверить таблицу active_test_attempts
mysql -u bnteamby_wings_host -p bnteamby_wings -e "SELECT COUNT(*) FROM active_test_attempts;"
```

**Проверка:**
```python
# Попробовать создать две попытки одновременно - должна быть ошибка
```

---

### ШАГ 2: Исправить XSS уязвимости

**Время:** 30 минут  
**Риск:** Средний (может сломать отображение HTML)

#### 2.1. Установить bleach

```bash
pip install bleach==6.1.0
pip freeze > requirements.txt
```

#### 2.2. Добавить санитизацию в app.py

Добавить после импортов:

```python
import bleach
from markupsafe import Markup
from constants import ALLOWED_HTML_TAGS, ALLOWED_HTML_ATTRS, ALLOWED_PROTOCOLS

def sanitize_html(text):
    """Санитизирует HTML, удаляя опасные теги и атрибуты"""
    if not text:
        return ''
    
    cleaned = bleach.clean(
        text,
        tags=ALLOWED_HTML_TAGS,
        attributes=ALLOWED_HTML_ATTRS,
        protocols=ALLOWED_PROTOCOLS,
        strip=True
    )
    
    # Дополнительно экранируем JavaScript события
    cleaned = bleach.linkify(cleaned, parse_email=True)
    
    return Markup(cleaned)

# Регистрируем фильтр
app.jinja_env.filters['sanitize'] = sanitize_html
```

#### 2.3. Найти все использования |safe в шаблонах

```bash
grep -r "|safe" templates/
```

#### 2.4. Заменить |safe на |sanitize

**Файлы для проверки:**
- `templates/profile_new.html`
- `templates/admin/anketa_detail.html`
- `templates/admin/anketas.html`
- Все остальные шаблоны с `|safe`

**Замена:**
```jinja2
# БЫЛО:
{{ user_input|safe }}

# СТАЛО:
{{ user_input|sanitize }}
```

**Проверка:**
```python
# Попробовать ввести <script>alert('XSS')</script> в поле анкеты
# Должно отобразиться как текст, а не выполниться
```

---

### ШАГ 3: Добавить Security Headers

**Время:** 10 минут  
**Риск:** Низкий

Добавить в `app.py` после создания app:

```python
from constants import SECURITY_HEADERS, CSP_DIRECTIVES

@app.after_request
def set_security_headers(response):
    """Добавляет заголовки безопасности ко всем ответам"""
    
    # Базовые заголовки
    for header, value in SECURITY_HEADERS.items():
        response.headers[header] = value
    
    # HTTPS only (только в production)
    if not app.debug:
        response.headers['Strict-Transport-Security'] = (
            'max-age=31536000; includeSubDomains; preload'
        )
    
    # Content Security Policy
    csp_string = '; '.join([
        f"{key} {' '.join(values)}"
        for key, values in CSP_DIRECTIVES.items()
    ])
    response.headers['Content-Security-Policy'] = csp_string
    
    return response
```

**Проверка:**
```bash
curl -I https://wngs.by | grep -E "X-Content-Type|X-Frame|X-XSS|Content-Security"
```

---

### ШАГ 4: Переместить rate limiting в Redis

**Время:** 45 минут  
**Риск:** Средний (требует Redis)

#### 4.1. Установить Redis

```bash
# Ubuntu/Debian
sudo apt-get install redis-server
sudo systemctl start redis
sudo systemctl enable redis

# Проверка
redis-cli ping
# Должно вернуть: PONG
```

#### 4.2. Установить Python библиотеку

```bash
pip install redis==5.0.1
pip freeze > requirements.txt
```

#### 4.3. Заменить decorators.py

Заменить содержимое `decorators.py` на код из `SECURITY_FIXES_EXAMPLES.py` (строки 56-127)

#### 4.4. Обновить .env

```bash
# Добавить в .env
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
```

#### 4.5. Протестировать

```python
# Попробовать сделать 6 запросов на /login за минуту
# 6-й должен вернуть 429 Too Many Requests
```

---

### ШАГ 5: Убрать .env из репозитория

**Время:** 5 минут  
**Риск:** Низкий

```bash
# 1. Создать .env.example
cp .env .env.example

# 2. Очистить все пароли и токены в .env.example
nano .env.example
# Заменить все значения на примеры:
# MAIL_PASSWORD=your_password_here
# SECRET_KEY=generate_with_python_secrets
# и т.д.

# 3. Удалить .env из git (если он там есть)
git rm --cached .env

# 4. Добавить в .gitignore
echo ".env" >> .gitignore

# 5. Закоммитить
git add .gitignore .env.example
git commit -m "Security: Remove .env from repository, add .env.example"

# 6. ВАЖНО: Сменить все пароли и токены в production .env
```

---

## 🟡 ВЫСОКИЕ ИСПРАВЛЕНИЯ (ПРИМЕНИТЬ В ТЕЧЕНИЕ НЕДЕЛИ)

### ШАГ 6: Добавить индексы в БД

**Время:** 10 минут  
**Риск:** Низкий (может занять время на больших таблицах)

```sql
-- Проверить существующие индексы
SHOW INDEX FROM users;
SHOW INDEX FROM user_test_attempts;
SHOW INDEX FROM anketa_responses;

-- Добавить недостающие индексы
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_uid ON users(uid);
CREATE INDEX IF NOT EXISTS idx_test_attempts_user_finished 
    ON user_test_attempts(user_id, is_finished);
CREATE INDEX IF NOT EXISTS idx_anketa_responses_submitted 
    ON anketa_responses(submitted_at);
CREATE INDEX IF NOT EXISTS idx_anketa_responses_user 
    ON anketa_responses(user_id);

-- Проверить, что индексы созданы
SHOW INDEX FROM users WHERE Key_name LIKE 'idx_%';
```

---

### ШАГ 7: Исправить N+1 запросы

**Время:** 20 минут  
**Риск:** Низкий

Найти в `app.py` роут `/admin/anketas` и заменить:

```python
# БЫЛО:
responses = AnketaResponse.query.order_by(
    AnketaResponse.submitted_at.desc()
).all()

# СТАЛО:
from sqlalchemy.orm import joinedload, selectinload

responses = AnketaResponse.query.options(
    joinedload(AnketaResponse.user).options(
        selectinload(User.test_attempts).options(
            joinedload(UserTestAttempt.answers)
        ),
        selectinload(User.second_anketa_responses),
        selectinload(User.third_anketa_responses),
        selectinload(User.fourth_anketa_responses)
    )
).order_by(AnketaResponse.submitted_at.desc()).all()
```

**Проверка:**
```python
# Включить логирование SQL запросов
import logging
logging.basicConfig()
logging.getLogger('sqlalchemy.engine').setLevel(logging.INFO)

# Открыть /admin/anketas
# Должно быть ~3-5 запросов вместо 100+
```

---

### ШАГ 8: Исправить Timing Attack в auth.py

**Время:** 15 минут  
**Риск:** Низкий

Найти в `auth.py` функцию `login()` и заменить логику проверки:

```python
# БЫЛО:
user = User.query.filter(...).first()
if not user:
    flash('Неверные учетные данные', 'danger')
    return redirect(url_for('login'))

if not check_password_hash(user.password_hash, password):
    flash('Неверные учетные данные', 'danger')
    return redirect(url_for('login'))

# СТАЛО:
user = User.query.filter(...).first()

# ВСЕГДА проверяем пароль, даже если пользователь не найден
if user:
    password_valid = check_password_hash(user.password_hash, password)
    user_exists = True
else:
    # Фиктивная проверка с тем же временем выполнения
    check_password_hash(
        '$2b$12$dummyhashfordummyhashfordummyhashfordummyhash',
        password
    )
    password_valid = False
    user_exists = False

# Проверяем результат
if user_exists and password_valid:
    # успешный вход
    pass
else:
    # Возвращаем общую ошибку
    flash('Неверные учетные данные', 'danger')
    return redirect(url_for('login'))
```

---

## 🟢 СРЕДНИЕ ИСПРАВЛЕНИЯ (ПРИМЕНИТЬ В ТЕЧЕНИЕ МЕСЯЦА)

### ШАГ 9: Добавить пагинацию

```python
# В app.py, роут /admin/anketas
from constants import ITEMS_PER_PAGE

page = request.args.get('page', 1, type=int)
pagination = AnketaResponse.query.options(...).paginate(
    page=page,
    per_page=ITEMS_PER_PAGE,
    error_out=False
)
responses = pagination.items

return render_template('admin/anketas.html',
                      responses=responses,
                      pagination=pagination)
```

---

## 📋 ЧЕКЛИСТ ПЕРЕД PRODUCTION

- [ ] Применена миграция БД для race condition
- [ ] Установлен и настроен bleach для XSS защиты
- [ ] Все |safe заменены на |sanitize в шаблонах
- [ ] Добавлены Security Headers
- [ ] Redis установлен и работает
- [ ] Rate limiting переведен на Redis
- [ ] .env удален из репозитория
- [ ] Созданы индексы в БД
- [ ] Исправлены N+1 запросы
- [ ] Исправлен timing attack в auth
- [ ] Все пароли и токены сменены
- [ ] Включен HTTPS
- [ ] Проведено тестирование всех исправлений
- [ ] Создан backup базы данных
- [ ] Настроен мониторинг

---

## 🧪 ТЕСТИРОВАНИЕ

### Тест 1: XSS защита
```python
# Попробовать ввести в анкету:
<script>alert('XSS')</script>
<img src=x onerror=alert('XSS')>
<a href="javascript:alert('XSS')">Click</a>

# Все должно отображаться как текст
```

### Тест 2: Rate Limiting
```bash
# Сделать 6 запросов подряд
for i in {1..6}; do
    curl -X POST http://localhost:5000/login \
         -d "username=test&password=test" \
         -w "\nStatus: %{http_code}\n"
done

# 6-й должен вернуть 429
```

### Тест 3: Race Condition
```python
import threading
import requests

def create_attempt():
    response = requests.post('http://localhost:5000/api/task5/start',
                           cookies={'session': 'your_session'})
    print(response.json())

# Запустить 5 потоков одновременно
threads = [threading.Thread(target=create_attempt) for _ in range(5)]
for t in threads:
    t.start()
for t in threads:
    t.join()

# Должна создаться только 1 попытка
```

### Тест 4: Security Headers
```bash
curl -I https://wngs.by

# Должны быть заголовки:
# X-Content-Type-Options: nosniff
# X-Frame-Options: DENY
# X-XSS-Protection: 1; mode=block
# Content-Security-Policy: ...
```

---

## 📞 ПОДДЕРЖКА

При возникновении проблем:
1. Проверить логи: `tail -f logs/app.log`
2. Проверить Redis: `redis-cli ping`
3. Проверить БД: `mysql -u user -p -e "SHOW PROCESSLIST;"`
4. Откатить изменения из backup

---

**Последнее обновление:** 28.04.2026 19:48 UTC
