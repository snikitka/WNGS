import os
from datetime import timedelta

from dotenv import load_dotenv

# .env должен загружаться ДО чтения переменных в классе Config
load_dotenv()

import redis

class Config:

    SECRET_KEY = os.environ.get('SECRET_KEY')
    if not SECRET_KEY:
        raise ValueError("SECRET_KEY must be set in environment variables")

    TELEGRAM_BOT_USERNAME = os.environ.get('TELEGRAM_BOT_USERNAME')
    TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN')
    if not TELEGRAM_BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN must be set in environment variables")

    # MySQL configuration
    MYSQL_HOST = os.environ.get('MYSQL_HOST', 'localhost')
    MYSQL_USER = os.environ.get('MYSQL_USER')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD')
    MYSQL_DB = os.environ.get('MYSQL_DB')
    MYSQL_PORT = int(os.environ.get('MYSQL_PORT', 3306))

    if not all([MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB]):
        raise ValueError("MYSQL_USER, MYSQL_PASSWORD, and MYSQL_DB must be set in environment variables")

    # Явный URI (например, sqlite:// для локальной разработки) имеет
    # приоритет над сборкой из MYSQL_* переменных
    SQLALCHEMY_DATABASE_URI = os.environ.get('SQLALCHEMY_DATABASE_URI') or \
        os.environ.get('DATABASE_URL') or \
        f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Оптимизация SQLAlchemy для уменьшения блокировок.
    # Пул-опции действительны только для MySQL — для sqlite их применять нельзя.
    # Размер пула настраивается env'ом (DB_POOL_SIZE / DB_MAX_OVERFLOW):
    # на проде несколько gunicorn-воркеров × пулы не должны превышать
    # max_connections MariaDB (по умолчанию 151).
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_size': int(os.environ.get('DB_POOL_SIZE', 10)),       # Постоянные соединения
        'pool_recycle': 3600,         # Переподключение каждый час
        'pool_pre_ping': True,        # Проверка соединения перед использованием
        'max_overflow': int(os.environ.get('DB_MAX_OVERFLOW', 20)), # Доп. соединения при нагрузке
        'pool_timeout': 30,           # Ожидание свободного соединения
        'isolation_level': 'READ COMMITTED'  # Меньше блокировок, больше параллелизма
    } if SQLALCHEMY_DATABASE_URI.startswith(('mysql', 'mariadb')) else {}
    PERMANENT_SESSION_LIFETIME = timedelta(days=1)
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY')
    if not JWT_SECRET_KEY:
        raise ValueError("JWT_SECRET_KEY must be set in environment variables")
    # Timezone settings (Minsk UTC+3)
    TIMEZONE = 'Europe/Minsk'
    LOGS = os.environ.get("LOGS", "True").lower() == "true"
    # Telegram Bot Configuration

    ALLOWED_ORIGINS = [
        "https://wngs.by",
        "http://wngs.by",
    ]

    # Базовый адрес сайта для сборки абсолютных ссылок в письмах
    # (см. email_sender.absolute_url: фоновые задачи не имеют request context)
    SITE_BASE_URL = os.environ.get('SITE_BASE_URL', 'https://wngs.by')

    # Email Configuration
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.hoster.by')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True').lower() == 'true'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME', 'no-reply@wngs.by')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    if not MAIL_PASSWORD:
        raise ValueError("MAIL_PASSWORD must be set in environment variables")
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', 'no-reply@wngs.by')
    ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL')
    # Auth server availability
    AUTH_SERVER_AVAILABLE = os.environ.get('AUTH_SERVER_AVAILABLE', 'True').lower() == 'true'

    # Cities and regions
    CITIES = [
        'Минск', 'Минская область',
        'Брест', 'Брестская область',
        'Гродно', 'Гродненская область',
        'Гомель', 'Гомельская область',
        'Могилёв', 'Могилёвская область',
        'Витебск', 'Витебская область',
        'Российская Федерация', 'Другое'
    ]

    # Server status
    STATUS_SERVER = os.environ.get('STATUS_SERVER', 'True').lower() == 'true'
    SERVER_ADMIN = os.environ.get('SERVER_ADMIN', 'cloud.yandex.ru')
    SERVER_REASON = os.environ.get('SERVER_REASON', 'Не уточняется')
    ADMIN_RANK = os.environ.get('SERVER_ADM_RANK', 'root')
    SERVER_COM = os.environ.get('SERVER_COMMENT', '')
    ADMIN_SHOW = os.environ.get('SERVER_ADM_SHOW', 'True')
    VERSION = os.environ.get('VERSION', '0.13.1')
    YANDEX_DISK_TOKEN = os.environ.get('YANDEX_DISK_TOKEN')
    YANDEX_DISK_PHOTO_PATH = '/zubr_web/photo/'
    YANDEX_DISK_USER_PHOTOS_PATH = '/zubr_web/c1/user_photos/'
    # Анкета доступность по датам
    ANKETA_ONE_START = os.environ.get('ANKETA_ONE_START', '23.10.2025')
    ANKETA_ONE_STOP = os.environ.get('ANKETA_ONE_STOP', '12.11.2025')
    ANKETA_TWO_START = os.environ.get('ANKETA_TWO_START', '01.11.2025')
    ANKETA_TWO_STOP = os.environ.get('ANKETA_TWO_STOP', '31.12.2025')
    ANKETA_THREE_START = os.environ.get('ANKETA_THREE_START', '08.11.2025')
    ANKETA_THREE_STOP = os.environ.get('ANKETA_THREE_STOP', '15.03.2026')
    ANKETA_FOUR_START = os.environ.get('ANKETA_FOUR_START', '01.11.2025')  # Четвертая анкета (сочинение)
    ANKETA_FOUR_STOP = os.environ.get('ANKETA_FOUR_STOP', '30.04.2026')

    ANKETA_FIVE_START = os.environ.get('ANKETA_FIVE_START', '01.05.2026')
    ANKETA_FIVE_STOP = os.environ.get('ANKETA_FIVE_STOP', '31.05.2026')
    ANKETA_SIX_START = os.environ.get('ANKETA_SIX_START', '01.06.2026')
    ANKETA_SIX_STOP = os.environ.get('ANKETA_SIX_STOP', '30.06.2026')

    AVATAR_DIR = 'static/avatars'
    DEFAULT_AVATAR = 'static/images/default-avatar.png'

    # Максимальный размер тела запроса (загрузки файлов — до 10 МБ,
    # поэтому общий лимит с запасом). Без него при больших POST
    # сервер жрёт память, пока сработает 413-обработчик.
    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_CONTENT_LENGTH_MB', '16')) * 1024 * 1024

    # Пароль для статусборда
    STATUS_BOARD_PASSWORD = os.environ.get('STATUS_BOARD_PASSWORD')
    if not STATUS_BOARD_PASSWORD:
        raise ValueError("STATUS_BOARD_PASSWORD must be set in environment variables")

    REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")

    # Тип хранилища сессий/кэша можно переключить env-переменной
    # (например, SESSION_TYPE=filesystem и CACHE_TYPE=simple для локального
    # запуска без Redis). По умолчанию — redis, как в проде.
    SESSION_TYPE = os.environ.get('SESSION_TYPE', 'redis')
    # SESSION_REDIS нужен только при redis-хранилище; при filesystem
    # подключение к Redis создавать не будем (иначе падение без сервера)
    SESSION_REDIS = redis.from_url(REDIS_URL) if SESSION_TYPE == 'redis' else None
    SESSION_PERMANENT = True
    SESSION_USE_SIGNER = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'True').lower() == 'true'
    SESSION_COOKIE_SAMESITE = 'Lax'
    CACHE_TYPE = os.environ.get('CACHE_TYPE', 'redis')
    CACHE_REDIS_URL = REDIS_URL
    CACHE_DEFAULT_TIMEOUT = 60
    WTF_CSRF_SSL_STRICT = False
    RATELIMIT_STORAGE_URL = REDIS_URL
    # Настройки S3 (добавьте в конфиг)
    S3_ENDPOINT = 'https://storage-623.s3hoster.by'
    S3_ACCESS_KEY = os.environ.get('S3_ACCESS_KEY')
    S3_SECRET_KEY = os.environ.get('S3_SECRET_KEY')
    S3_BUCKET = 'wngs'
    S3_PP_BUCKET = 'ludi'
    DEFAULT_AVATAR_URL = 'https://storage-623.s3hoster.by/wngs/avatars/default.png'
    BASE_AVATARS = [
        'https://storage-623.s3hoster.by/wngs/avatars/base1.png',
        'https://storage-623.s3hoster.by/wngs/avatars/base2.png',
        'https://storage-623.s3hoster.by/wngs/avatars/base3.png',
        'https://storage-623.s3hoster.by/wngs/avatars/base4.png',
        'https://storage-623.s3hoster.by/wngs/avatars/base5.png',
        'https://storage-623.s3hoster.by/wngs/avatars/default.png'
    ]
    SPECIAL_USER_IDS = [1, 11]
    SPECIAL_AVATARS = [
        'https://storage-623.s3hoster.by/wngs/special/developer.jpg',
        'https://storage-623.s3hoster.by/wngs/special/vmous.png'
    ]

    # Log Server Configuration
    LOG_SERVER_URL = os.environ.get('LOG_SERVER_URL', 'http://int.lg.wngs.site:8000')
    LOG_SERVER_API_KEY = os.environ.get('LOG_SERVER_API_KEY')
    LOG_BATCH_SIZE = int(os.environ.get('LOG_BATCH_SIZE', 50))
    LOG_FLUSH_INTERVAL = int(os.environ.get('LOG_FLUSH_INTERVAL', 10))