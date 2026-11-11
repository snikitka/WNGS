"""
Константы приложения
Централизованное хранение всех магических чисел и строк
"""

# ============================================================================
# ТЕСТ (Задание 5)
# ============================================================================
TEST_TIME_LIMIT_MINUTES = 15
TEST_QUESTIONS_COUNT = 10
TEST_MAX_SCORE = 10

# ============================================================================
# АУТЕНТИФИКАЦИЯ И БЕЗОПАСНОСТЬ
# ============================================================================
MAX_LOGIN_ATTEMPTS = 5
LOGIN_ATTEMPT_WINDOW_SECONDS = 300  # 5 минут
VERIFICATION_CODE_LENGTH = 6
VERIFICATION_CODE_EXPIRY_MINUTES = 15
PASSWORD_RESET_TOKEN_EXPIRY_HOURS = 24
ONE_TIME_TOKEN_EXPIRY_HOURS = 24

# Требования к паролю
MIN_PASSWORD_LENGTH = 8
REQUIRE_UPPERCASE = True
REQUIRE_LOWERCASE = True
REQUIRE_DIGIT = True
REQUIRE_SPECIAL = False

# ============================================================================
# RATE LIMITING
# ============================================================================
RATE_LIMIT_LOGIN = (5, 300)  # 5 попыток за 5 минут
RATE_LIMIT_REGISTER = (3, 600)  # 3 попытки за 10 минут
RATE_LIMIT_RESEND_VERIFICATION = (3, 600)  # 3 попытки за 10 минут
RATE_LIMIT_PASSWORD_RESET = (3, 600)  # 3 попытки за 10 минут
RATE_LIMIT_API = (100, 60)  # 100 запросов в минуту
RATE_LIMIT_ADMIN_API = (200, 60)  # 200 запросов в минуту для админов

# ============================================================================
# СЕССИИ
# ============================================================================
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
PERMANENT_SESSION_LIFETIME_HOURS = 24
REMEMBER_ME_DURATION_DAYS = 30

# ============================================================================
# ФАЙЛЫ
# ============================================================================
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png'}
ALLOWED_MIMES = {
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'image/jpeg',
    'image/png'
}

# ============================================================================
# ПАГИНАЦИЯ
# ============================================================================
ITEMS_PER_PAGE = 50
MAX_ITEMS_PER_PAGE = 100

# ============================================================================
# UID ГЕНЕРАЦИЯ
# ============================================================================
UID_LENGTH = 8
UID_MAX_ATTEMPTS = 10

# ============================================================================
# EMAIL
# ============================================================================
EMAIL_VERIFICATION_REQUIRED = True
EMAIL_MAX_SEND_ATTEMPTS = 3

# ============================================================================
# ЛОГИРОВАНИЕ
# ============================================================================
LOG_RETENTION_DAYS = 90
MAX_LOG_FILE_SIZE = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 10

# ============================================================================
# REDIS
# ============================================================================
REDIS_HOST = 'localhost'
REDIS_PORT = 6379
REDIS_DB = 0
REDIS_SOCKET_TIMEOUT = 5

# ============================================================================
# СТАТУСЫ АНКЕТ
# ============================================================================
ANKETA_STATUS_SENT = 'sent'
ANKETA_STATUS_APPROVED = 'approved'
ANKETA_STATUS_REJECTED = 'rejected'
ANKETA_STATUS_STAGE1_PASSED = 'stage1_passed'

# ============================================================================
# РОЛИ ПОЛЬЗОВАТЕЛЕЙ
# ============================================================================
ROLE_USER = 'user'
ROLE_ADMIN = 'admin'
ROLE_ROOT = 'root'

# ============================================================================
# БАЛЛЫ
# ============================================================================
MAX_BALL_ANKETA_1 = 10
MAX_BALL_ANKETA_2 = 10
MAX_BALL_ANKETA_3 = 10
MAX_BALL_ANKETA_4 = 10
MAX_BALL_TEST = 10
MAX_TOTAL_BALL = 50

# ============================================================================
# SECURITY HEADERS
# ============================================================================
SECURITY_HEADERS = {
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'X-XSS-Protection': '1; mode=block',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Permissions-Policy': 'geolocation=(), microphone=(), camera=()'
}

# Content Security Policy
CSP_DIRECTIVES = {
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

# ============================================================================
# HTML САНИТИЗАЦИЯ
# ============================================================================
ALLOWED_HTML_TAGS = ['b', 'i', 'u', 'em', 'strong', 'a', 'p', 'br', 'ul', 'ol', 'li']
ALLOWED_HTML_ATTRS = {
    'a': ['href', 'title', 'target'],
    '*': ['class']
}
ALLOWED_PROTOCOLS = ['http', 'https', 'mailto']

# ============================================================================
# TIMEZONE
# ============================================================================
DEFAULT_TIMEZONE = 'Europe/Minsk'

# ============================================================================
# API
# ============================================================================
API_VERSION = 'v1'
API_TIMEOUT_SECONDS = 30

# ============================================================================
# КЭШИРОВАНИЕ
# ============================================================================
CACHE_TYPE = 'redis'
CACHE_DEFAULT_TIMEOUT = 300  # 5 минут
CACHE_KEY_PREFIX = 'wings_'

# ============================================================================
# TELEGRAM BOT
# ============================================================================
TELEGRAM_AUTH_TIMEOUT_SECONDS = 300  # 5 минут
