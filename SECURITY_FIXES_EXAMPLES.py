"""
ПРИМЕРЫ ИСПРАВЛЕНИЙ КРИТИЧЕСКИХ УЯЗВИМОСТЕЙ
Дата: 28.04.2026
"""

# ============================================================================
# 1. ИСПРАВЛЕНИЕ XSS - Добавление санитизации HTML
# ============================================================================

import bleach
from markupsafe import Markup

# Разрешенные HTML теги и атрибуты
ALLOWED_TAGS = ['b', 'i', 'u', 'em', 'strong', 'a', 'p', 'br', 'ul', 'ol', 'li']
ALLOWED_ATTRS = {
    'a': ['href', 'title', 'target'],
    '*': ['class']
}
ALLOWED_PROTOCOLS = ['http', 'https', 'mailto']

def sanitize_html(text):
    """
    Санитизирует HTML, удаляя опасные теги и атрибуты

    Args:
        text: HTML строка для санитизации

    Returns:
        Безопасная HTML строка
    """
    if not text:
        return ''

    cleaned = bleach.clean(
        text,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRS,
        protocols=ALLOWED_PROTOCOLS,
        strip=True
    )

    # Дополнительно экранируем JavaScript события
    cleaned = bleach.linkify(cleaned, parse_email=True)

    return Markup(cleaned)

# Регистрация фильтра в Jinja2
def register_template_filters(app):
    app.jinja_env.filters['sanitize'] = sanitize_html

# Использование в шаблоне:
# {{ user_input|sanitize }}  вместо {{ user_input|safe }}


# ============================================================================
# 2. ИСПРАВЛЕНИЕ RATE LIMITING - Использование Redis
# ============================================================================

from functools import wraps
from flask import request, jsonify
import redis
import hashlib

# Подключение к Redis
redis_client = redis.Redis(
    host='localhost',
    port=6379,
    db=0,
    decode_responses=True,
    socket_connect_timeout=5
)

def rate_limit(limit=5, window=60, key_prefix='rate_limit'):
    """
    Декоратор для ограничения частоты запросов с использованием Redis

    Args:
        limit: Максимальное количество запросов
        window: Временное окно в секундах
        key_prefix: Префикс для ключа в Redis
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Формируем уникальный ключ
            identifier = request.remote_addr

            # Для авторизованных пользователей используем user_id
            if hasattr(request, 'user') and request.user:
                identifier = f"user_{request.user.id}"

            # Хешируем для безопасности
            key_hash = hashlib.sha256(
                f"{key_prefix}:{f.__name__}:{identifier}".encode()
            ).hexdigest()[:16]

            key = f"rl:{key_hash}"

            try:
                # Получаем текущее количество запросов
                current = redis_client.get(key)

                if current and int(current) >= limit:
                    # Получаем TTL для информации
                    ttl = redis_client.ttl(key)
                    return jsonify({
                        'error': 'Слишком много запросов',
                        'retry_after': ttl
                    }), 429

                # Увеличиваем счетчик атомарно
                pipe = redis_client.pipeline()
                pipe.incr(key)
                pipe.expire(key, window)
                pipe.execute()

            except redis.RedisError as e:
                # Если Redis недоступен, пропускаем rate limiting
                # но логируем ошибку
                import logging
                logging.error(f"Redis error in rate_limit: {e}")

            return f(*args, **kwargs)

        return decorated_function
    return decorator


# ============================================================================
# 3. ИСПРАВЛЕНИЕ RACE CONDITION - Использование блокировок
# ============================================================================

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from contextlib import contextmanager

@contextmanager
def redis_lock(lock_name, timeout=10):
    """
    Контекстный менеджер для распределенной блокировки через Redis

    Args:
        lock_name: Имя блокировки
        timeout: Таймаут в секундах
    """
    lock_key = f"lock:{lock_name}"
    lock_value = str(uuid.uuid4())

    # Пытаемся получить блокировку
    acquired = redis_client.set(
        lock_key,
        lock_value,
        nx=True,
        ex=timeout
    )

    if not acquired:
        raise RuntimeError(f"Could not acquire lock: {lock_name}")

    try:
        yield
    finally:
        # Освобождаем блокировку только если мы ее владельцы
        lua_script = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("del", KEYS[1])
        else
            return 0
        end
        """
        redis_client.eval(lua_script, 1, lock_key, lock_value)


def start_test_safe(user_id):
    """
    Безопасное создание попытки теста с защитой от race condition
    """
    lock_name = f"test_start:{user_id}"

    with redis_lock(lock_name, timeout=5):
        # Проверяем существующую попытку
        existing = UserTestAttempt.query.filter_by(
            user_id=user_id,
            is_finished=False
        ).with_for_update().first()  # Блокировка на уровне БД

        if existing:
            return existing, False

        # Создаем новую попытку
        attempt = UserTestAttempt(
            user_id=user_id,
            started_at=datetime.now(timezone.utc)
        )

        db.session.add(attempt)
        db.session.commit()

        return attempt, True


# ============================================================================
# 4. ИСПРАВЛЕНИЕ N+1 ЗАПРОСОВ - Eager Loading
# ============================================================================

from sqlalchemy.orm import joinedload, selectinload, subqueryload

def get_anketas_optimized():
    """
    Оптимизированная загрузка анкет с связанными данными
    """
    responses = AnketaResponse.query.options(
        # Загружаем пользователя
        joinedload(AnketaResponse.user).options(
            # Загружаем попытки теста пользователя
            selectinload(User.test_attempts).options(
                joinedload(UserTestAttempt.answers)
            ),
            # Загружаем другие анкеты
            selectinload(User.second_anketa_responses),
            selectinload(User.third_anketa_responses),
            selectinload(User.fourth_anketa_responses)
        )
    ).order_by(AnketaResponse.submitted_at.desc()).all()

    return responses


# ============================================================================
# 5. ИСПРАВЛЕНИЕ TIMING ATTACK - Constant Time Comparison
# ============================================================================

import hmac
from werkzeug.security import check_password_hash

def safe_login(username, password):
    """
    Безопасный вход с защитой от timing атак
    """
    username_lower = username.lower()
    user = User.query.filter(
        db.func.lower(User.username) == username_lower
    ).first()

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
        # Дополнительные проверки
        if user.is_deleted:
            return None, "Аккаунт удален"
        if user.is_banned:
            return None, "Аккаунт заблокирован"
        if not user.email_verified:
            return None, "Email не подтвержден"

        return user, None

    # Возвращаем общую ошибку
    return None, "Неверные учетные данные"


# ============================================================================
# 6. ИСПРАВЛЕНИЕ SQL INJECTION - Параметризованные запросы
# ============================================================================

from sqlalchemy import text

def search_users_safe(search_term):
    """
    Безопасный поиск пользователей с параметризованным запросом
    """
    # ПЛОХО - уязвимо к SQL injection:
    # query = f"SELECT * FROM users WHERE username LIKE '%{search_term}%'"

    # ХОРОШО - параметризованный запрос:
    query = text("""
        SELECT * FROM users
        WHERE username LIKE :search
        OR email LIKE :search
        LIMIT 100
    """)

    result = db.session.execute(
        query,
        {'search': f'%{search_term}%'}
    )

    return result.fetchall()


# ============================================================================
# 7. ИСПРАВЛЕНИЕ FILE UPLOAD - Валидация файлов
# ============================================================================

import magic
import os
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png'}
ALLOWED_MIMES = {
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'image/jpeg',
    'image/png'
}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

def validate_and_save_file(file, upload_folder):
    """
    Безопасная валидация и сохранение файла

    Args:
        file: FileStorage объект из request.files
        upload_folder: Папка для сохранения

    Returns:
        tuple: (success, filename_or_error)
    """
    if not file or file.filename == '':
        return False, "Файл не выбран"

    # 1. Проверка расширения
    filename = secure_filename(file.filename)
    if '.' not in filename:
        return False, "Файл без расширения"

    ext = filename.rsplit('.', 1)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return False, f"Недопустимое расширение: {ext}"

    # 2. Проверка MIME type
    file.seek(0)
    mime = magic.from_buffer(file.read(2048), mime=True)
    file.seek(0)

    if mime not in ALLOWED_MIMES:
        return False, f"Недопустимый тип файла: {mime}"

    # 3. Проверка размера
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)

    if size > MAX_FILE_SIZE:
        return False, f"Файл слишком большой: {size} байт"

    if size == 0:
        return False, "Файл пустой"

    # 4. Генерация безопасного имени
    unique_filename = f"{uuid.uuid4().hex}_{filename}"

    # 5. Проверка пути (защита от path traversal)
    filepath = os.path.join(upload_folder, unique_filename)
    filepath = os.path.abspath(filepath)

    if not filepath.startswith(os.path.abspath(upload_folder)):
        return False, "Недопустимый путь"

    # 6. Сохранение
    try:
        file.save(filepath)

        # 7. Дополнительная проверка после сохранения
        if not os.path.exists(filepath):
            return False, "Ошибка сохранения"

        # 8. Установка прав доступа
        os.chmod(filepath, 0o644)

        return True, unique_filename

    except Exception as e:
        if os.path.exists(filepath):
            os.remove(filepath)
        return False, f"Ошибка: {str(e)}"


# ============================================================================
# 8. ИСПРАВЛЕНИЕ CSRF - Проверка токенов
# ============================================================================

from flask_wtf.csrf import CSRFProtect, generate_csrf

csrf = CSRFProtect()

def init_csrf(app):
    """Инициализация CSRF защиты"""
    csrf.init_app(app)

    # Добавляем токен в контекст всех шаблонов
    @app.context_processor
    def inject_csrf_token():
        return {'csrf_token': generate_csrf}

# В API эндпоинтах:
@app.route('/api/endpoint', methods=['POST'])
@login_required
def api_endpoint():
    # CSRF токен проверяется автоматически для всех POST запросов
    # Если нужно исключить эндпоинт:
    # @csrf.exempt
    pass


# ============================================================================
# 9. ДОБАВЛЕНИЕ SECURITY HEADERS
# ============================================================================

def add_security_headers(app):
    """Добавление заголовков безопасности"""

    @app.after_request
    def set_security_headers(response):
        # Предотвращение XSS
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-XSS-Protection'] = '1; mode=block'

        # Предотвращение clickjacking
        response.headers['X-Frame-Options'] = 'DENY'

        # HTTPS only
        if not app.debug:
            response.headers['Strict-Transport-Security'] = (
                'max-age=31536000; includeSubDomains; preload'
            )

        # Content Security Policy
        csp = {
            'default-src': ["'self'"],
            'script-src': ["'self'", "'unsafe-inline'", 'https://cdn.jsdelivr.net'],
            'style-src': ["'self'", "'unsafe-inline'", 'https://fonts.googleapis.com'],
            'img-src': ["'self'", 'data:', 'https:'],
            'font-src': ["'self'", 'https://fonts.gstatic.com'],
            'connect-src': ["'self'"],
            'frame-ancestors': ["'none'"],
            'base-uri': ["'self'"],
            'form-action': ["'self'"]
        }

        csp_string = '; '.join([
            f"{key} {' '.join(values)}"
            for key, values in csp.items()
        ])

        response.headers['Content-Security-Policy'] = csp_string

        # Referrer Policy
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'

        # Permissions Policy
        response.headers['Permissions-Policy'] = (
            'geolocation=(), microphone=(), camera=()'
        )

        return response


# ============================================================================
# 10. БЕЗОПАСНОЕ ЛОГИРОВАНИЕ
# ============================================================================

import logging
from logging.handlers import RotatingFileHandler
import json

class SecurityLogger:
    """Логгер для событий безопасности"""

    def __init__(self, app):
        self.logger = logging.getLogger('security')
        self.logger.setLevel(logging.INFO)

        # Файловый handler
        handler = RotatingFileHandler(
            'logs/security.log',
            maxBytes=10485760,  # 10MB
            backupCount=10
        )

        formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s'
        )
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)

    def log_event(self, event_type, user_id=None, ip=None, details=None):
        """
        Логирование события безопасности

        Args:
            event_type: Тип события (login_failed, suspicious_activity, etc.)
            user_id: ID пользователя
            ip: IP адрес
            details: Дополнительные детали
        """
        event = {
            'type': event_type,
            'user_id': user_id,
            'ip': ip,
            'details': details,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }

        # НЕ логируем чувствительные данные (пароли, токены)
        if details:
            sensitive_keys = ['password', 'token', 'secret', 'key']
            for key in sensitive_keys:
                if key in str(details).lower():
                    event['details'] = '[REDACTED]'
                    break

        self.logger.warning(json.dumps(event))

# Использование:
security_logger = SecurityLogger(app)

@app.route('/login', methods=['POST'])
def login():
    # ...
    if not user:
        security_logger.log_event(
            'login_failed',
            ip=request.remote_addr,
            details={'username': username}
        )


# ============================================================================
# 11. ТРАНЗАКЦИИ И ОТКАТЫ
# ============================================================================

from contextlib import contextmanager

@contextmanager
def db_transaction():
    """
    Контекстный менеджер для безопасных транзакций
    """
    try:
        yield db.session
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        raise
    finally:
        db.session.close()

# Использование:
def save_test_answers(attempt_id, answers):
    """Сохранение ответов теста в транзакции"""
    with db_transaction() as session:
        for answer_id, selected_option in answers.items():
            answer = UserTestAnswer.query.get(answer_id)
            answer.selected_option = selected_option
            session.add(answer)

        # Все сохранится или откатится вместе


# ============================================================================
# 12. КОНСТАНТЫ И КОНФИГУРАЦИЯ
# ============================================================================

class SecurityConfig:
    """Конфигурация безопасности"""

    # Rate Limiting
    RATE_LIMIT_LOGIN = (5, 300)  # 5 попыток за 5 минут
    RATE_LIMIT_REGISTER = (3, 600)  # 3 попытки за 10 минут
    RATE_LIMIT_API = (100, 60)  # 100 запросов в минуту

    # Пароли
    MIN_PASSWORD_LENGTH = 8
    REQUIRE_UPPERCASE = True
    REQUIRE_LOWERCASE = True
    REQUIRE_DIGIT = True
    REQUIRE_SPECIAL = True

    # Сессии
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 3600  # 1 час

    # Файлы
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
    ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png'}

    # Токены
    TOKEN_EXPIRY_HOURS = 24
    VERIFICATION_CODE_LENGTH = 6

    # Тест
    TEST_TIME_LIMIT_MINUTES = 15
    TEST_QUESTIONS_COUNT = 10


# ============================================================================
# ИТОГО: Применение всех исправлений в app.py
# ============================================================================

def create_secure_app():
    """Создание защищенного приложения"""
    app = Flask(__name__)

    # 1. Загрузка конфигурации
    app.config.from_object(SecurityConfig)

    # 2. Инициализация расширений
    db.init_app(app)
    csrf.init_app(app)

    # 3. Регистрация фильтров
    register_template_filters(app)

    # 4. Добавление security headers
    add_security_headers(app)

    # 5. Инициализация логирования
    security_logger = SecurityLogger(app)

    # 6. Регистрация blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)

    return app

"""
ВАЖНО: Это примеры исправлений. Для полного применения необходимо:

1. Установить зависимости:
   pip install bleach python-magic redis flask-talisman

2. Настроить Redis:
   - Установить Redis сервер
   - Настроить подключение

3. Обновить все эндпоинты:
   - Добавить декораторы @rate_limit
   - Заменить |safe на |sanitize
   - Использовать транзакции

4. Тестирование:
   - Протестировать все исправления
   - Провести penetration testing
   - Нагрузочное тестирование

5. Мониторинг:
   - Настроить алерты на подозрительную активность
   - Логировать все события безопасности
"""
