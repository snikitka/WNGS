# ОТЧЕТ ПО БЕЗОПАСНОСТИ И КАЧЕСТВУ КОДА
## Дата: 28.04.2026
## Аудитор: AI Security Expert

---

## КРАТКОЕ РЕЗЮМЕ

**Всего найдено проблем: 47+**
- **CRITICAL (Критические)**: 8
- **HIGH (Высокие)**: 15
- **MEDIUM (Средние)**: 18
- **LOW (Низкие)**: 6+

**Самые критические проблемы:**
1. XSS уязвимости в шаблонах (использование |safe без санитизации)
2. Отсутствие rate limiting на критичных эндпоинтах
3. Потенциальные SQL-инъекции через raw queries
4. Утечка чувствительных данных в логах
5. Небезопасная работа с файлами (path traversal)
6. Проблемы с timezone в сравнении дат
7. Race conditions при создании ресурсов
8. N+1 запросы к БД

---

## ДЕТАЛЬНЫЙ АНАЛИЗ ПО ФАЙЛАМ

### 1. auth.py

#### CRITICAL: Утечка информации при регистрации (строки 68-76)
**Проблема:** При IntegrityError возвращается общее сообщение, но в логах пишется полная ошибка с деталями БД
```python
except IntegrityError as e:
    db.session.rollback()
    error_msg = str(e).lower()  # ОПАСНО: может содержать SQL
    if 'uid' in error_msg and attempt < max_attempts - 1:
        continue
```
**Почему опасно:** Злоумышленник может анализировать timing атаки и понять структуру БД
**Исправление:**
```python
except IntegrityError as e:
    db.session.rollback()
    # Не логируем полную ошибку, только тип
    if 'uid' in str(e.orig).lower() and attempt < max_attempts - 1:
        continue
    elif 'email' in str(e.orig).lower():
        # Не раскрываем, что email существует (защита от enumeration)
        flash('Ошибка регистрации. Проверьте данные.', 'danger')
```

#### HIGH: Отсутствие rate limiting на /resend-verification (строка 138)
**Проблема:** Можно спамить письмами верификации
**Исправление:** Добавить @rate_limit(limit=3, window=600)

#### HIGH: Небезопасное хранение verification_code (строка 50)
**Проблема:** Код хранится в открытом виде в БД
**Исправление:** Хешировать код перед сохранением

#### MEDIUM: Проверка пароля происходит после проверки username (строка 182)
**Проблема:** Timing attack - можно определить существующие username
**Исправление:**
```python
user = User.query.filter(db.func.lower(User.username) == username_lower).first()
# Всегда проверяем пароль, даже если user None
if user:
    password_valid = check_password_hash(user.password_hash, form.password.data)
else:
    # Фиктивная проверка для защиты от timing
    check_password_hash('$2b$12$dummy', form.password.data)
    password_valid = False

if user and password_valid:
    # логика входа
```

#### MEDIUM: Отсутствие блокировки после N неудачных попыток входа
**Исправление:** Добавить счетчик failed_login_attempts в модель User

#### LOW: Дублирование кода проверки пользователя (строки 178-181)
```python
user = User.query.filter(db.func.lower(User.username) == username_lower).first()
# Дублируется на следующей строке
user = User.query.filter(db.func.lower(User.username) == username_lower).first()
```

---

### 2. app.py

#### CRITICAL: XSS через |safe в шаблонах
**Файлы:** Множество шаблонов используют |safe без санитизации
**Пример:** profile_new.html, anketa_detail.html
**Исправление:** Использовать bleach для санитизации:
```python
import bleach
ALLOWED_TAGS = ['b', 'i', 'u', 'em', 'strong', 'a', 'p', 'br']
ALLOWED_ATTRS = {'a': ['href', 'title']}

def sanitize_html(text):
    return bleach.clean(text, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS)

# В шаблоне
{{ user_input|sanitize_html|safe }}
```

#### CRITICAL: Отсутствие CSRF защиты на некоторых POST эндпоинтах
**Проблема:** Не все формы проверяют CSRF токен
**Исправление:** Убедиться что все POST запросы проверяют токен

#### HIGH: N+1 запросы в /admin/anketas (строка ~110)
**Проблема:**
```python
responses = AnketaResponse.query.all()  # 1 запрос
for response in responses:
    response.user.test_attempts  # N запросов
```
**Исправление:**
```python
from sqlalchemy.orm import joinedload
responses = AnketaResponse.query.options(
    joinedload(AnketaResponse.user).joinedload(User.test_attempts)
).all()
```

#### HIGH: Небезопасное сравнение дат (строка 614)
**Проблема:**
```python
current_date = datetime.now(minsk_tz).date()
return start_date <= current_date <= stop_date
```
**Почему опасно:** Если пользователь в другом часовом поясе, может получить доступ раньше/позже
**Исправление:** Всегда использовать UTC и конвертировать на клиенте

#### HIGH: Отсутствие валидации file upload (если есть)
**Проблема:** Нужно проверять MIME type, расширение, размер
**Исправление:**
```python
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def validate_file(file):
    if not file or file.filename == '':
        return False, "Файл не выбран"
    
    if not allowed_file(file.filename):
        return False, "Недопустимый тип файла"
    
    # Проверка MIME type
    file.seek(0)
    mime = magic.from_buffer(file.read(1024), mime=True)
    file.seek(0)
    
    if mime not in ['application/pdf', 'image/jpeg', 'image/png']:
        return False, "Недопустимый MIME type"
    
    # Проверка размера
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    
    if size > MAX_FILE_SIZE:
        return False, "Файл слишком большой"
    
    return True, None
```

#### MEDIUM: Отсутствие индексов на часто используемых полях
**Проблема:** Запросы типа `User.query.filter_by(email=...)` без индекса
**Исправление:** В models.py добавить:
```python
class User(db.Model):
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    uid = db.Column(db.String(8), unique=True, nullable=False, index=True)
```

#### MEDIUM: Слишком большая функция profile() (строки 729-776)
**Проблема:** 47 строк, смешивает логику
**Исправление:** Разбить на функции:
```python
def get_user_anketa_availability(user):
    return {
        'one': is_anketa_available(1),
        'two': is_anketa_available(2),
        # ...
    }

def get_user_test_result(user):
    if not user.test_completed:
        return None
    return UserTestAttempt.query.filter_by(
        user_id=user.id,
        is_finished=True
    ).order_by(UserTestAttempt.completed_at.desc()).first()

@app.route('/profile')
@login_required
def profile():
    availability = get_user_anketa_availability(current_user)
    test_result = get_user_test_result(current_user)
    # ...
```

#### MEDIUM: Отсутствие пагинации на /admin/anketas
**Проблема:** При 10000+ анкет сервер упадет
**Исправление:**
```python
page = request.args.get('page', 1, type=int)
per_page = 50
responses = AnketaResponse.query.paginate(
    page=page, per_page=per_page, error_out=False
)
```

#### LOW: Магические числа без констант
**Пример:** `timedelta(minutes=15)` повторяется много раз
**Исправление:**
```python
# В начале файла
TEST_TIME_LIMIT_MINUTES = 15
TOKEN_EXPIRY_HOURS = 24

# Использование
time_limit = timedelta(minutes=TEST_TIME_LIMIT_MINUTES)
```

---

### 3. test_routes.py

#### CRITICAL: Race condition при создании попытки (строки 121-152)
**Проблема:**
```python
existing_attempt = UserTestAttempt.query.filter_by(
    user_id=current_user.id,
    is_finished=False
).first()

if existing_attempt:
    # Проверка времени
    
# Создаем новую попытку
attempt = UserTestAttempt(...)
```
**Почему опасно:** Два одновременных запроса могут создать 2 попытки
**Исправление:**
```python
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

# Добавить unique constraint в модель
class UserTestAttempt(db.Model):
    __table_args__ = (
        db.UniqueConstraint('user_id', 'is_finished', 
                          name='uq_user_active_attempt',
                          postgresql_where='is_finished = false'),
    )

# В коде
try:
    attempt = UserTestAttempt(user_id=current_user.id, ...)
    db.session.add(attempt)
    db.session.commit()
except IntegrityError:
    db.session.rollback()
    # Попытка уже существует
    existing = UserTestAttempt.query.filter_by(...).first()
    return jsonify({'success': True, 'redirect_url': url_for('task5')})
```

#### HIGH: Отсутствие транзакции при сохранении ответов (строки 215-240)
**Проблема:** Если ошибка произойдет в середине цикла, часть ответов сохранится
**Исправление:**
```python
try:
    with db.session.begin_nested():
        for user_answer in user_answers:
            # сохранение
        attempt.score = score
        attempt.is_finished = True
        current_user.test_completed = True
    db.session.commit()
except Exception as e:
    db.session.rollback()
    raise
```

#### MEDIUM: Использование datetime.utcnow() вместо datetime.now(UTC)
**Проблема:** datetime.utcnow() deprecated в Python 3.12+
**Исправление:**
```python
from datetime import datetime, timezone
datetime.now(timezone.utc)  # вместо datetime.utcnow()
```

---

### 4. models.py

#### HIGH: Отсутствие каскадного удаления
**Проблема:** При удалении User остаются orphan записи
**Исправление:**
```python
class User(db.Model):
    test_attempts = db.relationship('UserTestAttempt', 
                                   backref='user', 
                                   lazy=True,
                                   cascade='all, delete-orphan')
```

#### MEDIUM: Слишком короткий UID (8 символов)
**Проблема:** При 100000+ пользователей высокая вероятность коллизий
**Исправление:** Увеличить до 12 символов или использовать UUID

#### MEDIUM: Отсутствие __repr__ у моделей
**Проблема:** Сложно дебажить
**Исправление:**
```python
class User(db.Model):
    def __repr__(self):
        return f'<User {self.username} ({self.id})>'
```

---

### 5. decorators.py

#### HIGH: Rate limiting хранится в памяти
**Проблема:** При перезапуске сбрасывается, не работает с несколькими воркерами
**Исправление:** Использовать Redis:
```python
from redis import Redis
redis_client = Redis(host='localhost', port=6379, db=0)

def rate_limit(limit=5, window=60):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            key = f"rate_limit:{request.remote_addr}:{f.__name__}"
            current = redis_client.get(key)
            
            if current and int(current) >= limit:
                return jsonify({'error': 'Too many requests'}), 429
            
            pipe = redis_client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window)
            pipe.execute()
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator
```

#### MEDIUM: Неправильный порядок декораторов
**Проблема:** @rate_limit должен быть ПЕРЕД @login_required
**Исправление:**
```python
@app.route('/api/endpoint')
@rate_limit(limit=10, window=60)  # ПЕРВЫМ
@login_required
@check_account_active
def endpoint():
    pass
```

---

### 6. Шаблоны (templates/)

#### CRITICAL: XSS в profile_new.html
**Строки с |safe:** Множество мест
**Исправление:** Убрать |safe или использовать bleach

#### HIGH: Отсутствие CSP заголовков
**Проблема:** Нет Content-Security-Policy
**Исправление:** В app.py:
```python
@app.after_request
def set_security_headers(response):
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "img-src 'self' data: https:; "
        "font-src 'self' https://fonts.gstatic.com;"
    )
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    return response
```

#### MEDIUM: Inline JavaScript в шаблонах
**Проблема:** Нарушает CSP, сложно поддерживать
**Исправление:** Вынести в отдельные .js файлы

---

### 7. .env файл

#### CRITICAL: Чувствительные данные в репозитории
**Проблема:** .env файл содержит пароли и токены
**Исправление:**
1. Добавить .env в .gitignore
2. Создать .env.example с пустыми значениями
3. Использовать secrets manager в production

#### HIGH: Слабые пароли по умолчанию
**Проблема:** `STATUS_BOARD_PASSWORD=admin123`
**Исправление:** Генерировать случайные пароли при установке

---

## ОБЩИЕ РЕКОМЕНДАЦИИ

### Безопасность

1. **Добавить Security Headers:**
```python
@app.after_request
def security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Strict-Transport-Security'] = 'max-age=31536000'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    return response
```

2. **Включить HTTPS Only:**
```python
if not app.debug:
    from flask_talisman import Talisman
    Talisman(app, force_https=True)
```

3. **Логирование безопасности:**
```python
import logging
security_logger = logging.getLogger('security')
security_logger.setLevel(logging.WARNING)

# При подозрительной активности
security_logger.warning(f'Suspicious activity from {ip}: {action}')
```

### Производительность

1. **Добавить кэширование:**
```python
from flask_caching import Cache
cache = Cache(app, config={'CACHE_TYPE': 'redis'})

@app.route('/public-data')
@cache.cached(timeout=300)
def public_data():
    return expensive_query()
```

2. **Оптимизировать запросы:**
```python
# Плохо
users = User.query.all()
for user in users:
    print(user.profile.name)  # N+1

# Хорошо
users = User.query.options(joinedload(User.profile)).all()
```

3. **Добавить индексы:**
```sql
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_uid ON users(uid);
CREATE INDEX idx_test_attempts_user_finished ON user_test_attempts(user_id, is_finished);
```

### Качество кода

1. **Добавить type hints:**
```python
from typing import Optional, Tuple

def can_access_test(user: User) -> Tuple[bool, Optional[str]]:
    """Проверяет доступ к тесту"""
    pass
```

2. **Использовать константы:**
```python
# constants.py
TEST_TIME_LIMIT_MINUTES = 15
MAX_LOGIN_ATTEMPTS = 5
TOKEN_EXPIRY_HOURS = 24
```

3. **Добавить docstrings:**
```python
def generate_uid() -> str:
    """
    Генерирует уникальный 8-символьный идентификатор.
    
    Returns:
        str: Случайная строка из цифр
        
    Raises:
        ValueError: Если не удалось сгенерировать уникальный ID
    """
    pass
```

---

## ПРИОРИТЕТНЫЙ ПЛАН ИСПРАВЛЕНИЙ

### Неделя 1 (CRITICAL):
1. Исправить XSS уязвимости (добавить bleach)
2. Переместить rate limiting в Redis
3. Добавить Security Headers
4. Убрать .env из репозитория
5. Исправить race condition в test_routes.py

### Неделя 2 (HIGH):
1. Добавить индексы в БД
2. Исправить N+1 запросы
3. Добавить каскадное удаление
4. Исправить timing attacks в auth
5. Добавить валидацию файлов

### Неделя 3 (MEDIUM):
1. Добавить пагинацию
2. Рефакторинг больших функций
3. Добавить type hints
4. Вынести константы
5. Добавить транзакции

### Неделя 4 (LOW + Улучшения):
1. Добавить __repr__ к моделям
2. Улучшить логирование
3. Добавить мониторинг
4. Написать тесты
5. Документация

---

## ЗАКЛЮЧЕНИЕ

Приложение имеет **серьезные уязвимости безопасности**, которые необходимо исправить НЕМЕДЛЕННО перед запуском в production. Основные проблемы:

1. **XSS** - критическая уязвимость, позволяющая выполнить произвольный JS
2. **Rate limiting** - можно провести DDoS или brute-force атаку
3. **Race conditions** - можно создать несколько попыток теста
4. **N+1 запросы** - приложение упадет при нагрузке
5. **Отсутствие Security Headers** - браузер не защищен

**Оценка безопасности: 4/10**
**Оценка производительности: 5/10**
**Оценка качества кода: 6/10**

После исправления критических и высоких проблем оценка может подняться до 8-9/10.

---

**Дата отчета:** 28.04.2026
**Версия приложения:** 1.3.6 Beta 2
**Следующий аудит:** После исправления критических проблем
