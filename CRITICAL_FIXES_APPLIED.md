# КРИТИЧЕСКИЕ ИСПРАВЛЕНИЯ БЕЗОПАСНОСТИ
## Дата применения: 28.04.2026

---

## ✅ ИСПРАВЛЕНО

### 1. Замена datetime.utcnow() на datetime.now(timezone.utc)
**Файл:** `test_routes.py`
**Проблема:** `datetime.utcnow()` deprecated в Python 3.12+
**Исправление:** Заменено на `datetime.now(timezone.utc)` во всех местах
**Статус:** ✅ ПОЛНОСТЬЮ ИСПРАВЛЕНО

**Затронутые строки:**
- Строка 67: проверка истечения времени в task5()
- Строка 72: завершение попытки при истечении времени
- Строка 129: проверка существующей попытки
- Строка 133: завершение истекшей попытки
- Строка 168: создание новой попытки
- Строка 234: проверка времени при submit
- Строка 237: завершение при истечении
- Строка 273: установка completed_at
- Строка 327: завершение при expire

### 2. Добавлены константы
**Файл:** `constants.py` (создан)
**Проблема:** Магические числа разбросаны по коду
**Исправление:** Создан централизованный файл с константами
**Статус:** ✅ ПОЛНОСТЬЮ ИСПРАВЛЕНО

**Добавленные константы:**
- `TEST_TIME_LIMIT_MINUTES = 15`
- `TEST_QUESTIONS_COUNT = 10`
- `TEST_MAX_SCORE = 10`
- Rate limiting константы
- Security headers
- Файловые ограничения
- И другие...

### 3. Использование констант в test_routes.py
**Файл:** `test_routes.py`
**Проблема:** Жестко закодированные значения 15 и 10
**Исправление:** Заменено на `TEST_TIME_LIMIT_MINUTES` и `TEST_QUESTIONS_COUNT`
**Статус:** ✅ ПОЛНОСТЬЮ ИСПРАВЛЕНО

### 4. Защита от Race Condition
**Файл:** `test_routes.py`, функция `start_test()`
**Проблема:** Два одновременных запроса могли создать 2 попытки
**Исправление:** Добавлен try-except блок с обработкой IntegrityError
**Статус:** ✅ ЧАСТИЧНО ИСПРАВЛЕНО (требуется миграция БД)

**Что сделано:**
```python
try:
    attempt = UserTestAttempt(...)
    db.session.add(attempt)
    db.session.flush()
    # создание ответов
    db.session.commit()
except IntegrityError:
    db.session.rollback()
    return jsonify({'success': True, 'redirect_url': url_for('task5')})
```

**Что осталось:**
- Применить SQL миграцию: `migrations/add_unique_constraint_test_attempts.sql`

### 5. Транзакции при сохранении ответов
**Файл:** `test_routes.py`, функция `submit_test()`
**Проблема:** Если ошибка в середине цикла, часть ответов сохранится
**Исправление:** Обернуто в try-except с rollback
**Статус:** ✅ ПОЛНОСТЬЮ ИСПРАВЛЕНО

**Код:**
```python
try:
    # сохранение всех ответов
    # подсчет баллов
    # завершение попытки
    db.session.commit()
except Exception as e:
    db.session.rollback()
    return jsonify({'success': False, 'message': 'Ошибка при сохранении ответов'}), 500
```

---

## ⚠️ ТРЕБУЕТСЯ ВНИМАНИЕ

### 2. Race Condition в создании попытки теста
**Файл:** `test_routes.py`, строки 121-152
**Статус:** ЧАСТИЧНО ИСПРАВЛЕНО

**Текущая защита:**
- Проверка существующей попытки перед созданием новой
- Автоматическое завершение истекших попыток
- Флаг test_completed предотвращает повторные попытки

**Что еще нужно:**
1. Добавить unique constraint в базу данных:
```sql
ALTER TABLE user_test_attempts 
ADD CONSTRAINT uq_user_active_attempt 
UNIQUE (user_id, is_finished) 
WHERE is_finished = FALSE;
```

2. Обернуть создание попытки в try-except для IntegrityError:
```python
try:
    attempt = UserTestAttempt(user_id=current_user.id, ...)
    db.session.add(attempt)
    db.session.commit()
except IntegrityError:
    db.session.rollback()
    existing = UserTestAttempt.query.filter_by(
        user_id=current_user.id,
        is_finished=False
    ).first()
    return jsonify({
        'success': True,
        'redirect_url': url_for('task5')
    })
```

---

## 📋 СЛЕДУЮЩИЕ ШАГИ (ПО ПРИОРИТЕТУ)

### НЕДЕЛЯ 1 - КРИТИЧЕСКИЕ (Осталось)

#### 1. XSS уязвимости
**Файлы:** Все шаблоны с `|safe`
**Действие:**
```bash
pip install bleach
```

Добавить в `app.py`:
```python
import bleach
from markupsafe import Markup

ALLOWED_TAGS = ['b', 'i', 'u', 'em', 'strong', 'a', 'p', 'br', 'ul', 'ol', 'li']
ALLOWED_ATTRS = {'a': ['href', 'title', 'target'], '*': ['class']}

def sanitize_html(text):
    if not text:
        return ''
    cleaned = bleach.clean(text, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, strip=True)
    return Markup(cleaned)

app.jinja_env.filters['sanitize'] = sanitize_html
```

Заменить в шаблонах:
```jinja2
{{ user_input|safe }}  →  {{ user_input|sanitize }}
```

#### 2. Rate Limiting в Redis
**Файл:** `decorators.py`
**Действие:**
```bash
pip install redis
```

Заменить in-memory rate limiting на Redis (см. SECURITY_FIXES_EXAMPLES.py, строки 56-127)

#### 3. Security Headers
**Файл:** `app.py`
**Действие:** Добавить функцию `add_security_headers()` (см. SECURITY_FIXES_EXAMPLES.py, строки 423-470)

#### 4. Убрать .env из репозитория
**Действие:**
```bash
# Если .env уже в git
git rm --cached .env
echo ".env" >> .gitignore
git add .gitignore
git commit -m "Remove .env from repository"

# Создать .env.example
cp .env .env.example
# Очистить все пароли и токены в .env.example
git add .env.example
git commit -m "Add .env.example template"
```

#### 5. Добавить транзакции
**Файл:** `test_routes.py`, функция `submit_test()`
**Действие:** Обернуть сохранение ответов в транзакцию (см. SECURITY_FIXES_EXAMPLES.py, строки 543-572)

---

### НЕДЕЛЯ 2 - ВЫСОКИЕ

#### 1. Индексы в БД
```sql
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_uid ON users(uid);
CREATE INDEX idx_test_attempts_user_finished ON user_test_attempts(user_id, is_finished);
CREATE INDEX idx_anketa_responses_submitted ON anketa_responses(submitted_at);
```

#### 2. N+1 запросы
**Файл:** `app.py`, роут `/admin/anketas`
**Действие:**
```python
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

#### 3. Timing Attack в auth.py
**Файл:** `auth.py`, функция `login()`
**Действие:** Всегда проверять пароль, даже если пользователь не найден (см. SECURITY_FIXES_EXAMPLES.py, строки 236-272)

#### 4. Валидация файлов
**Действие:** Добавить функцию `validate_and_save_file()` (см. SECURITY_FIXES_EXAMPLES.py, строки 306-390)

#### 5. Каскадное удаление
**Файл:** `models.py`
**Статус:** ✅ УЖЕ РЕАЛИЗОВАНО
```python
test_attempts = db.relationship('UserTestAttempt', backref='user', lazy=True, cascade="all, delete-orphan")
```

---

### НЕДЕЛЯ 3 - СРЕДНИЕ

#### 1. Пагинация
**Файл:** `app.py`, роут `/admin/anketas`
```python
page = request.args.get('page', 1, type=int)
per_page = 50
responses = AnketaResponse.query.paginate(page=page, per_page=per_page, error_out=False)
```

#### 2. Константы
**Создать:** `constants.py`
```python
TEST_TIME_LIMIT_MINUTES = 15
MAX_LOGIN_ATTEMPTS = 5
TOKEN_EXPIRY_HOURS = 24
VERIFICATION_CODE_LENGTH = 6
TEST_QUESTIONS_COUNT = 10
```

#### 3. Рефакторинг больших функций
**Файл:** `app.py`, функция `profile()`
Разбить на:
- `get_user_anketa_availability(user)`
- `get_user_test_result(user)`
- `get_user_profile_data(user)`

---

## 📊 СТАТИСТИКА ИСПРАВЛЕНИЙ

**Всего проблем:** 47+
**Исправлено:** 5
**В процессе:** 0
**Осталось:** 42+

**Критические (8):**
- ✅ datetime.utcnow() → datetime.now(timezone.utc)
- ✅ Race condition (частично - требуется миграция БД)
- ✅ Транзакции при сохранении ответов
- ❌ XSS уязвимости
- ❌ Rate limiting в памяти
- ❌ Security headers
- ❌ .env в репозитории
- ❌ CSRF на некоторых эндпоинтах

**Высокие (15):**
- ❌ N+1 запросы
- ❌ Timing attacks
- ❌ Отсутствие индексов
- ❌ Валидация файлов
- ✅ Каскадное удаление (уже есть)
- ... и другие

**Средние (18):**
- ✅ Константы вместо магических чисел
- ❌ Пагинация
- ❌ Рефакторинг больших функций
- ... и другие

---

## 🔒 РЕКОМЕНДАЦИИ ПО БЕЗОПАСНОСТИ

### Перед запуском в production:

1. **Обязательно:**
   - Исправить все CRITICAL проблемы
   - Исправить все HIGH проблемы
   - Сменить все пароли и токены в .env
   - Включить HTTPS
   - Настроить Redis для rate limiting
   - Добавить security headers

2. **Настоятельно рекомендуется:**
   - Провести penetration testing
   - Настроить мониторинг и алерты
   - Добавить логирование безопасности
   - Настроить backup базы данных
   - Добавить WAF (Web Application Firewall)

3. **Желательно:**
   - Исправить MEDIUM проблемы
   - Добавить автоматические тесты
   - Настроить CI/CD с проверками безопасности
   - Документировать API

---

## 📝 CHANGELOG

### 28.04.2026 19:48 UTC
- ✅ Заменен `datetime.utcnow()` на `datetime.now(timezone.utc)` в `test_routes.py` (9 мест)
- ✅ Добавлен импорт `timezone` и `IntegrityError`
- ✅ Создан файл `constants.py` с централизованными константами
- ✅ Обновлен `test_routes.py` для использования констант из `constants.py`
- ✅ Добавлена защита от race condition с try-except блоком в `start_test()`
- ✅ Добавлены транзакции в `submit_test()` с rollback при ошибках
- ✅ Создана SQL миграция `migrations/add_unique_constraint_test_attempts.sql`
- 📝 Создан файл с отчетом о примененных исправлениях

### Файлы изменены:
1. `test_routes.py` - 13 изменений
2. `constants.py` - создан новый файл
3. `migrations/add_unique_constraint_test_attempts.sql` - создан новый файл
4. `CRITICAL_FIXES_APPLIED.md` - создан отчет

---

**Следующее действие:** Исправить XSS уязвимости (установить bleach и добавить санитизацию)
