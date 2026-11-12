import secrets
import sys
import io

# Windows-консоль по умолчанию в cp1251 — print() с эмодзи/кириллицей
# падает с UnicodeEncodeError. Приводим stdout/stderr к UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and not isinstance(_stream, io.TextIOWrapper):
        continue
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import requests
from werkzeug.utils import secure_filename
from flask import Flask, render_template, request, jsonify, redirect, url_for, make_response, current_app, flash, g, \
    session, abort
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from flask_wtf.csrf import CSRFProtect, generate_csrf
import jwt
from werkzeug.security import check_password_hash, generate_password_hash
from session_security import session_security
from functools import wraps
import json
import os
from datetime import datetime, timedelta
import uuid
import pytz
# import requests
from forms import CustomAnketaForm, SecondAnketaForm, ThirdAnketaForm, FourthAnketaForm, SupportTicketForm, \
    TicketReplyForm, NewsPostForm
from config import Config
from database import init_db
from health_monitor import health_monitor
from models import db, User, Song, AudioMessage, AnketaResponse, OneTimeToken, SecondAnketaResponse, \
    ThirdAnketaResponse, FourthAnketaResponse, SupportTicket, TicketMessage, BlockedIP, Invitation, NewsPost, \
    Notification, \
    InvitationUsage, Volunteer, GalleryPhoto, ShiftParticipant, SharedReport, ShortLink, QuestionBank, \
    UserTestAttempt, UserTestAnswer
from auth import auth
from admin import admin, admin_required
from decorators import rate_limit, check_account_active, root_required
from logger import log_user_action, log_anonymous_action
from email_sender import mail, init_mail, send_status_notification, send_ban_notification, \
    send_ticket_created_notification, send_new_ticket_admin_notification, send_ticket_reply_notification
from flask_caching import Cache
from extensions import cache
from file_validator import validate_file_upload, sanitize_filename
from log_collector import init_remote_logger, log_user_action_remote
from log_client import get_user_login_history, get_user_all_logs
import pymysql
import time
from server_monitor import ServerMonitor
from session_manager import session_manager
from functools import wraps
from flask import make_response
from dotenv import load_dotenv

load_dotenv()
pymysql.install_as_MySQLdb()
# Кэш: redis по умолчанию (прод), но тип можно переключить env'ом
# CACHE_TYPE (simple/filesystem) — например, для локального запуска без Redis
_cache_type = os.environ.get('CACHE_TYPE', 'redis')
cache_config = {
    'CACHE_TYPE': _cache_type,
    'CACHE_DEFAULT_TIMEOUT': 60,
    'CACHE_KEY_PREFIX': 'wings_'
}
if _cache_type == 'redis':
    cache_config['CACHE_REDIS_URL'] = os.environ.get(
        'REDIS_URL', 'redis://localhost:6379/0')

app = Flask(__name__)
app.config.from_object(Config)
from flask_session import Session

sess = Session()
sess.init_app(app)

# Кэш инициализируется один раз (раньше был дубль вызова без config,
# который перетирал redis-конфиг из cache_config)
cache.init_app(app, config=cache_config)
# Initialize email
init_mail(app)

# Initialize remote logging
init_remote_logger(app)

# Инициализация

from new_ui import new_ui_bp

app.register_blueprint(new_ui_bp)


# Фильтр для преобразования JSON строки в объект Python
@app.template_filter('from_json')
def from_json_filter(value):
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return {}


@app.template_filter('nl2br')
def nl2br_filter(value):
    if value:
        return value.replace('\n', '<br>')
    return value


@app.template_filter('to_list')
def to_list_filter(value):
    """Преобразует значение в список. Поддерживает строки, списки, кортежи, множества."""
    if isinstance(value, list):
        return value
    elif isinstance(value, str):
        try:
            # Пробуем преобразовать из JSON
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            # Если не JSON, то разбиваем по запятым
            return [item.strip() for item in value.split(',') if item.strip()]
    elif isinstance(value, (tuple, set)):
        return list(value)
    else:
        return []


def cache_page(timeout=100, key_prefix='page'):
    """Простой декоратор для кэширования страниц в памяти"""

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Создаем ключ кэша на основе URL и пользователя
            cache_key = f"{key_prefix}_{request.path}"

            # Если пользователь авторизован, добавляем его ID
            if current_user.is_authenticated:
                cache_key += f"_user_{current_user.id}"

            # Для GET запросов с параметрами добавляем их в ключ
            if request.args:
                cache_key += f"_args_{hash(frozenset(request.args.items()))}"

            # Пытаемся получить из кэша
            cached_response = cache.get(cache_key)
            if cached_response is not None and not app.debug:
                return cached_response

            # Выполняем функцию
            response = make_response(f(*args, **kwargs))

            # Кэшируем только успешные GET ответы
            if request.method == 'GET' and response.status_code == 200:
                cache.set(cache_key, response, timeout=timeout)

            return response

        return decorated_function

    return decorator


ALLOWED_IPS_MAINTENANCE = ['2.26.2.163', '2.26.2.164', '144.31.203.180',
                           '201.58.181.127', '127.0.0.1', '::1']


def contains_unsupported_chars(text):
    """
    Возвращает True, если в строке есть символы, не помещающиеся в 3 байта UTF-8
    (например, эмодзи). MySQL с charset utf8 (utf8mb3) их не примет.
    """
    if not text:
        return False
    for ch in text:
        if ord(ch) > 0xFFFF:  # всё, что выше Basic Multilingual Plane
            return True
    return False


# Фильтр для форматирования времени в Минской временной зоне
@app.template_filter('minsk_time')
def minsk_time_filter(dt):
    if dt is None:
        return ""
    minsk_tz = pytz.timezone('Europe/Minsk')
    if dt.tzinfo is None:
        dt = pytz.utc.localize(dt)
    minsk_dt = dt.astimezone(minsk_tz)
    return minsk_dt.strftime('%d.%m.%Y %H:%M')


@app.template_filter('minsk_time_full')
def minsk_time_full_filter(dt):
    if dt is None:
        return ""
    minsk_tz = pytz.timezone('Europe/Minsk')
    if dt.tzinfo is None:
        dt = pytz.utc.localize(dt)
    minsk_dt = dt.astimezone(minsk_tz)
    return minsk_dt.strftime('%d.%m.%Y %H:%M:%S')


# Security extensions
csrf = CSRFProtect()
csrf.init_app(app)

# Initialize extensions
init_db(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'auth.login'
login_manager.login_message = 'Пожалуйста, войдите для доступа к этой странице.'


@login_manager.unauthorized_handler
def _unauthorized():
    """Для API — JSON 401, для страниц — привычный редирект на /login."""
    if request.path.startswith('/api/') or request.is_json:
        return jsonify({'success': False, 'message': 'Требуется вход.'}), 401
    return redirect(url_for('auth.login', next=request.path))


#
# @login_manager.user_loader
# def load_user(user_id):
#     try:
#         return session_manager.handle_db_operation(
#             lambda: User.query.get(int(user_id))
#         )
#     except Exception as e:
#         current_app.logger.error(f"Error loading user {user_id}: {str(e)}")
#         return None
@login_manager.user_loader
def load_user(user_id):
    """Безопасная загрузка пользователя с полной обработкой ошибок"""
    try:
        # Детальная проверка и очистка user_id
        if user_id is None:
            return None

        # Преобразуем в строку для безопасной проверки
        user_id_str = str(user_id).strip()

        # Проверяем все возможные варианты "невалидных" значений
        invalid_values = ['none', 'null', 'undefined', 'nan', '']
        if user_id_str.lower() in invalid_values:
            return None

        # Проверяем, что это число
        if not user_id_str.isdigit():
            current_app.logger.warning(f"Non-numeric user_id: {user_id_str}")
            return None

        # Преобразуем в int
        user_id_int = int(user_id_str)

        # Проверяем диапазон
        if user_id_int <= 0:
            current_app.logger.warning(f"Invalid user_id range: {user_id_int}")
            return None

        # Простой запрос к БД
        user = User.query.get(user_id_int)

        # Проверяем, не удален ли пользователь
        if user and user.is_deleted:
            return None

        return user

    except (ValueError, TypeError) as e:
        current_app.logger.warning(f"Value error loading user {user_id}: {str(e)}")
        return None
    except Exception as e:
        current_app.logger.error(f"Unexpected error loading user {user_id}: {str(e)}")
        return None


# Register blueprints
app.register_blueprint(auth)
app.register_blueprint(admin)
# Локальное файловое хранилище (бывший внешний S3 storage-623.s3hoster.by —
# хост больше не существует в DNS). Файлы сохраняются в static/s3/<bucket>/
# и раздаются по URL /static/s3/<bucket>/<имя файла>.
S3_BUCKET = 'wngs'


def save_to_storage(file_obj, filename):
    """Сохраняет файл в локальное хранилище, возвращает публичный URL."""
    storage_dir = os.path.join(app.static_folder, 's3', S3_BUCKET)
    os.makedirs(storage_dir, exist_ok=True)
    path = os.path.join(storage_dir, filename)
    file_obj.save(path)
    return f"/static/s3/{S3_BUCKET}/{filename}"


@app.before_request
def ensure_clean_session():
    """Обеспечивает чистую сессию перед каждым запросом"""
    try:
        # Простая очистка вместо сложной логики
        if db.session.is_active:
            db.session.rollback()
    except Exception as e:
        current_app.logger.warning(f"Session cleanup failed: {str(e)}")


@app.before_request
def assign_request_id():
    """Присваивает каждому запросу request_id (трекинг/брандмауэр).

    ID уходит в ответ (X-Request-ID) и в Redis-лог запросов — по нему можно
    найти конкретный запрос в админке (раздел «Запросы»).
    """
    try:
        from requestlog import start_request
        start_request()
    except Exception as e:
        current_app.logger.warning(f"request_id assign failed: {str(e)}")


@app.after_request
def track_request(response):
    """X-Request-ID + запись запроса в лог (IP, пользователь, статус, время)."""
    try:
        from requestlog import finish_request
        finish_request(response)
    except Exception as e:
        current_app.logger.warning(f"request tracking failed: {str(e)}")
    return response


@app.before_request
def log_page_view():
    """Логирование просмотра страниц (фоновое, не блокирует запрос).

    Раньше каждый запрос синхронно делал commit в БД — из-за этого
    страницы грузились дольше. Теперь запись уходит в очередь.
    """
    try:
        # Пропускаем статические файлы и служебные эндпоинты
        if request.path.startswith('/static/') or request.path.startswith('/_'):
            return

        # Пропускаем API эндпоинты (они логируются отдельно)
        if request.path.startswith('/api/'):
            return

        from logger import log_page_view_async

        page_info = f"Просмотр страницы: {request.path}"
        if request.args:
            page_info += f", параметры: {dict(request.args)}"

        if current_user.is_authenticated:
            log_page_view_async(current_user, "PAGE_VIEW", page_info)
        else:
            log_page_view_async(None, "PAGE_VIEW_ANONYMOUS", page_info)
    except Exception as e:
        # Не прерываем запрос если логирование не удалось
        current_app.logger.error(f"Failed to log page view: {str(e)}")


@app.before_request
def gentle_session_security():
    """ЛОЯЛЬНАЯ защита сессий - не блокирует пользователей"""
    try:
        # Инициализация безопасности
        session_security.init_session_security()

        # ЛОЯЛЬНАЯ проверка безопасности
        if not session_security.validate_session_security():
            # ТОЛЬКО для аутентифицированных пользователей
            if current_user.is_authenticated:
                # ЛОЯЛЬНО: только логируем, НЕ разлогиниваем
                current_app.logger.info(
                    f"Session security check failed for user {current_user.id}, "
                    f"but allowing continuation"
                )
                # Можно добавить мягкое уведомление
                if not session.get('security_warning_shown'):
                    flash(
                        'Обнаружены небольшие несоответствия в сессии. Пожалуйста, перелогиньтесь при возникновении проблем.',
                        'info')
                    session['security_warning_shown'] = True

        # ЛОЯЛЬНЫЕ ограничения сессий
        session_security.enforce_session_limits()

    except Exception as e:
        # ЛОЯЛЬНО: при ошибках безопасности просто логируем и продолжаем
        current_app.logger.error(f"Error in session security: {str(e)}")
        # НЕ блокируем пользователя!


app.config.update(
    # Безопасность сессий
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=True,  # True в production с HTTPS
    SESSION_COOKIE_SAMESITE='Lax',

    # Безопасность Remember Me
    REMEMBER_COOKIE_HTTPONLY=True,
    REMEMBER_COOKIE_SECURE=False,  # True в production
    REMEMBER_COOKIE_DURATION=timedelta(days=7),

    # Защита от CSRF
    WTF_CSRF_TIME_LIMIT=3600
)


@app.after_request
def set_static_cache_headers(response):
    """Кэширование статики: браузер не перезапрашивает неизменённые файлы.

    Для CSS/JS короткий TTL + ETag: при неизменном файле сервер отдаёт 304
    (тело не передаётся), а правки подхватываются максимум через 10 минут.
    """
    if request.path.startswith('/static/'):
        if request.path.endswith(('.css', '.js')):
            response.headers['Cache-Control'] = 'public, max-age=600'
        else:
            response.headers['Cache-Control'] = 'public, max-age=604800'
    elif response.mimetype and response.mimetype.startswith('text/html'):
        # HTML нельзя кэшировать: форма содержит CSRF-токен сессии, и страница
        # из кэша браузера даёт ошибку «CSRF tokens do not match».
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
    return response


@app.after_request
def set_global_cookies_after(response):
    """Установка отсутствующих cookie в каждом ответе"""
    # Пропускаем статические файлы
    if request.path.startswith('/static') or request.path.startswith('/_ft'):
        return response

    # Проверяем и устанавливаем все cookie
    if not request.cookies.get('SoftStream-Server'):
        response.set_cookie('SoftStream-Server',
                            value='BY-Central1-s',
                            max_age=365 * 24 * 60 * 60,
                            secure=True,
                            httponly=True,
                            samesite='Lax')

    if not request.cookies.get('SoftStream-Database'):
        response.set_cookie('SoftStream-Database',
                            value='BY-Central1-Ds',
                            max_age=365 * 24 * 60 * 60,
                            secure=True,
                            httponly=True,
                            samesite='Lax')

    if not request.cookies.get('SoftStream-EMOE'):
        response.set_cookie('SoftStream-EMOE',
                            value='Sergei Nikitko - t.me/sergei_nikitka ||| Alexei Vahrushev - t.me/alexvhvhvhrushev',
                            max_age=365 * 24 * 60 * 60,
                            secure=True,
                            httponly=True,
                            samesite='Lax')

    return response


@app.after_request
def set_security_headers(response):
    """Базовые security-заголовки."""
    # Не даём странице встраиваться в чужие фреймы (кликджекинг)
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    # Браузер не должен угадывать MIME-тип
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    # Не отдавать referer на чужие сайты
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    # Запрет старых insecure-подключений
    response.headers.setdefault('X-Permitted-Cross-Domain-Policies', 'none')
    return response


@app.teardown_appcontext
def shutdown_session(exception=None):
    """Корректное закрытие сессии в конце запроса"""
    try:
        if exception:
            db.session.rollback()
        else:
            db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error during session teardown: {str(e)}")
    finally:
        db.session.remove()


# Context processor to make config available in templates
@app.context_processor
def inject_config():
    return dict(config=app.config, version=app.config.get('VERSION', '0.13.1'))



# CSRF token injectionw
@app.after_request
def inject_csrf_token(response):
    response.set_cookie('csrf_token', generate_csrf())
    return response


@app.errorhandler(503)
def service_unavailable_error(error):
    """Обработчик ошибок сервиса недоступен"""
    if request.path.startswith('/api/'):
        return jsonify({
            'success': False,
            'message': 'Сервис временно недоступен',
            'retry_available': True
        }), 503

    return render_template('errors/retry_page.html',
                           remaining_time=3,
                           function_name='global_service',
                           max_retries=3,
                           current_attempt=1), 503


@app.errorhandler(500)
def internal_server_error(error):
    """Единый обработчик внутренних ошибок сервера (API + HTML)."""
    # Всегда пробуем откатить транзакцию
    try:
        db.session.rollback()
    except Exception:
        pass

    # Логируем с полным трейсбеком
    current_app.logger.error("Internal Server Error", exc_info=error)

    if request.path.startswith('/api/'):
        return jsonify({
            'success': False,
            'message': 'Внутренняя ошибка сервера'
        }), 500

    return render_template('errors/500.html'), 500

ALLOWED_IPS = ['2.26.2.163', '2.26.2.164', '144.31.203.180',
               '201.58.181.127', '127.0.0.1', '::1']  # всегда разрешены (сервер + штатные IP)
ALLOWED_COUNTRIES = ['BY', 'RU', 'LV']


def get_client_ip():
    """Получение реального IP клиента с учётом прокси (X-Forwarded-For)"""
    forwarded = request.headers.get('X-Forwarded-For')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.remote_addr


def get_country_code(ip):
    """
    Определение кода страны по IP через ip-api.com с кэшированием на 24 часа.
    Возвращает None при ошибке или невозможности определить.
    """
    # Для локальных и служебных адресов считаем, что страна «Беларусь» (пропустить локальные запросы)
    if ip in ('127.0.0.1', 'localhost') or ip.startswith(('192.168.', '10.', '172.16.')):
        return 'BY'

    cache_key = f'geo_{ip}'
    cached = cache.get(cache_key)
    if cached is not None:
        # '__UNKNOWN__' — закэшированный результат «не определено»
        return None if cached == '__UNKNOWN__' else cached

    try:
        resp = requests.get(f'http://ip-api.com/json/{ip}?fields=status,countryCode', timeout=2)
        if resp.status_code == 200:
            data = resp.json()
            if data.get('status') == 'success':
                code = data.get('countryCode')
                cache.set(cache_key, code or '__UNKNOWN__', timeout=86400)  # кэш на 24 часа
                return code
    except Exception as e:
        current_app.logger.error(f"GeoIP lookup error for {ip}: {str(e)}")

    # Кэшируем и неудачу, чтобы не дёргать внешний API на каждом запросе
    # (иначе cache.get(None) всегда считается промахом)
    cache.set(cache_key, '__UNKNOWN__', timeout=600)  # неудачи — на 10 минут
    return None


@app.before_request
def restrict_by_ip_and_country():
    """Главный фильтр: разрешены только IP из белого списка или стран BY/RU/LV."""
    # Не блокируем статику, страницы ошибок и health‑проверки
    if (request.path.startswith('/static/') or
            request.path in ('/error/region-blocked', '/ip-blocked', '/health', '/health/detailed',
                             '/health/liveness', '/health/readiness')):
        return

    client_ip = get_client_ip()

    # 1. Белый список IP
    if client_ip in ALLOWED_IPS:
        return

    # 2. Определение страны
    country = get_country_code(client_ip)

    if country is None:
        # Внешний GeoIP-сервис недоступен — не блокируем всех подряд,
        # а пропускаем запрос (fail-open) и пишем предупреждение.
        current_app.logger.warning(
            f"GeoIP lookup failed for {client_ip} — access allowed (fail-open)")
        return

    if country not in ALLOWED_COUNTRIES:
        current_app.logger.warning(f"Blocked access from IP {client_ip} (country: {country})")
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'Доступ с вашего региона ограничен'}), 451
        return render_template('errors/451.html'), 451


@app.context_processor
def utility_processor():
    def can_manage_user(target_user):
        if not current_user.is_authenticated:
            return False
        return current_user.can_manage_user(target_user)

    def is_root():
        if not current_user.is_authenticated:
            return False
        return current_user.is_root()

    def is_admin():
        if not current_user.is_authenticated:
            return False
        return current_user.is_admin()

    return dict(
        can_manage_user=can_manage_user,
        is_root=is_root,
        is_admin=is_admin
    )


# Server status check middleware
@app.before_request
def check_server_status():
    server_admin = app.config['SERVER_ADMIN']
    server_reason = app.config['SERVER_REASON']
    server_comment = app.config['SERVER_COM']
    admin_rank = app.config['ADMIN_RANK']
    show_admin = app.config['ADMIN_SHOW']

    # Разрешаем статические файлы и страницу server-unavailable
    if request.path.startswith('/static') or request.path == '/server-unavailable':
        return

    # Разрешаем health-проверки
    if request.path in ['/health', '/health/detailed', '/health/liveness', '/health/readiness']:
        return

    # Если сервер работает – пропускаем
    if app.config['STATUS_SERVER']:
        return

    # Сервер выключен (техработы)
    client_ip = get_client_ip()  # предполагаем, что функция get_client_ip уже есть выше в коде

    # Разрешаем доступ только из специальных IP
    if client_ip in ALLOWED_IPS_MAINTENANCE:
        return  # пропускаем

    # Все остальные получают страницу "сервер недоступен"
    return render_template('server_off.html',
                           reason=server_reason,
                           admin=server_admin,
                           comment=server_comment,
                           admin_rank=admin_rank,
                           show_admin=show_admin), 503


# Error handlers
@app.errorhandler(404)
def not_found_error(error):
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': 'Ресурс не найден'}), 404
    return render_template('errors/404.html'), 404


@app.errorhandler(403)
def forbidden_error(error):
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403
    return render_template('errors/403.html'), 403


@app.errorhandler(400)
def bad_request_error(error):
    """Дружелюбная обработка ошибки CSRF вместо голой страницы «Bad Request».

    Токен не совпадает, если страница была открыта из кэша/бэкфварда или
    сессия истекла — просто перезагружаем форму со свежим токеном.
    """
    description = getattr(error, 'description', '') or ''
    is_csrf = 'CSRF' in description or 'csrf' in str(error).lower()

    if request.path.startswith('/api/') or request.headers.get('X-RequestedWith') == 'XMLHttpRequest' \
            or request.accept_mimetypes.best == 'application/json':
        message = ('Сессия устарела. Обновите страницу и повторите попытку.'
                   if is_csrf else 'Некорректный запрос')
        return jsonify({'success': False, 'message': message}), 400

    if is_csrf:
        flash('Сессия устарела — форма обновлена, отправьте данные ещё раз.', 'warning')
        # Редирект на GET даёт страницу со свежим CSRF-токеном
        target = request.referrer if request.referrer and request.referrer.startswith(request.host_url) \
            else request.url
        return redirect(target), 302

    return render_template('errors/400.html'), 400


@app.errorhandler(413)
def too_large_error(error):
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': 'Файл слишком большой'}), 413
    return render_template('errors/413.html'), 413


# Audio file redirection
@app.route('/_ft/sound/<filename>')
def serve_audio(filename):
    return redirect(url_for('static', filename=f'audio/songs/{filename}'))


# Server unavailable page
@app.route('/server-unavailable')
def server_unavailable():
    return render_template('server_off.html'), 503


# Health check endpoint
@app.route('/health')
def health_check():
    return jsonify({'status': 'ok', 'server_available': app.config['STATUS_SERVER']})


# Функция для получения текущего времени в Минске
def get_minsk_time():
    minsk_tz = pytz.timezone('Europe/Minsk')
    return datetime.now(minsk_tz)


def is_anketa_available(anketa_number):
    """Проверяет доступность анкеты по датам с поддержкой большего количества анкет"""
    try:
        if anketa_number == 1:
            start_str = app.config['ANKETA_ONE_START']
            stop_str = app.config['ANKETA_ONE_STOP']
        elif anketa_number == 2:
            start_str = app.config['ANKETA_TWO_START']
            stop_str = app.config['ANKETA_TWO_STOP']
        elif anketa_number == 3:
            start_str = app.config['ANKETA_THREE_START']
            stop_str = app.config['ANKETA_THREE_STOP']
        elif anketa_number == 4:
            start_str = app.config['ANKETA_FOUR_START']
            stop_str = app.config['ANKETA_FOUR_STOP']
        elif anketa_number == 5:
            start_str = app.config['ANKETA_FIVE_START']
            stop_str = app.config['ANKETA_FIVE_STOP']
        elif anketa_number == 6:
            start_str = app.config['ANKETA_SIX_START']
            stop_str = app.config['ANKETA_SIX_STOP']
        else:
            return False

        # Парсим даты
        start_date = datetime.strptime(start_str, '%d.%m.%Y').date()
        stop_date = datetime.strptime(stop_str, '%d.%m.%Y').date()

        # Текущая дата в Минске
        minsk_tz = pytz.timezone('Europe/Minsk')
        current_date = datetime.now(minsk_tz).date()

        return start_date <= current_date <= stop_date

    except Exception as e:
        app.logger.error(f"Error checking anketa availability: {str(e)}")
        return False


# Main routes
@app.route('/')
@cache_page(timeout=3)  # 1 минут
def index():
    try:
        # Получаем FAQ из API
        # response = requests.get('https://adp.wngs.by/api/zubr_web/FAQ/')
        # if response.status_code == 200:
        #     faqs = response.json()
        # else:
        # Запасные вопросы если API недоступно
        faqs = [
            {"id": 1, "question": "Можно ли за лето приехать волонтером 2 раза?",
             "answer": "Льготно в «Крылья» можно попасть только один раз за лето, поэтому второй раз должен быть только за полную стоимость, которую можно либо перевести в волонтерский отряд, либо приобрести непосредственно перед сменой (в случае успешного прохождения школы волонтера). <br>Путевка от работы родителей тоже считается полной стоимостью."},
            {"id": 2,
             "question": "Могут ли волонтёры бывать на выездных мероприятиях в честь каких то праздников(в города/поселки например)",
             "answer": "Да. Иногда какую-то часть волонтеров отправляют в Наносы проводить экскурсию для иностранных гостей «Зубренка». Еще иногда помогают в организации Дня города в Мяделе.'."},
            {"id": 3, "question": "Что такого в крыльях что все туда рвутся?",
             "answer": "В «Крыльях» история, традиции, человечность, дружба и взаимопомощь. \n«Крылья» — это единый слаженный механизм, это люди. А люди там замечательные"},
            {"id": 4, "question": "Можно ли за лето приехать раза 2 волонтером?",
             "answer": "Да, можно. Но второй раз должен быть за полную стоимость. Льготно можно съездить один раз на учебную смену и один раз на летнюю. Однако это касается не только «Зубрёнка», но и остальных лагерей: школьных и обычныхПоходив в школьный лагерь летом, в «Крылья» вы сможете приехать только за полную стоимость."},
            {"id": 5,
             "question": "Туда нужно благодарственное письмо? и с какого класса можно туда попасть? я например, заканчиваю 7",
             "answer": "Нет, благодарственное письмо не обязательно. Попасть можно после 9-10 класса. После 11 класса только за полную стоимость. Если вам уже есть 18 лет, то вы не можете поехать. Если 18 лет исполняется на смене, то можете. После 8 класса можно попробовать. Но шансы попасть будут больше на 1-2 летнюю."},
            {"id": 6,
             "question": "Будут ли пересекаться крылья с солнышками? и волонтеры могут быть на ночной,как бы это тупо не звучало??",
             "answer": "Да, пересекаться будут. Ночными быть не могут. Волонтерский отряд такой же как и все обычные отряды, просто с особой деятельностью. "},
            {"id": 7, "question": "Мы живём как и обычные отряды только все организационные вопросы на нас?",
             "answer": "В общем и целом, да)"},
            {"id": 8,
             "question": "Что нужно покупать волонтеру самому? оранжевый верх одежды, рация? Всегда ли нужно ходить в оранжевых майках?",
             "answer": "Оранжевые майки вы покупаете сами. В них волонтеры обязаны быть на торжественных мероприятиях и по желанию в течение дня. Иногда не позволяет погода их надеть, иногда хочется выйти на дискотеку в чем-то другом. Не обязательно ходить в оранжевой майке 24/7, однако для нас носить оранжевую майку — это гордость и очень приятно) Поэтому большую часть смены мы в них"},
            {"id": 9, "question": "Телефоны у крыльев в таком же порядке , как и у остальных отрядов?",
             "answer": "Да. В таком же)"}
        ]
    except Exception as e:
        print(f"Error fetching FAQ: {e}")
        faqs = []

    return render_template('index.html', faqs=faqs)


@app.route('/about')
def about():
    audio_messages = AudioMessage.query.filter_by(is_active=True).order_by(AudioMessage.order).all()

    return render_template('about.html', audio_messages=audio_messages)


@app.route('/archive')
def archive():
    audio_messages = AudioMessage.query.filter_by(is_active=True).order_by(AudioMessage.order).all()

    return render_template('archive.html', audio_messages=audio_messages)


@app.route('/songs')
@cache_page(timeout=60)  # 1 минут
def songs():
    songs_list = Song.query.filter_by(is_active=True).order_by(Song.order).all()

    return render_template('songs.html', songs=songs_list)


@app.route('/api/admin/clear-cache', methods=['POST'])
@login_required
@admin_required
def api_clear_cache():
    """Очистка всего кэша"""
    try:
        cache.clear()
        log_user_action(current_user, "CACHE_CLEAR", "Полная очистка кэша")
        return jsonify({'success': True, 'message': 'Кэш успешно очищен'})
    except Exception as e:
        current_app.logger.error(f"Error clearing cache: {str(e)}")
        return jsonify({'success': False, 'message': f'Ошибка: {str(e)}'})


@app.route('/api/admin/cache-stats')
@login_required
@admin_required
def api_cache_stats():
    """Статистика кэша"""
    try:
        # Для SimpleCache можно получить базовую статистику
        stats = {
            'type': 'SimpleCache',
            'status': 'active'
        }
        return jsonify({'success': True, 'stats': stats})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


# @app.route('/profile')
# @login_required
# @check_account_active
# def profile():
#     log_user_action(current_user, "VISIT_PROFILE", "Посещение личного кабинета")
#
#     # Проверяем доступность анкет
#     anketa_one_available = is_anketa_available(1)
#     anketa_two_available = is_anketa_available(2)
#     anketa_three_available = is_anketa_available(3)
#     anketa_four_available = is_anketa_available(4)
#
#     # Получаем даты для отображения в профиле
#     anketa_dates = {
#         'one_start': app.config['ANKETA_ONE_START'],
#         'one_stop': app.config['ANKETA_ONE_STOP'],
#         'two_start': app.config['ANKETA_TWO_START'],
#         'two_stop': app.config['ANKETA_TWO_STOP'],
#         'three_start': app.config['ANKETA_THREE_START'],
#         'three_stop': app.config['ANKETA_THREE_STOP'],
#         'four_start': app.config['ANKETA_FOUR_START'],
#         'four_stop': app.config['ANKETA_FOUR_STOP']
#     }
#
#     return render_template('profile.html',
#                            anketa_one_available=anketa_one_available,
#                            anketa_two_available=anketa_two_available,
#                            anketa_three_available=anketa_three_available,
#                            anketa_four_available=anketa_four_available,
#                            anketa_dates=anketa_dates)
@app.route('/profile')
@login_required
@check_account_active
def profile():
    log_user_action(current_user, "VISIT_PROFILE", "Посещение нового профиля")
    first_stage_passed = current_user.has_passed_first_stage() if hasattr(current_user,
                                                                          'has_passed_first_stage') else False
    # Проверяем доступность анкет
    anketa_one_available = is_anketa_available(1)
    anketa_two_available = is_anketa_available(2)
    anketa_three_available = is_anketa_available(3)
    anketa_four_available = is_anketa_available(4)
    anketa_five_available = is_anketa_available(5)

    # Получаем даты для отображения в профиле
    anketa_dates = {
        'one_start': app.config['ANKETA_ONE_START'],
        'one_stop': app.config['ANKETA_ONE_STOP'],
        'two_start': app.config['ANKETA_TWO_START'],
        'two_stop': app.config['ANKETA_TWO_STOP'],
        'three_start': app.config['ANKETA_THREE_START'],
        'three_stop': app.config['ANKETA_THREE_STOP'],
        'four_start': app.config['ANKETA_FOUR_START'],
        'four_stop': app.config['ANKETA_FOUR_STOP'],
        'five_start': app.config['ANKETA_FIVE_START'],
        'five_stop': app.config['ANKETA_FIVE_STOP']
    }
    latest_anketa = AnketaResponse.query.filter_by(user_id=current_user.id).order_by(
        AnketaResponse.submitted_at.desc()).first()
    first_stage_status = latest_anketa.status if latest_anketa else None
    rejection_reason = latest_anketa.rejection_reason if latest_anketa else None
    # app.py, внутри функции profile, перед render_template
    user_shifts = [sp.shift_number for sp in ShiftParticipant.query.filter_by(user_id=current_user.id).all()]
    # Получаем результат теста если пройден
    test_result = None
    if current_user.test_completed:
        test_result = UserTestAttempt.query.filter_by(
            user_id=current_user.id,
            is_finished=True
        ).order_by(UserTestAttempt.completed_at.desc()).first()

    # Используем новый шаблон профиля
    return render_template('profile_new.html',
                           anketa_one_available=anketa_one_available,
                           anketa_two_available=anketa_two_available,
                           anketa_three_available=anketa_three_available,
                           anketa_four_available=anketa_four_available,
                           anketa_five_available=anketa_five_available,
                           anketa_dates=anketa_dates, first_stage_passed=first_stage_passed,
                           first_stage_status=first_stage_status,
                           rejection_reason=rejection_reason,
                           test_result=test_result, user_shift_numbers=user_shifts)


@app.route('/profile/login-history')
@login_required
@check_account_active
def profile_login_history():
    """Страница истории входов пользователя"""
    log_user_action(current_user, "VISIT_LOGIN_HISTORY", "Просмотр истории входов")
    return render_template('login_history.html')


@app.route('/anketa')
@login_required
@check_account_active
def anketa():
    # Проверка доступности анкеты по датам
    if not is_anketa_available(1):
        return render_template('errors/anketa_not_available.html',
                               anketa_number=1,
                               message="Первая анкета в данный момент недоступна")

    if current_user.anketa_completed:
        return render_template('errors/anketa_completed.html')

    token = request.args.get('token')
    if not token:
        return render_template('errors/invalid_token.html')

    one_time_token = OneTimeToken.query.filter_by(token=token, used=False).first()
    if not one_time_token or one_time_token.user_id != current_user.id or one_time_token.expires_at < datetime.utcnow():
        return render_template('errors/invalid_token.html')

    form = CustomAnketaForm()
    form.first_name.data = current_user.first_name
    form.last_name.data = current_user.last_name
    form.city.data = current_user.city

    log_user_action(current_user, "ANKETA_START", "Начало заполнения основной анкеты")

    return render_template('custom_anketa.html', form=form, token=token)


@app.route('/second-anketa')
@login_required
@check_account_active
def second_anketa():
    # Проверка доступности анкеты по датам
    if not is_anketa_available(2):
        return render_template('errors/anketa_not_available.html',
                               anketa_number=2,
                               message="Вторая анкета в данный момент недоступна")

    if current_user.second_anketa_completed:
        return render_template('errors/anketa_completed.html')

    token = request.args.get('token')
    if not token:
        return render_template('errors/invalid_token.html')
    latest_anketa = AnketaResponse.query.filter_by(user_id=current_user.id).order_by(
        AnketaResponse.submitted_at.desc()).first()
    if latest_anketa and latest_anketa.status == 'rejected':
        flash('Ваша основная анкета отклонена, дальнейшие задания недоступны.', 'danger')
        return redirect(url_for('profile'))
    one_time_token = OneTimeToken.query.filter_by(token=token, used=False, token_type='second_anketa').first()
    if not one_time_token or one_time_token.user_id != current_user.id or one_time_token.expires_at < datetime.utcnow():
        return render_template('errors/invalid_token.html')

    form = SecondAnketaForm()
    log_user_action(current_user, "SECOND_ANKETA_START", "Начало заполнения второй анкеты")

    return render_template('second_anketa.html', form=form, token=token)


@app.route('/third-anketa')
@login_required
@check_account_active
def third_anketa():
    # Проверка доступности анкеты по датам
    if not is_anketa_available(3):
        return render_template('errors/anketa_not_available.html',
                               anketa_number=3,
                               message="Третья анкета в данный момент недоступна")

    # Проверяем, что основная анкета заполнена
    if not current_user.anketa_completed:
        return render_template('errors/anketa_previous_required.html',
                               previous_anketa=1,
                               message="Сначала необходимо заполнить основную анкету")

    # Проверяем, что задание 2 выполнено
    if not current_user.second_anketa_completed:
        return render_template('errors/anketa_previous_required.html',
                               previous_anketa=2,
                               message="Сначала необходимо выполнить задание 2")
    latest_anketa = AnketaResponse.query.filter_by(user_id=current_user.id).order_by(
        AnketaResponse.submitted_at.desc()).first()
    if latest_anketa and latest_anketa.status == 'rejected':
        flash('Ваша основная анкета отклонена, дальнейшие задания недоступны.', 'danger')
        return redirect(url_for('profile'))
    if current_user.third_anketa_completed:
        return render_template('errors/anketa_completed.html')

    token = request.args.get('token')
    if not token:
        return render_template('errors/invalid_token.html')

    one_time_token = OneTimeToken.query.filter_by(token=token, used=False, token_type='third_anketa').first()
    if not one_time_token or one_time_token.user_id != current_user.id or one_time_token.expires_at < datetime.utcnow():
        return render_template('errors/invalid_token.html')

    form = ThirdAnketaForm()
    log_user_action(current_user, "THIRD_ANKETA_START", "Начало заполнения третьей анкеты")

    return render_template('third_anketa.html', form=form, token=token)


@app.route('/fourth-anketa')
@login_required
@check_account_active
def fourth_anketa():
    # Проверка доступности анкеты по датам
    if not is_anketa_available(4):
        return render_template('errors/anketa_not_available.html',
                               anketa_number=4,
                               message="Четвертая анкета (сочинение) в данный момент недоступна")

    # Проверяем, что основная анкета заполнена
    if not current_user.anketa_completed:
        return render_template('errors/anketa_previous_required.html',
                               previous_anketa=1,
                               message="Сначала необходимо заполнить основную анкету")
    latest_anketa = AnketaResponse.query.filter_by(user_id=current_user.id).order_by(
        AnketaResponse.submitted_at.desc()).first()
    if latest_anketa and latest_anketa.status == 'rejected':
        flash('Ваша основная анкета отклонена, дальнейшие задания недоступны.', 'danger')
        return redirect(url_for('profile'))
    # Проверяем, что задание 3 выполнено
    if not current_user.third_anketa_completed:
        return render_template('errors/anketa_previous_required.html',
                               previous_anketa=3,
                               message="Сначала необходимо выполнить задание 3")

    if current_user.fourth_anketa_completed:
        return render_template('errors/anketa_completed.html')

    token = request.args.get('token')
    if not token:
        return render_template('errors/invalid_token.html')

    one_time_token = OneTimeToken.query.filter_by(token=token, used=False, token_type='fourth_anketa').first()
    if not one_time_token or one_time_token.user_id != current_user.id or one_time_token.expires_at < datetime.utcnow():
        return render_template('errors/invalid_token.html')

    form = FourthAnketaForm()
    log_user_action(current_user, "FOURTH_ANKETA_START", "Начало заполнения четвертой анкеты (сочинение)")

    return render_template('fourth_anketa.html', form=form, token=token)


# Эндпоинт для обратной связи
@app.route('/api/feedback', methods=['POST'])
@login_required
@check_account_active
def submit_feedback():
    try:
        data = request.get_json()

        required_fields = ['subject', 'message', 'email']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Заполните поле: {field}'}), 400

        app.logger.info(f"Feedback from {current_user.username} ({data['email']}): {data['subject']}")
        app.logger.info(f"Message: {data['message']}")

        log_user_action(current_user, "FEEDBACK_SENT", f"Тема: {data['subject']}")

        return jsonify({
            'success': True,
            'message': 'Сообщение отправлено администрации. Мы ответим вам в ближайшее время.'
        })

    except Exception as e:
        app.logger.error(f"Error processing feedback: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при отправке сообщения'}), 500


# ==================== ОЦЕНКА АНКЕТ (ОДИН БАЛЛ 0-10) ====================

@app.route('/api/admin/update-main-anketa-ball', methods=['POST'])
@login_required
@check_account_active
def update_main_anketa_ball():
    """Оценка основной анкеты одним баллом 0-10"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        anketa_id = data.get('anketa_id')
        ball = data.get('ball', 0)

        if not anketa_id:
            return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400

        if not isinstance(ball, int) or ball < 0 or ball > 10:
            return jsonify({'success': False, 'message': 'Балл должен быть целым числом от 0 до 10'}), 400

        anketa = db.session.get(AnketaResponse, anketa_id)
        if not anketa:
            return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404

        anketa.ball = ball
        anketa.status = 'evaluated'
        anketa.evaluated_at = get_minsk_time()

        db.session.commit()

        app.logger.info(f"Admin {current_user.username} updated main anketa {anketa_id} ball: {ball}/10")
        log_user_action(current_user, "MAIN_ANKETA_EVALUATED", f"Основная анкета #{anketa_id} оценена: {ball}/10")

        return jsonify({'success': True, 'message': 'Оценка сохранена'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error updating main anketa ball: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


@app.route('/api/admin/update-second-anketa-ball', methods=['POST'])
@login_required
@check_account_active
def update_second_anketa_ball():
    """Оценка второй анкеты одним баллом 0-10"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        anketa_id = data.get('anketa_id')
        ball = data.get('ball', 0)

        if not anketa_id:
            return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400

        if not isinstance(ball, int) or ball < 0 or ball > 10:
            return jsonify({'success': False, 'message': 'Балл должен быть целым числом от 0 до 10'}), 400

        anketa = db.session.get(SecondAnketaResponse, anketa_id)
        if not anketa:
            return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404

        anketa.ball = ball
        anketa.status = 'evaluated'
        anketa.evaluated_at = get_minsk_time()

        db.session.commit()

        app.logger.info(f"Admin {current_user.username} updated second anketa {anketa_id} ball: {ball}/10")
        log_user_action(current_user, "SECOND_ANKETA_EVALUATED", f"Вторая анкета #{anketa_id} оценена: {ball}/10")

        return jsonify({'success': True, 'message': 'Оценка сохранена'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error updating second anketa ball: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


@app.route('/api/admin/update-third-anketa-ball', methods=['POST'])
@login_required
@check_account_active
def update_third_anketa_ball():
    """Оценка третьей анкеты одним баллом 0-10"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        anketa_id = data.get('anketa_id')
        ball = data.get('ball', 0)

        if not anketa_id:
            return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400

        if not isinstance(ball, int) or ball < 0 or ball > 10:
            return jsonify({'success': False, 'message': 'Балл должен быть целым числом от 0 до 10'}), 400

        anketa = db.session.get(ThirdAnketaResponse, anketa_id)
        if not anketa:
            return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404

        anketa.ball = ball
        anketa.status = 'evaluated'
        anketa.evaluated_at = get_minsk_time()

        db.session.commit()

        app.logger.info(f"Admin {current_user.username} updated third anketa {anketa_id} ball: {ball}/10")
        log_user_action(current_user, "THIRD_ANKETA_EVALUATED", f"Третья анкета #{anketa_id} оценена: {ball}/10")

        return jsonify({'success': True, 'message': 'Оценка сохранена'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error updating third anketa ball: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


@app.route('/api/admin/update-fourth-anketa-ball', methods=['POST'])
@login_required
@check_account_active
def update_fourth_anketa_ball():
    """Оценка четвёртой анкеты одним баллом 0-10"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        anketa_id = data.get('anketa_id')
        ball = data.get('ball', 0)

        if not anketa_id:
            return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400

        if not isinstance(ball, int) or ball < 0 or ball > 10:
            return jsonify({'success': False, 'message': 'Балл должен быть целым числом от 0 до 10'}), 400

        anketa = db.session.get(FourthAnketaResponse, anketa_id)
        if not anketa:
            return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404

        anketa.ball = ball
        anketa.status = 'evaluated'
        anketa.evaluated_at = get_minsk_time()

        db.session.commit()

        app.logger.info(f"Admin {current_user.username} updated fourth anketa {anketa_id} ball: {ball}/10")
        log_user_action(current_user, "FOURTH_ANKETA_EVALUATED", f"Четвёртая анкета #{anketa_id} оценена: {ball}/10")

        return jsonify({'success': True, 'message': 'Оценка сохранена'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error updating fourth anketa ball: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


# @app.route('/api/admin/update-second-anketa-scores', methods=['POST'])
# @login_required
# @check_account_active
# def update_second_anketa_scores():
#     try:
#         if current_user.role not in ['admin', 'root']:
#             return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403
#
#         data = request.get_json()
#         anketa_id = data.get('anketa_id')
#         ball_1 = data.get('ball_1', 0)
#         ball_2 = data.get('ball_2', 0)
#         ball_3 = data.get('ball_3', 0)
#
#         if not anketa_id:
#             return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400
#
#         balls = [ball_1, ball_2, ball_3]
#         for ball in balls:
#             if ball < 0 or ball > 5:
#                 return jsonify({'success': False, 'message': 'Баллы должны быть от 0 до 5'}), 400
#
#         # anketa = SecondAnketaResponse.query.get(anketa_id)
#         anketa = db.session.get(SecondAnketaResponse, anketa_id)
#         if not anketa:
#             return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404
#
#         anketa.ball_1 = ball_1
#         anketa.ball_2 = ball_2
#         anketa.ball_3 = ball_3
#         anketa.status = 'evaluated'
#         anketa.evaluated_at = get_minsk_time()
#
#         db.session.commit()
#
#         app.logger.info(
#             f"Admin {current_user.username} updated second anketa {anketa_id} scores: {ball_1}, {ball_2}, {ball_3}")
#
#         log_user_action(current_user, "SECOND_ANKETA_EVALUATED",
#                         f"Анкета #{anketa_id} оценена: {ball_1}/{ball_2}/{ball_3}")
#
#         return jsonify({
#             'success': True,
#             'message': 'Баллы успешно обновлены'
#         })
#
#     except Exception as e:
#         db.session.rollback()
#         app.logger.error(f"Error updating second anketa scores: {str(e)}")
#         return jsonify({'success': False, 'message': 'Ошибка при обновлении баллов'}), 500
#
#
# @app.route('/api/admin/update-third-anketa-scores', methods=['POST'])
# @login_required
# @check_account_active
# def update_third_anketa_scores():
#     try:
#         if current_user.role not in ['admin', 'root']:
#             return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403
#
#         data = request.get_json()
#         anketa_id = data.get('anketa_id')
#         ball_1 = data.get('ball_1', 0)
#         # ball_2 = data.get('ball_2', 0)
#         # ball_3 = data.get('ball_3', 0)
#         # ball_4 = data.get('ball_4', 0)
#
#         if not anketa_id:
#             return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400
#
#         # balls = [ball_1, ball_2, ball_3, ball_4]
#         balls = [ball_1]
#         for ball in balls:
#             if ball < 0 or ball > 5:
#                 return jsonify({'success': False, 'message': 'Баллы должны быть от 0 до 5'}), 400
#
#         # anketa = ThirdAnketaResponse.query.get(anketa_id)
#         anketa = db.session.get(ThirdAnketaResponse, anketa_id)
#         if not anketa:
#             return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404
#
#         anketa.ball_1 = ball_1
#         # anketa.ball_2 = ball_2
#         # anketa.ball_3 = ball_3
#         # anketa.ball_4 = ball_4
#         anketa.status = 'evaluated'
#         anketa.evaluated_at = get_minsk_time()
#
#         db.session.commit()
#
#         # app.logger.info(
#         #     f"Admin {current_user.username} updated third anketa {anketa_id} scores: {ball_1}, {ball_2}, {ball_3}, {ball_4}")
#         app.logger.info(
#             f"Admin {current_user.username} updated third anketa {anketa_id} scores: {ball_1}")
#
#         # log_user_action(current_user, "THIRD_ANKETA_EVALUATED",
#         #                 f"Анкета #{anketa_id} оценена: {ball_1}/{ball_2}/{ball_3}/{ball_4}")
#         log_user_action(current_user, "THIRD_ANKETA_EVALUATED",
#                         f"Анкета #{anketa_id} оценена: {ball_1}")
#         return jsonify({
#             'success': True,
#             'message': 'Баллы успешно обновлены'
#         })
#
#     except Exception as e:
#         db.session.rollback()
#         app.logger.error(f"Error updating third anketa scores: {str(e)}")
#         return jsonify({'success': False, 'message': 'Ошибка при обновлении баллов'}), 500
#
#
# @app.route('/api/admin/update-fourth-anketa-scores', methods=['POST'])
# @login_required
# @check_account_active
# def update_fourth_anketa_scores():
#     try:
#         if current_user.role not in ['admin', 'root']:
#             return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403
#
#         data = request.get_json()
#         anketa_id = data.get('anketa_id')
#         ball_1 = data.get('ball_1', 0)
#         ball_2 = data.get('ball_2', 0)
#         ball_3 = data.get('ball_3', 0)
#         ball_4 = data.get('ball_4', 0)
#
#         if not anketa_id:
#             return jsonify({'success': False, 'message': 'ID анкеты обязателен'}), 400
#
#         balls = [ball_1, ball_2, ball_3, ball_4]
#         for ball in balls:
#             if ball < 0 or ball > 5:
#                 return jsonify({'success': False, 'message': 'Баллы должны быть от 0 до 5'}), 400
#
#         anketa = db.session.get(FourthAnketaResponse, anketa_id)
#         if not anketa:
#             return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404
#
#         anketa.ball_1 = ball_1
#         anketa.ball_2 = ball_2
#         anketa.ball_3 = ball_3
#         anketa.ball_4 = ball_4
#         anketa.status = 'evaluated'
#         anketa.evaluated_at = get_minsk_time()
#
#         db.session.commit()
#
#         app.logger.info(
#             f"Admin {current_user.username} updated fourth anketa {anketa_id} scores: {ball_1}, {ball_2}, {ball_3}, {ball_4}")
#
#         log_user_action(current_user, "FOURTH_ANKETA_EVALUATED",
#                         f"Анкета #{anketa_id} оценена: {ball_1}/{ball_2}/{ball_3}/{ball_4}")
#
#         return jsonify({
#             'success': True,
#             'message': 'Баллы успешно обновлены'
#         })
#
#     except Exception as e:
#         db.session.rollback()
#         app.logger.error(f"Error updating fourth anketa scores: {str(e)}")
#         return jsonify({'success': False, 'message': 'Ошибка при обновлении баллов'}), 500
@app.route('/offline')
def offline_page():
    return render_template('offline.html')


@app.route('/gallery')
@cache_page(timeout=60)  # 1 минут
def gallery():
    return render_template('gallery.html')


@app.route('/api/custom-anketa', methods=['POST'])
@login_required
@check_account_active
# @csrf.exempt

def submit_custom_anketa():
    try:
        # 1. ВСЕ ПРОВЕРКИ ДО НАЧАЛА ТРАНЗАКЦИИ
        # Прочитаем JSON ровно один раз и будем его переиспользовать
        json_data = request.get_json(silent=True) or {}

        # сначала пытаемся взять токен из query string, затем из тела
        token = request.args.get('token') or json_data.get('one_time_token')

        if not token:
            app.logger.warning("No token provided in custom anketa submission")
            return jsonify({'success': False, 'message': 'Токен обязателен'}), 400

        app.logger.info(f"Processing custom anketa with token: {token}")

        # Проверяем токен БЕЗ блокировки
        one_time_token = OneTimeToken.query.filter_by(token=token, used=False).first()
        if not one_time_token:
            app.logger.warning(f"Invalid token: {token}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        if one_time_token.expires_at < datetime.utcnow():
            app.logger.warning(f"Expired token: {token}")
            return jsonify({'success': False, 'message': 'Токен просрочен'}), 400

        if one_time_token.user_id != current_user.id:
            app.logger.warning(
                f"Token user mismatch: token user {one_time_token.user_id}, current user {current_user.id}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        # используем ранее полученный json_data как данные формы
        form_data = json_data
        app.logger.info(f"Received form data: {form_data}")

        if not form_data:
            app.logger.warning("No form data received")
            return jsonify({'success': False, 'message': 'Данные формы не получены'}), 400

        # Валидация
        required_fields = ['was_in_zubrenok', 'education_place', 'telegram_nick', 'phone', 'birth_date', 'full_years']
        for field in required_fields:
            if field not in form_data or form_data.get(field) in (None, '', []):
                return jsonify({'success': False, 'message': f'Обязательное поле не заполнено: {field}'}), 400

        if form_data.get('was_in_zubrenok') == 'yes' and not form_data.get('zubrenok_visits'):
            return jsonify({'success': False, 'message': 'Укажите количество посещений Зубренка'}), 400

        available_shifts = form_data.get('available_shifts')
        if not available_shifts or not isinstance(available_shifts, list) or len(available_shifts) == 0:
            return jsonify({'success': False, 'message': 'Выберите хотя бы одну смену, на которую можете поехать'}), 400

        for shift in available_shifts:
            if shift not in ['1', '2', '3', '4', '5']:
                return jsonify({'success': False, 'message': 'Некорректное значение смены'}), 400

        # Подготовка данных
        form_data = {k: v for k, v in json_data.items() if k not in ['one_time_token']}

        # 2. ТОЛЬКО СЕЙЧАС НАЧИНАЕМ ТРАНЗАКЦИЮ (БЫСТРО!)
        anketa_response = AnketaResponse(
            user_id=current_user.id,
            response_data=json.dumps(form_data, ensure_ascii=False, indent=2),
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            submitted_at=get_minsk_time(),
        )

        # Быстрые операции
        one_time_token.used = True
        current_user.anketa_completed = True

        db.session.add(anketa_response)
        db.session.commit()  # Теперь блокировка минимальна!

        app.logger.info(f"Custom anketa submitted successfully for user {current_user.username}")

        log_user_action(current_user, "ANKETA_COMPLETED", "Основная анкета успешно заполнена")

        return jsonify({
            'success': True,
            'message': 'Анкета успешно сохранена',
            'redirect': url_for('profile')
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error submitting custom anketa: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': f'Ошибка при сохранении анкеты: {str(e)}'}), 500


@app.route('/api/second-anketa', methods=['POST'])
@login_required
@check_account_active
def submit_second_anketa():
    # ОПТИМИЗАЦИЯ: Все проверки ДО начала транзакции БД
    try:
        # 1. Получение и валидация токена (без блокировки БД)
        token = request.args.get('token')
        if not token:
            json_data = request.get_json(silent=True) or {}
            token = json_data.get('one_time_token')

        if not token:
            app.logger.warning("No token provided in second anketa submission")
            return jsonify({'success': False, 'message': 'Токен обязателен'}), 400

        app.logger.info(f"Processing second anketa with token: {token}")

        # 2. Проверка токена (быстрый SELECT без блокировки)
        one_time_token = OneTimeToken.query.filter_by(token=token, used=False, token_type='second_anketa').first()
        if not one_time_token:
            app.logger.warning(f"Invalid token: {token}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        if one_time_token.expires_at < datetime.utcnow():
            app.logger.warning(f"Expired token: {token}")
            return jsonify({'success': False, 'message': 'Токен просрочен'}), 400

        if one_time_token.user_id != current_user.id:
            app.logger.warning(
                f"Token user mismatch: token user {one_time_token.user_id}, current user {current_user.id}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        # 3. Проверка на основную анкету
        if not current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала необходимо заполнить основную анкету'}), 400

        # 4. Получение и валидация данных формы
        form_data = request.get_json()
        app.logger.info(f"Received second anketa form data: {form_data}")

        if not form_data:
            app.logger.warning("No form data received for second anketa")
            return jsonify({'success': False, 'message': 'Данные формы не получены'}), 400

        required_fields = ['characteristic_url']
        for field in required_fields:
            if field not in form_data or not form_data[field]:
                return jsonify({'success': False, 'message': f'Обязательное поле не заполнено: {field}'}), 400

        char_url = form_data.get('characteristic_url', '')
        # Разрешаем внешние ссылки и локальные файлы, загруженные на сервер (/static/...)
        if not (char_url.startswith('http://') or char_url.startswith('https://')
                or char_url.startswith('/static/')):
            return jsonify(
                {'success': False,
                 'message': 'Ссылка на характеристику должна начинаться с http://, https:// или /static/'}), 400

        # 5. Обработка diplomas_url
        diplomas_url = form_data.get('diplomas_url')
        if isinstance(diplomas_url, list):
            pass
        elif isinstance(diplomas_url, str) and diplomas_url:
            diplomas_url = [diplomas_url]
        else:
            diplomas_url = []

        form_data['diplomas_url'] = diplomas_url

        # 6. ТОЛЬКО СЕЙЧАС начинаем транзакцию БД (минимальное время блокировки!)
        second_anketa_response = SecondAnketaResponse(
            user_id=current_user.id,
            response_data=json.dumps(form_data, ensure_ascii=False, indent=2),
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            submitted_at=get_minsk_time()
        )

        one_time_token.used = True
        current_user.second_anketa_completed = True

        db.session.add(second_anketa_response)
        db.session.commit()  # Быстрый commit - блокировка минимальна!

        app.logger.info(f"Second anketa submitted successfully for user {current_user.username}")

        log_user_action(current_user, "SECOND_ANKETA_COMPLETED", "Вторая анкета успешно заполнена")

        return jsonify({
            'success': True,
            'message': 'Вторая анкета успешно сохранена',
            'redirect': url_for('profile')
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error submitting second anketa: {str(e)}")
        return jsonify({'success': False, 'message': f'Ошибка при сохранении анкеты: {str(e)}'}), 500


# В функции submit_third_anketa добавляем проверку на вторую анкету
@app.route('/api/third-anketa', methods=['POST'])
@login_required
@check_account_active
def submit_third_anketa():
    # ОПТИМИЗАЦИЯ: Все проверки ДО начала транзакции БД
    try:
        # 1. Получение и валидация токена
        token = request.args.get('token')
        if not token:
            json_data = request.get_json(silent=True) or {}
            token = json_data.get('one_time_token')

        if not token:
            app.logger.warning("No token provided in third anketa submission")
            return jsonify({'success': False, 'message': 'Токен обязателен'}), 400

        app.logger.info(f"Processing third anketa with token: {token}")

        # 2. Проверка токена (быстрый SELECT)
        one_time_token = OneTimeToken.query.filter_by(token=token, used=False, token_type='third_anketa').first()
        if not one_time_token:
            app.logger.warning(f"Invalid token: {token}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        if one_time_token.expires_at < datetime.utcnow():
            app.logger.warning(f"Expired token: {token}")
            return jsonify({'success': False, 'message': 'Токен просрочен'}), 400

        if one_time_token.user_id != current_user.id:
            app.logger.warning(
                f"Token user mismatch: token user {one_time_token.user_id}, current user {current_user.id}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        # 3. Проверка на основную анкету
        if not current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала необходимо заполнить основную анкету'}), 400

        # 3.1 Проверка: основная анкета не отклонена
        latest_main = AnketaResponse.query.filter_by(user_id=current_user.id) \
            .order_by(AnketaResponse.submitted_at.desc()).first()
        if latest_main and latest_main.status == 'rejected':
            return jsonify({
                'success': False,
                'message': 'Ваша основная анкета отклонена, дальнейшие задания недоступны.'
            }), 400

        # 4. Получение и валидация данных
        form_data = request.get_json()
        app.logger.info(f"Received third anketa form data: {form_data}")

        if not form_data:
            app.logger.warning("No form data received for third anketa")
            return jsonify({'success': False, 'message': 'Данные формы не получены'}), 400

        required_fields = ['question_1']
        for field in required_fields:
            if field not in form_data or not form_data[field]:
                return jsonify({'success': False, 'message': f'Обязательное поле не заполнено: {field}'}), 400

        # 4.1 Проверка на недопустимые символы (эмодзи) в тексте
        text_fields_to_check = ['question_1']  # Добавьте другие поля при необходимости
        for field_name in text_fields_to_check:
            value = form_data.get(field_name, '')
            if contains_unsupported_chars(value):
                return jsonify({
                    'success': False,
                    'message': f'Поле содержит недопустимые символы (эмодзи). Пожалуйста, удалите их.'
                }), 400

        # 5. Очистка данных: убираем служебные поля
        cleaned_data = {
            k: v for k, v in form_data.items()
            if k not in ['one_time_token', 'csrf_token']
        }

        # 6. ТОЛЬКО СЕЙЧАС начинаем транзакцию БД (минимальное время!)
        third_anketa_response = ThirdAnketaResponse(
            user_id=current_user.id,
            response_data=json.dumps(cleaned_data, ensure_ascii=False, indent=2),
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            submitted_at=datetime.utcnow()  # <-- сохраняем в UTC
        )

        one_time_token.used = True
        current_user.third_anketa_completed = True

        db.session.add(third_anketa_response)
        db.session.commit()  # Быстрый commit!

        app.logger.info(f"Third anketa submitted successfully for user {current_user.username}")

        # 7. Безопасное логирование действия
        try:
            log_user_action(current_user, "THIRD_ANKETA_COMPLETED", "Третья анкета успешно заполнена")
        except Exception as log_error:
            app.logger.error(f"Failed to log action: {str(log_error)}")

        return jsonify({
            'success': True,
            'message': 'Третья анкета успешно сохранена',
            'redirect': url_for('profile')
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error submitting third anketa: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': 'Ошибка при сохранении анкеты'}), 500


@app.route('/api/fourth-anketa', methods=['POST'])
@login_required
@check_account_active
def submit_fourth_anketa():
    try:
        # 1. Получение и валидация токена
        token = request.args.get('token')
        if not token:
            json_data = request.get_json(silent=True) or {}
            token = json_data.get('one_time_token')

        if not token:
            app.logger.warning("No token provided in fourth anketa submission")
            return jsonify({'success': False, 'message': 'Токен обязателен'}), 400

        app.logger.info(f"Processing fourth anketa with token: {token}")

        # 2. Проверка токена (без блокировки БД)
        one_time_token = OneTimeToken.query.filter_by(
            token=token, used=False, token_type='fourth_anketa'
        ).first()
        if not one_time_token:
            app.logger.warning(f"Invalid token: {token}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        if one_time_token.expires_at < datetime.utcnow():
            app.logger.warning(f"Expired token: {token}")
            return jsonify({'success': False, 'message': 'Токен просрочен'}), 400

        if one_time_token.user_id != current_user.id:
            app.logger.warning(
                f"Token user mismatch: token user {one_time_token.user_id}, current user {current_user.id}")
            return jsonify({'success': False, 'message': 'Неверный токен'}), 400

        # 3. Проверка на основную анкету
        if not current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала необходимо заполнить основную анкету'}), 400

        # 3.1 Проверка: основная анкета не отклонена
        latest_main = AnketaResponse.query.filter_by(user_id=current_user.id) \
            .order_by(AnketaResponse.submitted_at.desc()).first()
        if latest_main and latest_main.status == 'rejected':
            return jsonify({
                'success': False,
                'message': 'Ваша основная анкета отклонена, дальнейшие задания недоступны.'
            }), 400

        # 4. Получение и валидация данных
        form_data = request.get_json()
        app.logger.info(f"Received fourth anketa form data: {form_data}")

        if not form_data:
            app.logger.warning("No form data received for fourth anketa")
            return jsonify({'success': False, 'message': 'Данные формы не получены'}), 400

        # Обязательные поля
        required_fields = ['essay']
        for field in required_fields:
            if field not in form_data or not form_data[field]:
                return jsonify({'success': False, 'message': f'Обязательное поле не заполнено: {field}'}), 400

        essay_text = form_data.get('essay', '')

        # 4.1 Проверка максимальной длины
        if len(essay_text) > 5000:
            return jsonify({'success': False, 'message': 'Сценарий не должен превышать 5000 символов.'}), 400

        # 4.2 Проверка на недопустимые символы (эмодзи)
        if contains_unsupported_chars(essay_text):
            return jsonify({
                'success': False,
                'message': 'Текст содержит недопустимые символы (эмодзи). Пожалуйста, удалите их.'
            }), 400

        # 5. Очистка данных: убираем служебные поля
        cleaned_data = {
            k: v for k, v in form_data.items()
            if k not in ['one_time_token', 'csrf_token']
        }

        # 6. Начинаем транзакцию БД (минимальное время!)
        fourth_anketa_response = FourthAnketaResponse(
            user_id=current_user.id,
            response_data=json.dumps(cleaned_data, ensure_ascii=False, indent=2),
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            submitted_at=datetime.utcnow()  # ← сохраняем в UTC
        )

        one_time_token.used = True
        current_user.fourth_anketa_completed = True

        db.session.add(fourth_anketa_response)
        db.session.commit()

        app.logger.info(f"Fourth anketa submitted successfully for user {current_user.username}")

        # 7. Безопасное логирование (обёрнуто в try/except)
        try:
            log_user_action(current_user, "FOURTH_ANKETA_COMPLETED",
                            "Четвертая анкета (сочинение) успешно заполнена")
        except Exception as log_error:
            app.logger.error(f"Failed to log action: {str(log_error)}")

        return jsonify({
            'success': True,
            'message': 'Сочинение успешно сохранено',
            'redirect': url_for('profile')
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error submitting fourth anketa: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'message': 'Ошибка при сохранении сочинения'}), 500


@app.route('/api/generate-anketa-token', methods=['POST'])
@login_required
@check_account_active
def generate_anketa_token():
    try:
        # Проверка доступности анкеты
        if not is_anketa_available(1):
            return jsonify({'success': False, 'message': 'Первая анкета в данный момент недоступна'}), 400

        if current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Анкета уже заполнена'}), 400

        OneTimeToken.query.filter_by(user_id=current_user.id, used=False, token_type='anketa').delete()

        token = str(uuid.uuid4().hex)
        one_time_token = OneTimeToken(
            user_id=current_user.id,
            token=token,
            token_type='anketa',
            expires_at=get_minsk_time() + timedelta(hours=24)

        )

        db.session.add(one_time_token)
        db.session.commit()

        anketa_url = url_for('anketa', token=token, _external=True)

        log_user_action(current_user, "ANKETA_TOKEN_GENERATED", "Сгенерирован токен для заполнения анкеты")

        return jsonify({
            'success': True,
            'anketa_url': anketa_url,
            'message': 'Ссылка для заполнения анкеты создана. Действует 24 часа.',
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error generating anketa token: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при создании ссылки'}), 500


# В функциях генерации токенов добавляем проверки на предыдущие анкеты
@app.route('/api/generate-second-anketa-token', methods=['POST'])
@login_required
@check_account_active
def generate_second_anketa_token():
    try:
        # Проверка доступности анкеты
        if not is_anketa_available(2):
            return jsonify({'success': False, 'message': 'Вторая анкета в данный момент недоступна'}), 400

        # ПРОВЕРКА НА ОСНОВНУЮ АНКЕТУ
        if not current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала необходимо заполнить основную анкету'}), 400

        if current_user.second_anketa_completed:
            return jsonify({'success': False, 'message': 'Вторая анкета уже заполнена'}), 400

        OneTimeToken.query.filter_by(user_id=current_user.id, used=False, token_type='second_anketa').delete()

        token = str(uuid.uuid4().hex)
        one_time_token = OneTimeToken(
            user_id=current_user.id,
            token=token,
            token_type='second_anketa',
            expires_at=get_minsk_time() + timedelta(hours=24)
        )

        db.session.add(one_time_token)
        db.session.commit()

        anketa_url = url_for('second_anketa', token=token, _external=True)

        log_user_action(current_user, "SECOND_ANKETA_TOKEN_GENERATED",
                        "Сгенерирован токен для заполнения второй анкеты")

        return jsonify({
            'success': True,
            'anketa_url': anketa_url,
            'message': 'Ссылка для заполнения второй анкеты создана. Действует 24 часа.'
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error generating second anketa token: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при создании ссылки'}), 500


@app.route('/api/upload-second-anketa-file', methods=['POST'])
@login_required
@check_account_active
def upload_second_anketa_file():
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'Файл не найден'}), 400

        file = request.files['file']
        file_type = request.form.get('type')

        # Разрешаем 'characteristic', 'diploma', 'diplomas', 'photo'
        if file_type not in ['characteristic', 'diploma', 'diplomas', 'photo']:
            return jsonify({'success': False, 'message': 'Неверный тип файла'}), 400

        # УЛУЧШЕННАЯ ВАЛИДАЦИЯ: проверка расширения, MIME-типа и magic bytes
        allowed_extensions = {'pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png'}
        success, message, safe_name = validate_file_upload(file, allowed_extensions, max_size_mb=10)

        if not success:
            return jsonify({'success': False, 'message': message}), 400

        # Определяем префикс
        if file_type.startswith('characteristic'):
            prefix = 'har'
        elif file_type == 'photo':
            prefix = 'pho'
        else:
            prefix = 'dip'

        # Формируем безопасное имя с временной меткой
        username = current_user.username
        uid = current_user.uid
        safe_username = secure_filename(username)
        timestamp = datetime.now().strftime('%d%m%Y%H%M%S')
        ext = os.path.splitext(file.filename)[1].lower()
        filename = sanitize_filename(file.filename, prefix=f"{prefix}_{safe_username}_{uid}", timestamp=timestamp)

        # Сохраняем в локальное хранилище (бывший S3)
        try:
            file_url = save_to_storage(file, filename)
        except Exception as e:
            current_app.logger.error(f"Storage upload error: {str(e)}")
            return jsonify({'success': False, 'message': 'Ошибка при загрузке файла'}), 500

        return jsonify({'success': True, 'url': file_url})

    except Exception as e:
        current_app.logger.error(f"Error in upload_second_anketa_file: {str(e)}")
        return jsonify({'success': False, 'message': 'Внутренняя ошибка сервера'}), 500


@app.route('/api/generate-third-anketa-token', methods=['POST'])
@login_required
@check_account_active
def generate_third_anketa_token():
    try:
        if not is_anketa_available(3):
            return jsonify({'success': False, 'message': 'Третья анкета в данный момент недоступна'}), 400

        if not current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала необходимо заполнить основную анкету'}), 400

        if not current_user.second_anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала выполните задание 2'}), 400

        if current_user.third_anketa_completed:
            return jsonify({'success': False, 'message': 'Третья анкета уже заполнена'}), 400

        OneTimeToken.query.filter_by(user_id=current_user.id, used=False, token_type='third_anketa').delete()

        token = str(uuid.uuid4().hex)
        one_time_token = OneTimeToken(
            user_id=current_user.id,
            token=token,
            token_type='third_anketa',
            expires_at=get_minsk_time() + timedelta(hours=24)
        )

        db.session.add(one_time_token)
        db.session.commit()

        anketa_url = url_for('third_anketa', token=token, _external=True)

        log_user_action(current_user, "THIRD_ANKETA_TOKEN_GENERATED",
                        "Сгенерирован токен для заполнения третьей анкеты")

        return jsonify({
            'success': True,
            'anketa_url': anketa_url,
            'message': 'Ссылка для заполнения третьей анкеты создана. Действует 24 часа.'
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error generating third anketa token: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при создании ссылки'}), 500


@app.route('/api/generate-fourth-anketa-token', methods=['POST'])
@login_required
@check_account_active
def generate_fourth_anketa_token():
    try:
        if not is_anketa_available(4):
            return jsonify(
                {'success': False, 'message': 'Четвертая анкета (сочинение) в данный момент недоступна'}), 400

        if not current_user.anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала необходимо заполнить основную анкету'}), 400

        if not current_user.third_anketa_completed:
            return jsonify({'success': False, 'message': 'Сначала выполните задание 3'}), 400

        if current_user.fourth_anketa_completed:
            return jsonify({'success': False, 'message': 'Четвертая анкета уже заполнена'}), 400

        OneTimeToken.query.filter_by(user_id=current_user.id, used=False, token_type='fourth_anketa').delete()

        token = str(uuid.uuid4().hex)
        one_time_token = OneTimeToken(
            user_id=current_user.id,
            token=token,
            token_type='fourth_anketa',
            expires_at=get_minsk_time() + timedelta(hours=24)
        )

        db.session.add(one_time_token)
        db.session.commit()

        anketa_url = url_for('fourth_anketa', token=token, _external=True)

        log_user_action(current_user, "FOURTH_ANKETA_TOKEN_GENERATED",
                        "Сгенерирован токен для заполнения четвертой анкеты")

        return jsonify({
            'success': True,
            'anketa_url': anketa_url,
            'message': 'Ссылка для заполнения четвертой анкеты создана. Действует 24 часа.'
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error generating fourth anketa token: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при создании ссылки'}), 500


@app.route('/volunteer-school')
@cache_page(timeout=60)  # 1 минут
def volunteer_school():
    # Получаем даты анкет из конфигурации
    anketa_dates = {
        'one_start': app.config['ANKETA_ONE_START'],
        'one_stop': app.config['ANKETA_ONE_STOP'],
        'two_start': app.config['ANKETA_TWO_START'],
        'two_stop': app.config['ANKETA_TWO_STOP'],
        'three_start': app.config['ANKETA_THREE_START'],
        'three_stop': app.config['ANKETA_THREE_STOP'],
        'four_start': app.config['ANKETA_FOUR_START'],
        'four_stop': app.config['ANKETA_FOUR_STOP'],
        'five_start': app.config['ANKETA_FIVE_START'],
        'five_stop': app.config['ANKETA_FIVE_STOP']
    }
    first_stage_passed = False
    if current_user.is_authenticated:
        first_stage_passed = current_user.has_passed_first_stage() if hasattr(current_user,
                                                                              'has_passed_first_stage') else False
    # Текущая дата в Минске
    current_date = get_minsk_time().date()

    # Проверяем доступность блоков по датам
    block_status = {
        'block1': is_anketa_available(1),
        'block2': is_anketa_available(2),
        'block3': is_anketa_available(3),
        'block4': is_anketa_available(4),
        'block5': is_anketa_available(5)
    }

    return render_template('volunteer_school.html',
                           block_status=block_status,
                           anketa_dates=anketa_dates, first_stage_passed=first_stage_passed)


# User data API
@app.route('/api/user/profile')
@login_required
@check_account_active
def get_user_profile():
    return jsonify({
        'success': True,
        'user': {
            'username': current_user.username,
            'first_name': current_user.first_name,
            'last_name': current_user.last_name,
            'city': current_user.city,
            'uid': current_user.uid,
            'email': current_user.email,
            'email_verified': current_user.email_verified,
            'telegram_linked': current_user.telegram_linked,
            'telegram_username': current_user.telegram_username,
            'anketa_completed': current_user.anketa_completed,
            'second_anketa_completed': current_user.second_anketa_completed,
            'third_anketa_completed': current_user.third_anketa_completed,
            'fourth_anketa_completed': current_user.fourth_anketa_completed,
            'test_completed': current_user.test_completed,
            'role': current_user.role
        }
    })


@app.route('/api/user/login-history')
@login_required
@check_account_active
def get_user_login_history_api():
    """
    API для получения истории входов текущего пользователя

    Query параметры:
        limit: количество записей (по умолчанию 50, макс 100)
    """
    try:
        limit = request.args.get('limit', 50, type=int)
        if limit > 100:
            limit = 100

        # Получаем историю входов из log server
        login_history = get_user_login_history(user_id=current_user.id, limit=limit)

        return jsonify({
            'success': True,
            'login_history': login_history,
            'count': len(login_history)
        })
    except Exception as e:
        app.logger.error(f"Error fetching login history for user {current_user.id}: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'Ошибка при получении истории входов'
        }), 500


@app.route('/api/user/<int:user_id>/login-history')
@login_required
@admin_required
def get_specific_user_login_history(user_id):
    """
    API для получения истории входов конкретного пользователя (только для админов)

    Query параметры:
        limit: количество записей (по умолчанию 50, макс 200)
    """
    try:
        # Проверяем существование пользователя
        user = User.query.get(user_id)
        if not user:
            return jsonify({
                'success': False,
                'message': 'Пользователь не найден'
            }), 404

        limit = request.args.get('limit', 50, type=int)
        if limit > 200:
            limit = 200

        # Получаем историю входов из log server
        login_history = get_user_login_history(user_id=user_id, limit=limit)

        return jsonify({
            'success': True,
            'user': {
                'id': user.id,
                'username': user.username,
                'uid': user.uid,
                'first_name': user.first_name,
                'last_name': user.last_name
            },
            'login_history': login_history,
            'count': len(login_history)
        })
    except Exception as e:
        app.logger.error(f"Error fetching login history for user {user_id}: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'Ошибка при получении истории входов'
        }), 500


@app.route('/api/user/anketa-data')
@login_required
@check_account_active
def get_user_anketa_data():
    if not current_user.anketa_completed:
        return jsonify({'success': False, 'message': 'Анкета не заполнена'}), 404

    latest_response = AnketaResponse.query.filter_by(
        user_id=current_user.id
    ).order_by(AnketaResponse.submitted_at.desc()).first()

    if not latest_response:
        return jsonify({'success': False, 'message': 'Данные анкеты не найдены'}), 404

    try:
        response_data = json.loads(latest_response.response_data)
        safe_data = {
            'submitted_at': latest_response.submitted_at.isoformat(),
            'data_preview': 'Анкета успешно заполнена'
        }

        return jsonify({'success': True, 'data': safe_data})
    except json.JSONDecodeError:
        return jsonify({'success': False, 'message': 'Ошибка при обработке данных'}), 500


# --- Просмотр пользователем собственных ответов по заданиям (1-4) -------------
# Русские подписи полей анкет (показываются владельцу в модальном окне «Просмотреть»)
ANKETA_FIELD_LABELS = {
    'first_name': 'Имя',
    'last_name': 'Фамилия',
    'city': 'Город',
    'email': 'Email',
    'username': 'Логин',
    'telegram_nick': 'Ник в Telegram',
    'phone': 'Номер телефона',
    'birth_date': 'Дата рождения',
    'full_years': 'Полных лет',
    'finished_class': 'Законченный класс',
    'education_place': 'Место обучения',
    'parent_name': 'ФИО родителя',
    'parent_phone': 'Телефон родителя',
    'desired_shifts': 'Желаемые смены',
    'second_time_shifts': 'Смены для второго раза',
    'previous_shifts': 'Смены, на которых были ранее',
    'available_shifts': 'Доступные смены',
    'was_in_zubrenok': 'Были ли Вы в «Зубрёнке» ранее',
    'zubrenok_visits': 'Сколько раз Вы были в «Зубрёнке»',
    'recommenders': 'Рекомендации',
    'motivation': 'Почему именно Вы должны попасть в отряд',
    'question_1': 'Вопрос 1',
    'question_2': 'Вопрос 2',
    'question_3': 'Вопрос 3',
    'question_4': 'Вопрос 4',
    'characteristic_url': 'Характеристика (файл)',
    'diplomas_url': 'Дипломы (файлы)',
    'diplomas_urls': 'Дипломы (файлы)',
    'photo_url': 'Фотографии (файлы)',
    'photo_urls': 'Фотографии (файлы)',
}

# Человекочитаемые значения отдельных полей
ANKETA_VALUE_MAPS = {
    'education_place': {'school': 'Школа', 'gymnasium': 'Гимназия',
                        'college': 'Колледж', 'university': 'Университет'},
    'finished_class': {'9': '9 класс', '10': '10 класс', '11': '11 класс'},
    'was_in_zubrenok': {'yes': 'Да', 'no': 'Нет'},
    'zubrenok_visits': {'1': '1 раз', '2': '2 раза', '3': '3 раза', '4': '4 раза',
                        '5': '5 раз', '6': '6 раз', '7': '7 и более'},
}

# Смены: ключи вида '1'..'5'
ANKETA_SHIFTS_KEYS = {'desired_shifts', 'second_time_shifts'}


def _anketa_field_value(key, value):
    """Форматирует значение поля анкеты для показа пользователю."""
    from html import escape

    if value is None or value == '':
        return 'Не указано'
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    if isinstance(value, list):
        return ', '.join(_anketa_field_value(key, item) for item in value) or 'Не указано'
    if not isinstance(value, str):
        return str(value)

    # Файлы: локальные (/static/...) или внешние ссылки — показываем как ссылку
    if key.endswith('_url') and (value.startswith('/static/')
                                 or value.startswith('http://')
                                 or value.startswith('https://')):
        return f'<a href="{escape(value, quote=True)}" target="_blank" rel="noopener" ' \
               f'class="text-orange-500 underline break-all">Открыть файл</a>'

    if key in ANKETA_VALUE_MAPS and value in ANKETA_VALUE_MAPS[key]:
        return ANKETA_VALUE_MAPS[key][value]
    if key in ANKETA_SHIFTS_KEYS:
        return f'{value} смена' if value.isdigit() else value

    return escape(value)


def _render_anketa_html(data):
    """Рендер ответов анкеты в HTML-блоки (для модального окна в профиле)."""
    from html import escape

    if not isinstance(data, dict) or not data:
        return '<div class="text-sm text-gray-500">Данные не найдены</div>'

    blocks = []
    for key, value in data.items():
        # Служебные поля не показываем владельцу анкеты
        if key in ('csrf_token', 'password', 'remember'):
            continue
        label = escape(ANKETA_FIELD_LABELS.get(key, key))
        formatted = _anketa_field_value(key, value)
        blocks.append(
            '<div class="mb-3 pb-3 border-b border-gray-200 dark:border-gray-700 last:border-0 last:mb-0 last:pb-0">'
            f'<div class="text-xs uppercase tracking-wide text-gray-500 dark:text-gray-400 mb-1">{label}</div>'
            f'<div class="text-sm text-gray-800 dark:text-gray-100 whitespace-pre-wrap break-words">{formatted}</div>'
            '</div>'
        )
    return ''.join(blocks)


@app.route('/api/user/anketa/<anketa_type>')
@login_required
@check_account_active
def get_user_anketa(anketa_type):
    """Просмотр пользователем собственных ответов по заданиям (main/second/third/fourth)."""
    anketa_map = {
        'main': ('Основная анкета', AnketaResponse, 'anketa_completed'),
        'second': ('Анкета задания 2', SecondAnketaResponse, 'second_anketa_completed'),
        'third': ('Анкета задания 3', ThirdAnketaResponse, 'third_anketa_completed'),
        'fourth': ('Анкета задания 4', FourthAnketaResponse, 'fourth_anketa_completed'),
    }

    if anketa_type not in anketa_map:
        return jsonify({'success': False, 'message': 'Неизвестный тип анкеты'}), 404

    title, model, flag_name = anketa_map[anketa_type]

    from html import escape

    if not getattr(current_user, flag_name, False):
        return jsonify({'success': False, 'message': 'Анкета ещё не заполнена'}), 404

    response_row = model.query.filter_by(user_id=current_user.id) \
        .order_by(model.submitted_at.desc()).first()
    if not response_row:
        return jsonify({'success': False, 'message': 'Данные анкеты не найдены'}), 404

    try:
        data = json.loads(response_row.response_data) if response_row.response_data else {}
    except json.JSONDecodeError:
        return jsonify({'success': False, 'message': 'Ошибка при обработке данных'}), 500

    submitted_at = getattr(response_row, 'submitted_at', None)
    html_body = _render_anketa_html(data)
    if submitted_at:
        html_body += (
            '<div class="mt-4 pt-3 border-t border-gray-200 dark:border-gray-700 '
            'text-xs text-gray-500 dark:text-gray-400">'
            f'Дата отправки: {escape(str(submitted_at))}</div>'
        )

    return jsonify({'success': True, 'title': title, 'html': html_body, 'data': data})


# Подписи файловых полей для раздела «Мои документы»
DOCUMENT_LABELS = {
    'characteristic_url': 'Характеристика',
    'characteristic_urls': 'Характеристика',
    'diplomas_url': 'Дипломы и награды',
    'diplomas_urls': 'Дипломы и награды',
    'photo_url': 'Фотография участника',
    'photo_urls': 'Фотография участника',
}


@app.route('/api/user/documents')
@login_required
@check_account_active
def get_user_documents():
    """Список файлов, загруженных пользователем во всех анкетах.

    Питает раздел «Мои документы» в профиле: пользователь видит, что именно
    он отправил (характеристика, дипломы, фото), и может открыть файл.
    """
    sources = [
        ('Задание 1', AnketaResponse, 'anketa_completed'),
        ('Задание 2', SecondAnketaResponse, 'second_anketa_completed'),
        ('Задание 3', ThirdAnketaResponse, 'third_anketa_completed'),
        ('Задание 4', FourthAnketaResponse, 'fourth_anketa_completed'),
    ]

    documents = []
    for anketa_title, model, flag in sources:
        if not getattr(current_user, flag, False):
            continue
        row = model.query.filter_by(user_id=current_user.id) \
            .order_by(model.submitted_at.desc()).first()
        if not row or not row.response_data:
            continue
        try:
            data = json.loads(row.response_data)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue

        for field, value in data.items():
            if not field.endswith(('_url', '_urls')):
                continue
            urls = value if isinstance(value, list) else [value]
            for url in urls:
                if not isinstance(url, str) or not url.strip():
                    continue
                # Только ссылки: локальные файлы (/static/...) и внешние http(s)
                if not (url.startswith('/static/')
                        or url.startswith('http://')
                        or url.startswith('https://')):
                    continue
                filename = url.split('?')[0].rsplit('/', 1)[-1]
                ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
                documents.append({
                    'anketa': anketa_title,
                    'label': DOCUMENT_LABELS.get(field, ANKETA_FIELD_LABELS.get(field, field)),
                    'url': url,
                    'filename': filename,
                    'ext': ext[:6],
                    'submitted_at': str(row.submitted_at) if row.submitted_at else '',
                })

    return jsonify({'success': True, 'documents': documents})


# --- Уведомления пользователя (колокольчик в шапке) ---------------------------
@app.route('/api/user/notifications')
@login_required
@check_account_active
def user_notifications():
    """Список уведомлений пользователя + счётчик непрочитанных."""
    notes = Notification.query.filter_by(user_id=current_user.id) \
        .order_by(Notification.created_at.desc()).limit(30).all()
    unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()

    return jsonify({
        'success': True,
        'unread_count': unread,
        'items': [{
            'id': n.id,
            'title': n.title,
            'body': n.body or '',
            'link': n.link or '',
            'is_read': bool(n.is_read),
            'created_at': n.created_at.strftime('%d.%m.%Y %H:%M') if n.created_at else '',
        } for n in notes],
    })


@app.route('/api/user/notifications/read', methods=['POST'])
@login_required
@check_account_active
def read_notifications():
    """Отметить уведомления прочитанными (ids — список, без ids — все)."""
    data = request.get_json(silent=True) or {}
    ids = data.get('ids')

    query = Notification.query.filter_by(user_id=current_user.id, is_read=False)
    if isinstance(ids, list) and ids:
        clean_ids = [int(i) for i in ids if str(i).lstrip('-').isdigit()]
        if not clean_ids:
            return jsonify({'success': True, 'updated': 0})
        query = query.filter(Notification.id.in_(clean_ids))

    updated = query.update({'is_read': True}, synchronize_session=False)
    db.session.commit()
    return jsonify({'success': True, 'updated': updated})


@app.route('/support', methods=['GET', 'POST'])
@login_required
@check_account_active
def support():
    form = SupportTicketForm()

    if form.validate_on_submit():
        # Создаем тикет
        ticket = SupportTicket(
            user_id=current_user.id,
            subject=form.subject.data,
            status='new'
        )
        db.session.add(ticket)
        db.session.flush()  # Получаем ID до коммита

        # Создаем первое сообщение
        message = TicketMessage(
            ticket_id=ticket.id,
            user_id=current_user.id,
            message=form.message.data,
            is_admin_reply=False
        )
        db.session.add(message)
        db.session.commit()

        # Отправляем уведомления асинхронно
        from async_tasks import send_ticket_created_notification_task, send_new_ticket_admin_notification_task
        send_ticket_created_notification_task(current_app._get_current_object(), ticket.id)
        send_new_ticket_admin_notification_task(current_app._get_current_object(), ticket.id)

        flash('Ваш вопрос отправлен! Мы ответим в ближайшее время.', 'success')
        return redirect(url_for('support_tickets'))

    return render_template('support/create_ticket.html', form=form)


@app.route('/support/tickets')
@login_required
@check_account_active
def support_tickets():
    """Список тикетов пользователя"""
    tickets = SupportTicket.query.filter_by(user_id=current_user.id) \
        .order_by(SupportTicket.updated_at.desc()).all()
    return render_template('support/tickets_list.html', tickets=tickets)


@app.route('/support/ticket/<int:ticket_id>', methods=['GET', 'POST'])
@login_required
@check_account_active
def support_ticket_detail(ticket_id):
    """Детали тикета и ответы"""
    ticket = SupportTicket.query.get_or_404(ticket_id)

    # Проверяем, что пользователь имеет доступ к этому тикету
    if ticket.user_id != current_user.id:
        flash('Доступ запрещен.', 'danger')
        return redirect(url_for('support_tickets'))

    form = TicketReplyForm()

    if form.validate_on_submit():
        # Проверяем, можно ли добавлять сообщения
        if ticket.status not in ['new', 'in_progress']:
            flash('Нельзя добавить сообщение в закрытый тикет.', 'warning')
            return redirect(url_for('support_ticket_detail', ticket_id=ticket_id))

        # Создаем новое сообщение
        message = TicketMessage(
            ticket_id=ticket.id,
            user_id=current_user.id,
            message=form.message.data,
            is_admin_reply=False
        )

        # Обновляем статус если нужно
        if ticket.status == 'new':
            ticket.status = 'in_progress'

        ticket.updated_at = datetime.utcnow()
        db.session.add(message)
        db.session.commit()

        # Уведомляем администратора о новом сообщении
        send_ticket_reply_notification(ticket, message, is_admin=False)

        flash('Сообщение отправлено.', 'success')
        return redirect(url_for('support_ticket_detail', ticket_id=ticket_id))

    return render_template('support/ticket_detail.html', ticket=ticket, form=form)


# --- JSON API тикетов (этап «перехода на API», см. DOCUMENTATION.md §8.1) ---
# Серверные маршруты /support/* выше оставлены: API добавлен параллельно,
# чтобы фронт мог переключаться постепенно.

def _ticket_payload(ticket, with_messages=False):
    """Сериализация тикета для JSON-ответа."""
    payload = {
        'id': ticket.id,
        'subject': ticket.subject,
        'status': ticket.status,
        'created_at': ticket.created_at.isoformat() if ticket.created_at else None,
        'updated_at': ticket.updated_at.isoformat() if ticket.updated_at else None,
        'messages_count': len(ticket.messages),
    }
    if with_messages:
        payload['messages'] = [_message_payload(m) for m in
                               sorted(ticket.messages, key=lambda m: m.created_at or datetime.utcnow())]
    return payload


def _message_payload(message):
    return {
        'id': message.id,
        'ticket_id': message.ticket_id,
        'message': message.message,
        'is_admin_reply': bool(message.is_admin_reply),
        'author': {
            'id': message.user.id if message.user else None,
            'username': message.user.username if message.user else None,
            'role': message.user.role if message.user else None,
        },
        'created_at': message.created_at.isoformat() if message.created_at else None,
    }


@app.route('/api/tickets', methods=['GET'])
@login_required
@check_account_active
def api_tickets_list():
    """Список тикетов текущего пользователя."""
    tickets = SupportTicket.query.filter_by(user_id=current_user.id) \
        .order_by(SupportTicket.updated_at.desc()).all()
    return jsonify({'success': True, 'tickets': [_ticket_payload(t) for t in tickets]})


@app.route('/api/tickets', methods=['POST'])
@login_required
@check_account_active
@rate_limit(limit=10, window=300, count_get=False)
def api_tickets_create():
    """Создать тикет: {subject, message}."""
    data = request.get_json(silent=True) or {}
    subject = (data.get('subject') or '').strip()
    message_text = (data.get('message') or '').strip()

    if not subject or not message_text:
        return jsonify({'success': False,
                        'message': 'Укажите тему и текст сообщения.'}), 400
    if len(subject) > 200 or len(message_text) > 5000:
        return jsonify({'success': False,
                        'message': 'Слишком длинная тема или сообщение.'}), 400

    ticket = SupportTicket(user_id=current_user.id, subject=subject, status='new')
    db.session.add(ticket)
    db.session.flush()
    db.session.add(TicketMessage(ticket_id=ticket.id, user_id=current_user.id,
                                 message=message_text, is_admin_reply=False))
    db.session.commit()

    # Уведомления — как в серверном /support (асинхронно)
    try:
        from async_tasks import send_ticket_created_notification_task, \
            send_new_ticket_admin_notification_task
        send_ticket_created_notification_task(current_app._get_current_object(), ticket.id)
        send_new_ticket_admin_notification_task(current_app._get_current_object(), ticket.id)
    except Exception as e:
        current_app.logger.error(f"Ticket notifications failed: {e}")

    return jsonify({'success': True,
                    'message': 'Ваш вопрос отправлен! Мы ответим в ближайшее время.',
                    'ticket': _ticket_payload(ticket, with_messages=True)}), 201


@app.route('/api/tickets/<int:ticket_id>', methods=['GET'])
@login_required
@check_account_active
def api_ticket_detail(ticket_id):
    """Тикет с сообщениями. 404 — если не принадлежит пользователю."""
    ticket = SupportTicket.query.get_or_404(ticket_id)
    if ticket.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Доступ запрещён.'}), 403
    return jsonify({'success': True, 'ticket': _ticket_payload(ticket, with_messages=True)})


@app.route('/api/tickets/<int:ticket_id>/messages', methods=['POST'])
@login_required
@check_account_active
@rate_limit(limit=30, window=300, count_get=False)
def api_ticket_reply(ticket_id):
    """Ответ в тикет: {message}."""
    ticket = SupportTicket.query.get_or_404(ticket_id)
    if ticket.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Доступ запрещён.'}), 403

    data = request.get_json(silent=True) or {}
    message_text = (data.get('message') or '').strip()
    if not message_text:
        return jsonify({'success': False, 'message': 'Пустое сообщение.'}), 400
    if len(message_text) > 5000:
        return jsonify({'success': False, 'message': 'Сообщение слишком длинное.'}), 400

    if ticket.status not in ('new', 'in_progress'):
        return jsonify({'success': False,
                        'message': 'Нельзя добавить сообщение в закрытый тикет.'}), 409

    message = TicketMessage(ticket_id=ticket.id, user_id=current_user.id,
                            message=message_text, is_admin_reply=False)
    if ticket.status == 'new':
        ticket.status = 'in_progress'
    ticket.updated_at = datetime.utcnow()
    db.session.add(message)
    db.session.commit()

    try:
        send_ticket_reply_notification(ticket, message, is_admin=False)
    except Exception as e:
        current_app.logger.error(f"Ticket reply notification failed: {e}")

    return jsonify({'success': True, 'message': 'Сообщение отправлено.',
                    'reply': _message_payload(message)}), 201


# Добавляем маршрут для детального просмотра фото
@app.route('/photo/<category>/<path:photo_name>')
def photo_detail(category, photo_name):
    return render_template('photo_detail.html', category=category, photo_name=photo_name)


@app.route('/api/gallery/<category>')
def get_gallery_category(category):
    """Получение фото из определенной категории"""
    try:
        # Маппинг категорий на папки
        folder_map = {
            'Общее': '',
            'Дети': 'kids/',
            'Заезд': 'zaezd/',
            'Отрядные': 'otrad/'
        }

        if category not in folder_map:
            return jsonify({'success': False, 'message': 'Категория не найдена'}), 404

        # Формируем URL для запроса к внешнему сервису
        api_url = f'https://adp.wngs.by/dy_f/wings/yandex-photos/{folder_map[category]}'

        response = requests.get(api_url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get('success'):
                # Добавляем информацию о категории к каждому фото
                for photo in data['photos']:
                    photo['category'] = category
                return jsonify(data)

        return jsonify({'success': False, 'message': 'Не удалось загрузить фото'}), 500

    except requests.exceptions.RequestException as e:
        app.logger.error(f"Error fetching gallery category {category}: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при загрузке фото'}), 500
    except Exception as e:
        app.logger.error(f"Unexpected error in get_gallery_category: {str(e)}")
        return jsonify({'success': False, 'message': 'Внутренняя ошибка сервера'}), 500


@app.route('/help/')
def documents():
    """Страница со списком документов"""
    documents_list = [

        {
            'id': 'helpcenter',
            'title': 'Инструкции и рекомендации по работе с сайтом, аккаунтом и формами',
            'description': 'Инструкции и рекомендации по работе с сайтом, аккаунтом и формами. Ваши данные',
            'icon': 'fas fa-shield-alt',
            'color': 'primary',
            'url': url_for('helpcenter')
        },
        {
            'id': 'documents',
            'title': 'Правовые документы',
            'description': 'Условия использования сайта и сервисов волонтёрского отряда. Порядок обработки и хранения ваших персональных данных',
            'icon': 'fas fa-file-contract',
            'color': 'success',
            'url': url_for('docs')
        }

    ]

    return render_template('help_desk.html', documents=documents_list)


@app.route('/docs')
def docs():
    """Страница со списком документов"""
    documents_list = [

        {
            'id': 'polozhenie',
            'title': 'Положение',
            'description': 'Положение об отборе участников волонтерского отряда "Крылья" в НДЦ "Зубренок"',
            'icon': 'fas fa-file-contract',
            'color': 'success',
            'url': '/static/s3/wngs/polozhenie.pdf'
        },
        {
            'id': 'terms_of_use',
            'title': 'Правила использования',
            'description': 'Условия использования сайта и сервисов волонтёрского отряда',
            'icon': 'fas fa-file-contract',
            'color': 'success',
            'url': url_for('terms_of_use')
        },
        {
            'id': 'data_processing',
            'title': 'Политика обработки персональных данных',
            'description': 'Порядок обработки и хранения ваших персональных данных',
            'icon': 'fas fa-database',
            'color': 'success',
            'url': url_for('data_processing_policy')
        },
        {
            'id': 'privacy_policy',
            'title': 'Согласие на обработку персональных данных',
            'description': 'Согласие на обработку персональных данных',
            'icon': 'fas fa-globe',
            'color': 'success',
            'url': url_for('privacy_policy')
        }
    ]

    return render_template('documents.html', documents=documents_list)


@app.route('/helpcenter')
def helpcenter():
    """Страница со списком документов"""
    documents_list = [
        {
            'id': 'support_info',
            'title': 'О Поддержке',
            'description': 'Общие вопросы о поддержке',
            'icon': 'fas fa-shield-alt',
            'color': 'primary',
            'url': url_for('support_info')
        },
        {
            'id': 'auth_info',
            'title': 'Авторизация',
            'description': 'Зачем мы требуем регистрацию для анонимного вопроса. Подтверждение через email. ',
            'icon': 'fas fa-shield-alt',
            'color': 'primary',
            'url': url_for('auth_info')
        },
        {
            'id': 'account_info',
            'title': 'Профиль и его данные',
            'description': 'Заполнение профиля. Редактирование информации. Удаление аккаунта',
            'icon': 'fas fa-shield-alt',
            'color': 'primary',
            'url': url_for('account_info')
        }

    ]

    return render_template('helpcenter.html', documents=documents_list)


@app.route('/helpcenter/support')
def support_info():
    return render_template('helpcenter/support_team.html')


@app.route('/helpcenter/auth-login')
def auth_info():
    return render_template('helpcenter/auth.html')


@app.route('/helpcenter/account')
def account_info():
    return render_template('helpcenter/account.html')


@app.route('/helpcenter/anketa')
def anketa_info():
    return render_template('helpcenter/anketa.html')


@app.route('/docs/privacy-policy')
def privacy_policy():
    """Страница политики конфиденциальности"""

    return render_template('documents/privacy_policy.html')


@app.route('/docs/terms-of-use')
def terms_of_use():
    """Страница правил использования"""

    return render_template('documents/terms_of_use.html')


@app.route('/docs/data-processing')
def data_processing_policy():
    """Страница политики обработки персональных данных"""

    return render_template('documents/data_processing.html')


@app.route('/track/<int:track_id>')
def track_detail(track_id):
    """Страница отдельного трека с возможностью скрытия навигации"""
    song = Song.query.get_or_404(track_id)

    return render_template('track.html', song=song)


@app.route('/docs/domain-license')
def domain_license():
    return render_template('documents/domain_license.html')


@app.route('/telegram-widget')
@login_required
@check_account_active
def telegram_widget():
    return jsonify({'success': False, 'Desc.': 'Endpoint is not used'})


@app.route('/api/get-token')
@login_required
def get_api_token():
    try:
        payload = {
            'user_id': current_user.id,
            'username': current_user.username,
            'exp': datetime.utcnow() + timedelta(hours=24)
        }
        token = jwt.encode(payload, app.config['JWT_SECRET_KEY'], algorithm='HS256')
        return jsonify({'success': True, 'token': token})
    except Exception as e:
        current_app.logger.error(f"Error generating JWT token: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка генерации токена'}), 500


@app.route('/health/detailed')
def health_detailed():
    """Детальный health check - ИСПРАВЛЕННАЯ ВЕРСИЯ"""
    try:
        checks = {
            'database': health_monitor.check_database(),
            'email': health_monitor.check_email(),
            'telegram': health_monitor.check_telegram(),
            'system': health_monitor.check_system(),  # Теперь возвращает dict с status
            'timestamp': time.time(),
            'status': 'healthy'
        }

        # ПРАВИЛЬНАЯ проверка статусов - только для словарей с полем status
        for check_name, result in checks.items():
            # Пропускаем не-словари и системные поля
            if not isinstance(result, dict) or check_name in ['timestamp', 'status']:
                continue

            # Проверяем статус
            if result.get('status') == 'unhealthy':
                checks['status'] = 'unhealthy'
            elif result.get('status') == 'warning' and checks['status'] != 'unhealthy':
                checks['status'] = 'warning'

        status_code = 200
        if checks['status'] == 'unhealthy':
            status_code = 503
        elif checks['status'] == 'warning':
            status_code = 200  # warning - все еще 200, но со статусом warning

        return jsonify(checks), status_code

    except Exception as e:
        return jsonify({
            'status': 'unhealthy',
            'error': f'Detailed health check failed: {str(e)}'
        }), 503


@app.route('/health/readiness')
def health_readiness():
    """Readiness probe для Kubernetes/load balancer - ИСПРАВЛЕННАЯ ВЕРСИЯ"""
    try:
        db_status = health_monitor.check_database()

        if db_status.get('status') == 'healthy':
            return jsonify({
                'status': 'ready',
                'database': db_status
            }), 200
        else:
            return jsonify({
                'status': 'not ready',
                'details': db_status
            }), 503
    except Exception as e:
        return jsonify({
            'status': 'not ready',
            'error': f'Readiness check failed: {str(e)}'
        }), 503


@app.route('/health/liveness')
def health_liveness():
    """Liveness probe для Kubernetes"""
    try:
        # Простая проверка - приложение отвечает
        return jsonify({
            'status': 'alive',
            'timestamp': time.time()
        }), 200
    except Exception as e:
        return jsonify({
            'status': 'dead',
            'error': str(e)
        }), 503


@app.route('/debug/session')
@login_required
def debug_session():
    """Endpoint для отладки сессии (только для администраторов)"""
    if current_user.role not in ['admin', 'root']:
        abort(403)
    session_info = {
        'session_id': session.get('_id'),
        'user_id': session.get('_user_id'),
        'fresh': session.get('_fresh'),
        'permanent': session.get('_permanent'),
        'csrf_token': session.get('csrf_token'),
        'last_activity': session.get('last_activity')
    }

    login_manager_info = {
        'login_view': login_manager.login_view,
        'session_protection': login_manager.session_protection
    }

    return jsonify({
        'session': session_info,
        'login_manager': login_manager_info,
        'current_user': {
            'is_authenticated': current_user.is_authenticated,
            'id': current_user.id if current_user.is_authenticated else None,
            'username': current_user.username if current_user.is_authenticated else None
        }
    })


@app.route('/status-board')
def status_board():
    """Главная страница статусборда"""
    return render_template('status_board.html')


@app.route('/api/status/system-info')
def system_info():
    """Информация о системе для статусборда"""
    try:
        user_count = User.query.filter_by(is_deleted=False).count()
        active_users = User.query.filter_by(is_banned=False, is_deleted=False).count()

        return jsonify({
            'user_count': user_count,
            'active_users': active_users,
            'timestamp': time.time()
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/status/authenticate', methods=['POST'])
def authenticate_status():
    """Аутентификация для детального просмотра статуса - ИСПРАВЛЕННЫЙ"""
    try:
        # Проверяем, что это JSON запрос
        if not request.is_json:
            return jsonify({
                'success': False,
                'message': 'Content-Type должен быть application/json'
            }), 400

        data = request.get_json(silent=True)
        if not data:
            return jsonify({
                'success': False,
                'message': 'Неверный JSON'
            }), 400

        password = data.get('password')
        if not password:
            return jsonify({
                'success': False,
                'message': 'Пароль не указан'
            }), 400

        # Проверяем пароль (без фолбэка на пароль по умолчанию)
        correct_password = os.environ.get('STATUS_BOARD_PASSWORD') or current_app.config.get(
            'STATUS_BOARD_PASSWORD')

        if not correct_password:
            current_app.logger.error("STATUS_BOARD_PASSWORD is not configured")
            return jsonify({
                'success': False,
                'message': 'Аутентификация не настроена'
            }), 503

        if password == correct_password:
            return jsonify({
                'success': True,
                'message': 'Аутентификация успешна'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Неверный пароль'
            }), 401

    except Exception as e:
        current_app.logger.error(f"Error in status authentication: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Ошибка сервера: {str(e)}'
        }), 500


@app.route('/api/user/refresh-avatar', methods=['POST'])
@login_required
def refresh_user_avatar():
    """Обновление аватара пользователя - упрощенная версия"""
    try:
        if not current_user.telegram_linked or not current_user.telegram_photo_url:
            return jsonify({
                'success': False,
                'message': 'Telegram не привязан или нет фото'
            }), 400

        # Просто возвращаем текущий URL с timestamp
        avatar_url = current_user.telegram_photo_url

        return jsonify({
            'success': True,
            'avatar_url': avatar_url,
            'message': 'Аватар обновлён'
        })

    except Exception as e:
        current_app.logger.error(f"Error refreshing avatar: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'Ошибка обновления аватара'
        }), 500


@app.route('/api/user/verification-status')
@login_required
def get_verification_status():
    """Проверка статуса верификации аккаунта"""
    try:
        # Здесь должна быть логика проверки profile_completed
        # По умолчанию возвращаем False, замените на вашу логику
        profile_completed = getattr(current_user, 'profile_completed', False)

        return jsonify({
            'success': True,
            'profile_completed': profile_completed,
            'message': 'Статус верификации получен'
        })
    except Exception as e:
        current_app.logger.error(f"Error getting verification status: {str(e)}")
        return jsonify({
            'success': False,
            'profile_completed': False,
            'message': 'Ошибка получения статуса'
        }), 500


@app.route('/error/region-blocked')
def region_blocked():
    """Страница блокировки по региону"""
    return render_template('errors/region_blocked.html'), 403


@app.route('/api/user/profile-data')
@login_required
def get_profile_data():
    """Получение всех данных профиля для загрузки через API"""
    try:
        # Определяем URL аватара
        if current_user.telegram_linked and current_user.telegram_photo_url:
            avatar_url = current_user.telegram_photo_url
        else:
            # Генерируем аватар с инициалами
            initials = ''
            if current_user.first_name and current_user.last_name:
                initials = f"{current_user.first_name[0]}{current_user.last_name[0]}"
            elif current_user.first_name:
                initials = current_user.first_name[0]
            else:
                initials = current_user.username[:2].upper()

            # Кодируем инициалы для URL
            initials_encoded = requests.utils.quote(initials)
            avatar_url = f"https://ui-avatars.com/api/?name={initials_encoded}&background=random&color=fff&size=300"

        # Получаем статус верификации (должно быть поле profile_completed в модели)
        profile_completed = getattr(current_user, 'profile_completed', False)

        return jsonify({
            'success': True,
            'avatar_url': avatar_url,
            'profile_completed': profile_completed,
            'telegram_linked': current_user.telegram_linked,
            'telegram_username': current_user.telegram_username,
            'message': 'Данные профиля успешно получены'
        })

    except Exception as e:
        current_app.logger.error(f"Error getting profile data: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Ошибка получения данных профиля: {str(e)}'
        }), 500


@app.route('/api/admin/verify-user-profile', methods=['POST'])
@login_required
@check_account_active
def verify_user_profile():
    """Верификация профиля пользователя (установка profile_completed = True)"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        user_id = data.get('user_id')

        if not user_id:
            return jsonify({'success': False, 'message': 'ID пользователя обязателен'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        user.profile_completed = True
        db.session.commit()

        app.logger.info(f"Admin {current_user.username} verified profile for user {user.username}")
        log_user_action(current_user, "PROFILE_VERIFIED", f"Профиль верифицирован для пользователя {user.username}")

        from notifications import notify_user
        notify_user(user, 'Профиль верифицирован',
                    'Ваш профиль подтверждён организаторами. Приятной подготовки!',
                    link='/profile')

        return jsonify({'success': True, 'message': 'Профиль пользователя успешно верифицирован'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error verifying user profile: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при верификации профиля'}), 500


@app.route('/api/admin/unverify-user-profile', methods=['POST'])
@login_required
@check_account_active
def unverify_user_profile():
    """Снятие верификации профиля пользователя"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        user_id = data.get('user_id')

        if not user_id:
            return jsonify({'success': False, 'message': 'ID пользователя обязателен'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        user.profile_completed = False
        db.session.commit()

        app.logger.info(f"Admin {current_user.username} unverified profile for user {user.username}")
        log_user_action(current_user, "PROFILE_UNVERIFIED",
                        f"Верификация профиля снята для пользователя {user.username}")

        from notifications import notify_user
        notify_user(user, 'Верификация профиля снята',
                    'Организаторы сняли отметку верификации вашего профиля. Свяжитесь с ними, если считаете это ошибкой.',
                    link='/profile')

        return jsonify({'success': True, 'message': 'Верификация профиля успешно снята'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error unverifying user profile: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при снятии верификации профиля'}), 500


@app.route('/api/admin/freeze-user-account', methods=['POST'])
@login_required
@check_account_active
def freeze_user_account():
    """Заморозка аккаунта пользователя (изменение роли на 'ice')"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        user_id = data.get('user_id')
        freeze_reason = data.get('freeze_reason', '')

        if not user_id:
            return jsonify({'success': False, 'message': 'ID пользователя обязателен'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        # Сохраняем предыдущую роль для возможного восстановления
        previous_role = user.role

        # Замораживаем аккаунт - устанавливаем роль 'ice'
        user.role = 'ice'

        # Сохраняем информацию о заморозке в отдельные поля (если они есть в модели)
        if hasattr(user, 'frozen_at'):
            user.frozen_at = datetime.utcnow()
        if hasattr(user, 'frozen_by'):
            user.frozen_by = current_user.id
        if hasattr(user, 'freeze_reason'):
            user.freeze_reason = freeze_reason

        db.session.commit()

        app.logger.info(f"Admin {current_user.username} froze account for user {user.username}. "
                        f"Previous role: {previous_role}, Reason: {freeze_reason}")
        log_user_action(current_user, "ACCOUNT_FROZEN",
                        f"Аккаунт заморожен для пользователя {user.username}. Причина: {freeze_reason}")

        from notifications import notify_user
        notify_user(user, 'Аккаунт заморожен',
                    f'Причина: {freeze_reason or "не указана"}',
                    link='/profile')

        return jsonify({'success': True, 'message': 'Аккаунт пользователя успешно заморожен (роль изменена на ice)'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error freezing user account: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при заморозке аккаунта'}), 500


@app.route('/api/admin/unfreeze-user-account', methods=['POST'])
@login_required
@check_account_active
def unfreeze_user_account():
    """Разморозка аккаунта пользователя (возврат роли на 'user')"""
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()
        user_id = data.get('user_id')

        if not user_id:
            return jsonify({'success': False, 'message': 'ID пользователя обязателен'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        # Возвращаем роль 'user' (или можно сохранять предыдущую роль в отдельном поле)
        user.role = 'user'

        # Очищаем информацию о заморозке
        if hasattr(user, 'frozen_at'):
            user.frozen_at = None
        if hasattr(user, 'frozen_by'):
            user.frozen_by = None
        if hasattr(user, 'freeze_reason'):
            user.freeze_reason = None

        db.session.commit()

        app.logger.info(f"Admin {current_user.username} unfroze account for user {user.username}")
        log_user_action(current_user, "ACCOUNT_UNFROZEN",
                        f"Аккаунт разморожен для пользователя {user.username}")

        from notifications import notify_user
        notify_user(user, 'Аккаунт разморожен',
                    'Доступ к сайту восстановлен. Добро пожаловать!',
                    link='/profile')

        return jsonify({'success': True, 'message': 'Аккаунт пользователя успешно разморожен (роль изменена на user)'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error unfreezing user account: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при разморозке аккаунта'}), 500


@app.route('/ip-blocked')
def ip_blocked():
    """Страница блокировки IP"""
    reason = session.get('block_reason', 'Нарушение правил использования сервиса')
    return render_template('ip_blocked.html', reason=reason, ip=request.remote_addr)


@app.route('/api/verify-volunteer', methods=['POST'])
@login_required
@check_account_active
def verify_volunteer():
    try:
        data = request.get_json()
        code = data.get('invitation_code')
        password = data.get('invitation_password')

        if not code or not password:
            return jsonify({'success': False, 'message': 'Заполните все поля'}), 400

        invitation = Invitation.query.filter_by(code=code, is_active=True).first()
        if not invitation:
            return jsonify({'success': False, 'message': 'Неверный код приглашения или приглашение неактивно'}), 400

        if invitation.expires_at and invitation.expires_at < datetime.utcnow():
            return jsonify({'success': False, 'message': 'Срок действия приглашения истёк'}), 400

        # Проверяем лимит использований
        if invitation.use_count >= invitation.max_uses:
            return jsonify({'success': False, 'message': 'Лимит использований приглашения исчерпан'}), 400

        # Проверяем, не использовал ли уже этот пользователь это приглашение
        existing_usage = InvitationUsage.query.filter_by(
            invitation_id=invitation.id,
            user_id=current_user.id
        ).first()

        if existing_usage:
            return jsonify({'success': False, 'message': 'Вы уже использовали это приглашение'}), 400

        # Проверяем пароль
        if not check_password_hash(invitation.password_hash, password):
            return jsonify({'success': False, 'message': 'Неверный пароль приглашения'}), 400

        # Верифицируем профиль пользователя
        current_user.profile_completed = True

        # Увеличиваем счетчик использований
        invitation.use_count += 1

        # Создаем запись об использовании
        usage = InvitationUsage(
            invitation_id=invitation.id,
            user_id=current_user.id
        )

        db.session.add(usage)
        db.session.commit()

        log_user_action(current_user, "VOLUNTEER_VERIFIED",
                        f"Профиль верифицирован как волонтёр с приглашением {code}")

        return jsonify({
            'success': True,
            'message': f'Поздравляем! Ваш профиль верифицирован как волонтёр. Осталось использований: {invitation.max_uses - invitation.use_count}'
        })

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error verifying volunteer: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при верификации'}), 500


@app.route('/news')
def news_list():
    try:
        posts = NewsPost.query.filter_by(is_published=True).order_by(NewsPost.created_at.desc()).all()
        return render_template('news/list.html', posts=posts)
    except Exception as e:
        app.logger.error(f"Error loading news: {str(e)}")
        return render_template('news/list.html', posts=[])


@app.route('/news/<int:post_id>')
def news_detail(post_id):
    post = NewsPost.query.get_or_404(post_id)

    post.views += 1
    db.session.commit()

    return render_template('news/detail.html', post=post)


@app.route('/admin/news')
@login_required
@root_required
@check_account_active
def admin_news():
    if not current_user.is_admin():
        flash('Доступ запрещён', 'danger')
        return redirect(url_for('index'))

    posts = NewsPost.query.order_by(NewsPost.created_at.desc()).all()
    return render_template('news/admin_list.html', posts=posts)


@app.route('/admin/news/create', methods=['GET', 'POST'])
@login_required
@root_required
@check_account_active
def admin_create_news():
    """Создание новости"""
    if not current_user.is_admin():
        flash('Доступ запрещён', 'danger')
        return redirect(url_for('index'))

    form = NewsPostForm()

    if form.validate_on_submit():
        post = NewsPost(
            title=form.title.data,
            tag=form.tag.data,
            content=form.content.data,
            image_url=form.image_url.data,
            is_published=form.is_published.data,
            author_id=current_user.id
        )

        db.session.add(post)
        db.session.commit()

        flash('Новость успешно создана', 'success')
        return redirect(url_for('admin_news'))

    return render_template('news/create.html', form=form)


@app.route('/admin/news/<int:post_id>/edit', methods=['GET', 'POST'])
@login_required
@root_required
@check_account_active
def admin_edit_news(post_id):
    """Редактирование новости"""
    if not current_user.is_admin():
        flash('Доступ запрещён', 'danger')
        return redirect(url_for('index'))

    post = NewsPost.query.get_or_404(post_id)
    form = NewsPostForm(obj=post)

    if form.validate_on_submit():
        post.title = form.title.data
        post.tag = form.tag.data
        post.content = form.content.data
        post.image_url = form.image_url.data
        post.is_published = form.is_published.data
        post.updated_at = datetime.utcnow()

        db.session.commit()

        flash('Новость успешно обновлена', 'success')
        return redirect(url_for('admin_news'))

    return render_template('news/edit.html', form=form, post=post)


@app.route('/admin/news/<int:post_id>/delete', methods=['POST'])
@login_required
@root_required
@check_account_active
def admin_delete_news(post_id):
    """Удаление новости через форму (для совместимости)"""
    if not current_user.is_admin():
        flash('Доступ запрещён', 'danger')
        return redirect(url_for('index'))

    try:
        post = NewsPost.query.get_or_404(post_id)
        title = post.title

        db.session.delete(post)
        db.session.commit()

        flash(f'Новость "{title}" успешно удалена', 'success')

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error deleting news post: {str(e)}")
        flash('Ошибка при удалении новости', 'error')

    return redirect(url_for('admin_news'))


@app.route('/api/admin/news/<int:post_id>', methods=['DELETE'])
@login_required
@root_required
@check_account_active
def api_delete_news(post_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        post = NewsPost.query.get_or_404(post_id)

        db.session.delete(post)
        db.session.commit()

        app.logger.info(f"Admin {current_user.username} deleted news post: {post.title}")
        log_user_action(current_user, "NEWS_DELETED", f"Удалена новость: {post.title}")

        return jsonify({'success': True, 'message': 'Новость успешно удалена'})

    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error deleting news post: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при удалении новости'}), 500


# @app.route('/api/gallery/photos')
# def get_gallery_photos():
#     """Получение всех фото для галереи"""
#     try:
#         # Делаем запрос к adp серверу
#         api_url = 'https://adp.wngs.by/dy_f/wings/yandex-photos/'
#         response = requests.get(api_url, timeout=10)
#
#         if response.status_code == 200:
#             data = response.json()
#             return jsonify(data)
#
#         return jsonify({'success': False, 'photos': []}), 500
#
#     except Exception as e:
#         app.logger.error(f"Error fetching gallery photos: {str(e)}")
#         return jsonify({'success': False, 'photos': []}), 500


# @app.route('/api/gallery/photos/otrad')
# def get_gallery_photos_otrad():
#     """Получение фото только из категории 'Отрядные'"""
#     try:
#         # Делаем запрос к adp серверу
#         api_url = 'https://adp.wngs.by/dy_f/wings/yandex-photos/otrad/'
#         response = requests.get(api_url, timeout=10)
#
#         if response.status_code == 200:
#             data = response.json()
#             return jsonify(data)
#
#         return jsonify({'success': False, 'photos': []}), 500
#
#     except Exception as e:
#         app.logger.error(f"Error fetching otrad photos: {str(e)}")
#         return jsonify({'success': False, 'photos': []}), 500


@app.route('/task/1')
@login_required
def task1_description():
    # Проверяем, выполнена ли основная анкета

    # Проверяем, не выполнено ли уже второе задание
    if current_user.anketa_completed:
        return redirect(url_for('volunteer_school'))

    anketa_dates = get_anketa_dates()
    return render_template('task1_description.html',
                           anketa_dates=anketa_dates)


@app.route('/task/2')
@login_required
def task2_description():
    anketa_dates = get_anketa_dates()
    return render_template('task2_description.html',
                           anketa_dates=anketa_dates,
                           is_completed=current_user.second_anketa_completed)


@app.route('/task/3')
@login_required
def task3_description():
    anketa_dates = get_anketa_dates()
    return render_template('task3_description.html',
                           anketa_dates=anketa_dates,
                           is_completed=current_user.third_anketa_completed)


@app.route('/task/4')
@login_required
def task4_description():
    anketa_dates = get_anketa_dates()
    return render_template('task4_description.html',
                           anketa_dates=anketa_dates,
                           is_completed=current_user.fourth_anketa_completed)


def get_anketa_dates():
    """Даты окон анкет (строки ДД.ММ.ГГГГ) для шаблонов."""
    return {
        'one_start': app.config['ANKETA_ONE_START'],
        'one_stop': app.config['ANKETA_ONE_STOP'],
        'two_start': app.config['ANKETA_TWO_START'],
        'two_stop': app.config['ANKETA_TWO_STOP'],
        'three_start': app.config['ANKETA_THREE_START'],
        'three_stop': app.config['ANKETA_THREE_STOP'],
        'four_start': app.config['ANKETA_FOUR_START'],
        'four_stop': app.config['ANKETA_FOUR_STOP'],
        'five_start': app.config['ANKETA_FIVE_START'],
        'five_stop': app.config['ANKETA_FIVE_STOP'],
        'six_start': app.config['ANKETA_SIX_START'],
        'six_stop': app.config['ANKETA_SIX_STOP'],
    }


@app.route('/api/v3/system/<item>')
def api_developer(item):
    if item == "unit":
        return jsonify({'success': True, 'Unit ID': '9812'}), 200
    elif item == "dc":
        return jsonify({'success': True, 'DC ID': '375-1', 'DC Name': 'BY-Central-1a'}), 200
    elif item == "sv":
        return jsonify({'success': True, 'System Version': '3.11', 'Version Name': '2.6.8.6 Beta 1'}), 200


@app.route('/sitemap')
def site_map():
    return render_template('sitemap.html')


@app.route("/credits")
def credits():
    return render_template("credits.html")


@app.route('/api/wngs/create-session', methods=['POST'])
def create_wngs_session():
    """Создание локальной сессии после успешной авторизации через WNGS API"""
    try:
        data = request.get_json()
        token = data.get('token')

        if not token:
            return jsonify({'success': False, 'message': 'Токен не предоставлен'}), 400

        # Проверяем токен через WNGS API
        headers = {
            'accept': 'application/json',
            'Authorization': f'Bearer {token}'
        }

        response = requests.get('https://api.wngs.by/auth/verify', headers=headers)

        if response.status_code == 200:
            api_data = response.json()
            if api_data.get('success'):
                user_data = api_data['user']

                # Ищем пользователя в нашей базе
                user = User.query.filter_by(username=user_data['username']).first()

                if not user:
                    # Создаем нового пользователя для WNGS
                    # Генерируем email на основе username
                    email = f"{user_data['username']}@wngs.by"

                    # Генерируем случайный пароль (не будет использоваться для входа)
                    import random
                    import string
                    random_password = ''.join(random.choices(string.ascii_letters + string.digits, k=16))

                    user = User(
                        username=user_data['username'],
                        email=email,
                        password_hash=generate_password_hash(random_password),
                        first_name=user_data.get('first_name', ''),
                        last_name=user_data.get('last_name', ''),
                        city='',
                        uid=generate_uid(),
                        role='user',  # Или можно взять из API если есть
                        email_verified=True,
                        profile_completed=True
                    )

                    try:
                        db.session.add(user)
                        db.session.commit()
                    except Exception as e:
                        db.session.rollback()
                        app.logger.error(f"Error creating WNGS user: {str(e)}")
                        # Если пользователь уже существует, находим его
                        user = User.query.filter_by(username=user_data['username']).first()
                        if not user:
                            return jsonify({'success': False, 'message': 'Ошибка создания пользователя'}), 500

                # Авторизуем пользователя
                login_user(user, remember=True)

                # Логируем действие
                log_user_action(user, "WNGS_LOGIN", "Вход через WNGS API")

                return jsonify({
                    'success': True,
                    'message': 'Сессия создана',
                    'user': user.username
                })

        return jsonify({'success': False, 'message': 'Неверный токен'}), 401

    except Exception as e:
        app.logger.error(f"Error creating WNGS session: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


@app.route('/volunteers')
def volunteers_page():
    return render_template('volunteers.html')


@app.route('/volunteer/<int:id>')
def volunteer_detail(id):
    volunteer = Volunteer.query.get_or_404(id)

    return render_template('volunteer.html', volunteer=volunteer)


@app.route('/api/volunteers')
@cache.cached(timeout=60, key_prefix='all_volunteers', query_string=True)
def get_volunteers():
    """
    Возвращает JSON со списком волонтёров.
    Параметры:
      - search (поиск по full_name)
      - sort (name_asc, name_desc)
      - page (номер страницы, по умолчанию 1)
      - per_page (количество на странице, по умолчанию 20, если -1 — все)
    """
    try:
        query = Volunteer.query

        search = request.args.get('search', '').strip()
        if search:
            query = query.filter(Volunteer.full_name.ilike(f'%{search}%'))

        sort = request.args.get('sort', 'name_asc')
        if sort == 'name_asc':
            query = query.order_by(Volunteer.full_name.asc())
        elif sort == 'name_desc':
            query = query.order_by(Volunteer.full_name.desc())
        else:
            query = query.order_by(Volunteer.full_name.asc())

        # Пагинация
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)

        if per_page == -1:  # Все записи
            volunteers = query.all()
            total = len(volunteers)
            # Для совместимости с форматом ответа, будем возвращать как одну страницу
            return jsonify({
                'success': True,
                'volunteers': [v.to_dict() for v in volunteers],
                'total': total,
                'page': 1,
                'per_page': total,
                'total_pages': 1
            })
        else:
            pagination = query.paginate(page=page, per_page=per_page, error_out=False)
            volunteers = pagination.items
            return jsonify({
                'success': True,
                'volunteers': [v.to_dict() for v in volunteers],
                'total': pagination.total,
                'page': page,
                'per_page': per_page,
                'total_pages': pagination.pages
            })
    except Exception as e:
        app.logger.error(f"Error fetching volunteers: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при загрузке списка волонтёров'}), 500


@app.route('/api/volunteer/<int:id>')
def get_volunteer(id):
    try:
        volunteer = Volunteer.query.get(id)
        if not volunteer:
            return jsonify({'success': False, 'message': 'Волонтёр не найден'}), 404
        return jsonify({
            'success': True,
            'volunteer': volunteer.to_dict()
        })
    except Exception as e:
        app.logger.error(f"Error fetching volunteer {id}: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при загрузке данных'}), 500


@app.route('/api/user/avatars')
@login_required
def get_avatars_list():
    """Возвращает базовые и (если доступны) специальные аватары"""
    base = current_app.config['BASE_AVATARS']
    special = []
    if current_user.id in current_app.config['SPECIAL_USER_IDS']:
        special = current_app.config['SPECIAL_AVATARS']
    return jsonify({
        'success': True,
        'base_avatars': base,
        'special_avatars': special,
        'default': current_app.config['DEFAULT_AVATAR_URL'],
        'msg': 'mabe with love by Sergei Nikitko',
    })


@app.route('/api/user/set-avatar', methods=['POST'])
@login_required
def set_user_avatar():
    try:
        data = request.get_json()
        avatar = data.get('avatar')

        if not avatar:
            return jsonify({'success': False, 'message': 'Не указан аватар'}), 400

        if avatar == 'telegram':
            if not current_user.telegram_linked or not current_user.telegram_photo_url:
                return jsonify({'success': False, 'message': 'Telegram не привязан или нет фото'}), 400
            current_user.avatar_url = current_user.telegram_photo_url
        else:
            allowed = current_app.config['BASE_AVATARS'][:]
            if current_user.id in current_app.config['SPECIAL_USER_IDS']:
                allowed.extend(current_app.config['SPECIAL_AVATARS'])
            if avatar not in allowed:
                return jsonify({'success': False, 'message': 'Недопустимый аватар'}), 400
            current_user.avatar_url = avatar

        db.session.commit()
        log_user_action(current_user, 'AVATAR_CHANGED', 'Изменён аватар')
        return jsonify({'success': True, 'avatar_url': current_user.avatar_url})

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error setting avatar: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


# @app.route('/ttvolunteers')
# def volunteers_pagetest():
#     return render_template('tttvolunteers.html')
@app.route('/api/gallery/photos')
@cache.cached(timeout=3600, key_prefix='gallery_photos')  # кеш на 1 час
def get_apigallery_photos():
    """Возвращает список всех активных фото для галереи."""
    try:
        photos = GalleryPhoto.query.filter_by(is_active=True).order_by(GalleryPhoto.order.asc()).all()
        # photos = GalleryPhoto.query.order_by(GalleryPhoto.order.asc()).all()
        result = [{
            'id': p.id,
            'category': p.category,
            'url': p.url,
            'caption': p.caption
        } for p in photos]
        return jsonify({
            'success': True,
            'photos': result
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching gallery photos: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка загрузки галереи'}), 500


@app.route('/admin/gallery')
@login_required
@admin_required
def admin_gallery():
    """Страница управления галереей"""
    return render_template('admin_gallery.html')


@app.route('/admin/api/gallery/photos', methods=['GET'])
@login_required
@admin_required
def admin_get_gallery_photos():
    """Получение списка всех фото для админки (без кэша)"""
    try:
        photos = GalleryPhoto.query.order_by(GalleryPhoto.order.asc(), GalleryPhoto.id.asc()).all()
        result = [{
            'id': p.id,
            'category': p.category,
            'url': p.url,
            'caption': p.caption,
            'order': p.order,
            'is_active': p.is_active
        } for p in photos]
        return jsonify({'success': True, 'photos': result})
    except Exception as e:
        current_app.logger.error(f"Error fetching gallery photos for admin: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/admin/api/gallery/photos', methods=['POST'])
@login_required
@admin_required
def admin_add_gallery_photo():
    """Добавление нового фото"""
    try:
        data = request.get_json()
        required = ['category', 'url']
        for field in required:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'Поле {field} обязательно'}), 400

        photo = GalleryPhoto(
            category=data['category'],
            url=data['url'],
            caption=data.get('caption', ''),
            order=data.get('order', 0),
            is_active=data.get('is_active', True)
        )
        db.session.add(photo)
        db.session.commit()

        # Очищаем кэш, чтобы изменения отобразились на фронте
        cache.delete('gallery_photos')

        log_user_action(current_user, "GALLERY_ADD", f"Добавлено фото: {photo.url}")
        return jsonify({'success': True, 'message': 'Фото добавлено', 'id': photo.id})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error adding gallery photo: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/admin/api/gallery/photos/<int:photo_id>', methods=['PUT'])
@login_required
@admin_required
def admin_update_gallery_photo(photo_id):
    """Обновление фото (caption, order, is_active)"""
    try:
        photo = db.session.get(GalleryPhoto, photo_id)
        if not photo:
            return jsonify({'success': False, 'message': 'Фото не найдено'}), 404

        data = request.get_json()
        if 'caption' in data:
            photo.caption = data['caption']
        if 'order' in data:
            photo.order = data['order']
        if 'is_active' in data:
            photo.is_active = data['is_active']
        if 'category' in data:
            photo.category = data['category']
        if 'url' in data:
            photo.url = data['url']

        db.session.commit()
        cache.delete('gallery_photos')
        log_user_action(current_user, "GALLERY_UPDATE", f"Обновлено фото ID {photo_id}")
        return jsonify({'success': True, 'message': 'Фото обновлено'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating gallery photo: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/admin/api/gallery/photos/<int:photo_id>', methods=['DELETE'])
@login_required
@admin_required
def admin_delete_gallery_photo(photo_id):
    """Удаление фото"""
    try:
        photo = db.session.get(GalleryPhoto, photo_id)
        if not photo:
            return jsonify({'success': False, 'message': 'Фото не найдено'}), 404

        db.session.delete(photo)
        db.session.commit()
        cache.delete('gallery_photos')
        log_user_action(current_user, "GALLERY_DELETE", f"Удалено фото ID {photo_id}")
        return jsonify({'success': True, 'message': 'Фото удалено'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting gallery photo: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/admin/api/gallery/clear-cache', methods=['POST'])
@login_required
@admin_required
def admin_clear_gallery_cache():
    """Очистка кэша галереи"""
    try:
        cache.delete('gallery_photos')
        log_user_action(current_user, "GALLERY_CACHE_CLEAR", "Очистка кэша галереи")
        return jsonify({'success': True, 'message': 'Кэш галереи очищен'})
    except Exception as e:
        current_app.logger.error(f"Error clearing gallery cache: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== Смены ====================

@app.route('/admin/shifts')
@login_required
@admin_required
def shifts_list():
    return render_template('admin/shifts_list.html')


# Детали конкретной смены
@app.route('/admin/shifts/<int:shift_number>')
@login_required
@admin_required
def shift_detail(shift_number):
    if shift_number not in range(1, 7):
        abort(404)
    return render_template('admin/shift_detail.html', shift_number=shift_number)


# API: получить участников смены
@app.route('/api/shifts/<int:shift_number>/participants')
@login_required
@admin_required
def get_shift_participants(shift_number):
    """Список участников смены"""
    try:
        participants = ShiftParticipant.query.filter_by(shift_number=shift_number).all()
        result = []
        for p in participants:
            user = p.user
            result.append({
                'id': user.id,
                'full_name': f"{user.last_name} {user.first_name}",
                'added_at': p.added_at.isoformat(),
                'added_by': p.adder.username if p.adder else None
            })
        return jsonify({'success': True, 'participants': result})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/shifts/<int:shift_number>/participants/<int:user_id>', methods=['DELETE'])
@login_required
@admin_required
def remove_shift_participant(shift_number, user_id):
    """Удалить участника из смены"""
    try:
        participant = ShiftParticipant.query.filter_by(shift_number=shift_number, user_id=user_id).first()
        if not participant:
            return jsonify({'success': False, 'message': 'Участник не найден'}), 404
        db.session.delete(participant)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Участник удалён'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/admin/shifts/<int:shift_number>/users')
@login_required
@admin_required
def api_shift_users(shift_number):
    """Получить пользователей, добавленных в смену"""
    try:
        participants = ShiftParticipant.query.filter_by(shift_number=shift_number).all()
        users = []
        for p in participants:
            user = p.user
            if user and not user.is_deleted and not user.is_banned:
                users.append({
                    'id': user.id,
                    'full_name': f"{user.last_name} {user.first_name}",
                    'username': user.username,
                    'email': user.email,
                    'added_at': p.added_at.isoformat() if p.added_at else None,
                    'added_by': p.adder.username if p.adder else None
                })
        return jsonify({'success': True, 'users': users})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/admin/shifts/<int:shift_number>/remove-user', methods=['POST'])
@login_required
@admin_required
def api_shift_remove_user(shift_number):
    """Удалить пользователя из смены"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'Не указан пользователь'}), 400
        participant = ShiftParticipant.query.filter_by(shift_number=shift_number, user_id=user_id).first()
        if not participant:
            return jsonify({'success': False, 'message': 'Пользователь не найден в этой смене'}), 404
        db.session.delete(participant)
        db.session.commit()
        log_user_action(current_user, "REMOVE_FROM_SHIFT", f"Пользователь {user_id} удален из смены {shift_number}")
        return jsonify({'success': True, 'message': 'Пользователь удален из смены'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== Админская страница: прошедшие отбор ====================
@app.route('/approved-users')
@login_required
@admin_required
def approved_users():
    """Страница со списком пользователей, прошедших отбор (статус approved)"""
    return render_template('admin/approved_users.html')


# API: получить список одобренных пользователей с фильтром по сменам
@app.route('/api/approved-users')
@login_required
@admin_required
def api_approved_users():
    """Возвращает список approved пользователей с фильтрацией и пагинацией"""
    try:
        search = request.args.get('search', '').strip()
        shift_filter = request.args.get('shift', '')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)

        # Подзапрос: последняя approved анкета каждого пользователя
        from sqlalchemy import func
        subquery = db.session.query(
            AnketaResponse.user_id,
            func.max(AnketaResponse.submitted_at).label('latest_submitted')
        ).filter(AnketaResponse.status == 'approved').group_by(AnketaResponse.user_id).subquery()

        query = User.query.join(subquery, User.id == subquery.c.user_id).filter(
            User.is_deleted == False,
            User.is_banned == False
        )

        if search:
            query = query.filter(
                db.or_(
                    User.first_name.ilike(f'%{search}%'),
                    User.last_name.ilike(f'%{search}%')
                )
            )

        # Фильтр по смене (ищем в desired_shifts ИЛИ second_time_shifts)
        if shift_filter and shift_filter.isdigit():
            shift_num = int(shift_filter)
            # Используем JSON_CONTAINS для MySQL/MariaDB
            shift_condition = db.session.query(AnketaResponse.user_id).filter(
                AnketaResponse.status == 'approved',
                db.or_(
                    func.json_contains(AnketaResponse.response_data, f'"{shift_num}"', '$.desired_shifts'),
                    func.json_contains(AnketaResponse.response_data, f'"{shift_num}"', '$.second_time_shifts')
                )
            ).distinct()
            query = query.filter(User.id.in_(shift_condition))

        pagination = query.order_by(User.last_name, User.first_name).paginate(page=page, per_page=per_page,
                                                                              error_out=False)
        users = pagination.items

        result = []
        for user in users:
            anketa = AnketaResponse.query.filter_by(user_id=user.id, status='approved') \
                .order_by(AnketaResponse.submitted_at.desc()).first()
            if not anketa:
                continue

            try:
                data = json.loads(anketa.response_data)
                # Желаемая смена
                desired_raw = data.get('desired_shifts', '')
                if isinstance(desired_raw, str) and desired_raw:
                    desired_shifts = [int(x.strip()) for x in desired_raw.split(',') if x.strip().isdigit()]
                elif isinstance(desired_raw, (int, float)):
                    desired_shifts = [int(desired_raw)]
                else:
                    desired_shifts = []
                # Смена для второго раза
                second_raw = data.get('second_time_shifts', '')
                if isinstance(second_raw, str) and second_raw:
                    second_time_shifts = [int(x.strip()) for x in second_raw.split(',') if x.strip().isdigit()]
                elif isinstance(second_raw, (int, float)):
                    second_time_shifts = [int(second_raw)]
                else:
                    second_time_shifts = []
                available_raw = data.get('available_shifts', [])
                if isinstance(available_raw, list):
                    available_shifts = [int(x) for x in available_raw if str(x).isdigit()]
                else:
                    available_shifts = []
            except Exception:
                desired_shifts = []
                second_time_shifts = []
                available_shifts = []

            added_shifts = [sp.shift_number for sp in ShiftParticipant.query.filter_by(user_id=user.id).all()]

            result.append({
                'id': user.id,
                'full_name': f"{user.last_name} {user.first_name}",
                'desired_shifts': desired_shifts,
                'second_time_shifts': second_time_shifts,
                'available_shifts': available_shifts,
                'added_shifts': added_shifts,
                'submitted_at': anketa.submitted_at.isoformat()
            })

        return jsonify({
            'success': True,
            'users': result,
            'total': pagination.total,
            'page': page,
            'per_page': per_page,
            'total_pages': pagination.pages
        })
    except Exception as e:
        current_app.logger.error(f"api_approved_users error: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


# API: получить детальные данные пользователя для модального окна
@app.route('/api/approved-users/<int:user_id>')
@login_required
@admin_required
def api_approved_user_detail(user_id):
    """Детальная информация о пользователе (все анкеты, файлы, оценки)"""
    try:
        user = User.query.get_or_404(user_id)
        anketa = AnketaResponse.query.filter_by(user_id=user.id, status='approved') \
            .order_by(AnketaResponse.submitted_at.desc()).first()
        if not anketa:
            return jsonify({'success': False, 'message': 'Пользователь не прошел отбор'}), 404

        main_data = json.loads(anketa.response_data) if anketa.response_data else {}
        available_shifts = main_data.get('available_shifts', [])
        if not isinstance(available_shifts, list):
            available_shifts = []
        # Вторая анкета
        second = SecondAnketaResponse.query.filter_by(user_id=user.id).order_by(
            SecondAnketaResponse.submitted_at.desc()).first()
        second_files = {'characteristic_url': None, 'diplomas_urls': [], 'photo_urls': []}
        second_scores = {}
        if second:
            try:
                sdata = json.loads(second.response_data) if second.response_data else {}
                second_files['characteristic_url'] = sdata.get('characteristic_url')
                diplomas = sdata.get('diplomas_url')
                if diplomas:
                    if isinstance(diplomas, str):
                        second_files['diplomas_urls'] = [diplomas]
                    elif isinstance(diplomas, list):
                        second_files['diplomas_urls'] = diplomas
                photos = sdata.get('photo_url')
                if photos:
                    if isinstance(photos, str):
                        second_files['photo_urls'] = [photos]
                    elif isinstance(photos, list):
                        second_files['photo_urls'] = photos
                second_scores = {
                    'ball_1': second.ball_1,
                    'ball_2': second.ball_2,
                    'ball_3': second.ball_3,
                }
            except:
                pass

        # Третья анкета
        third = ThirdAnketaResponse.query.filter_by(user_id=user.id).order_by(
            ThirdAnketaResponse.submitted_at.desc()).first()
        third_data = {}
        third_scores = {}
        if third:
            try:
                third_data = json.loads(third.response_data) if third.response_data else {}
                third_scores = {'ball_1': third.ball_1}
            except:
                pass

        # Четвертая анкета
        fourth = FourthAnketaResponse.query.filter_by(user_id=user.id).order_by(
            FourthAnketaResponse.submitted_at.desc()).first()
        fourth_data = {}
        fourth_scores = {}
        if fourth:
            try:
                fourth_data = json.loads(fourth.response_data) if fourth.response_data else {}
                fourth_scores = {
                    'ball_1': fourth.ball_1,
                    'ball_2': fourth.ball_2,
                    'ball_3': fourth.ball_3,
                    'ball_4': fourth.ball_4,
                }
            except:
                pass

        return jsonify({
            'success': True,
            'user': {
                'id': user.id,
                'full_name': f"{user.last_name} {user.first_name}",
                'first_name': user.first_name,
                'last_name': user.last_name,
                'city': user.city,
                'uid': user.uid,
                'main_anketa': main_data,
                'available_shifts': available_shifts,
                'second_files': second_files,
                'third_anketa': third_data,
                'fourth_anketa': fourth_data,
                'scores': {
                    'second': second_scores,
                    'third': third_scores,
                    'fourth': fourth_scores,
                },
                'submitted_at': anketa.submitted_at.isoformat()
            }
        })
    except Exception as e:
        current_app.logger.error(f"api_approved_user_detail error: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


# API: добавить пользователя в смену
@app.route('/api/approved-users/<int:user_id>/add-to-shift', methods=['POST'])
@login_required
@admin_required
def api_add_user_to_shift(user_id):
    """Добавить пользователя в смену"""
    try:
        data = request.get_json() or {}
        shift_number = data.get('shift_number')
        if not shift_number or shift_number not in range(1, 6):
            return jsonify({'success': False, 'message': 'Некорректный номер смены'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        existing = ShiftParticipant.query.filter_by(user_id=user_id, shift_number=shift_number).first()
        if existing:
            return jsonify({'success': False, 'message': 'Пользователь уже добавлен в эту смену'}), 400

        participant = ShiftParticipant(
            user_id=user_id,
            shift_number=shift_number,
            added_by=current_user.id
        )
        db.session.add(participant)
        db.session.commit()

        log_user_action(current_user, "ADD_TO_SHIFT", f"Пользователь {user.username} добавлен в смену {shift_number}")
        return jsonify({'success': True, 'message': 'Пользователь добавлен в смену'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"api_add_user_to_shift error: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


# API: удалить пользователя из смены
@app.route('/api/admin/approved-users/<int:user_id>/remove-from-shift', methods=['DELETE'])
@login_required
@admin_required
def api_remove_user_from_shift(user_id):
    try:
        data = request.get_json(silent=True) or {}
        # Источник истины — user_id из URL; в теле — только номер смены
        # (раньше здесь user_id перезаписывался из тела и URL игнорировался)
        shift_number = data.get('shift_number')

        if not user_id or not shift_number:
            return jsonify({'success': False, 'message': 'Не указан пользователь или номер смены'}), 400

        try:
            shift_number = int(shift_number)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Неверный номер смены'}), 400

        participant = ShiftParticipant.query.filter_by(user_id=user_id, shift_number=shift_number).first()
        if not participant:
            return jsonify({'success': False, 'message': 'Пользователь не найден в этой смене'}), 404

        db.session.delete(participant)
        db.session.commit()

        user = User.query.get(user_id)
        log_user_action(current_user, "REMOVE_FROM_SHIFT",
                        f"Пользователь {user.username} удален из смены {shift_number}")

        return jsonify({'success': True, 'message': 'Пользователь удален из смены'})

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error in api_remove_user_from_shift: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/admin/shifts/<int:shift_number>/export')
@login_required
@admin_required
def export_shift_table(shift_number):
    if shift_number not in range(1, 6):
        abort(404)

    participants = ShiftParticipant.query.filter_by(shift_number=shift_number).all()
    users_data = []

    for p in participants:
        user = p.user
        if not user or user.is_deleted or user.is_banned:
            continue

        anketa = AnketaResponse.query.filter_by(user_id=user.id, status='approved') \
            .order_by(AnketaResponse.submitted_at.desc()).first()
        if not anketa:
            continue

        try:
            main = json.loads(anketa.response_data)
        except:
            main = {}

        region = user.city or ''
        education_place = main.get('education_place', '')
        school_class = main.get('finished_class', '')  # например "11 А"
        phone = main.get('phone', '')
        birth_date = main.get('birth_date', '')

        users_data.append({
            'full_name': f"{user.last_name} {user.first_name}".strip(),
            'region': region,
            'birth_date': birth_date,
            'education_place': education_place,
            'school_class': school_class,
            'phone': phone,
        })

    html_content = f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>Участники смены {shift_number} летняя</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 20px; }}
            h1 {{ text-align: center; margin-bottom: 30px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
            th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
            th {{ background-color: #f2f2f2; }}
            tr:nth-child(even) {{ background-color: #f9f9f9; }}
            .footer {{ margin-top: 30px; text-align: center; font-size: 12px; color: #666; }}
        </style>
    </head>
    <body>
        <h1>Смена {shift_number} летняя — список участников</h1>
        <table>
            <thead>
                <tr>
                    <th>Фамилия Имя</th>
                    <th>Область</th>
                    <th>Дата рождения</th>
                    <th>Место образования</th>
                    <th>Класс</th>
                    <th>Номер телефона</th>
                </tr>
            </thead>
            <tbody>
    """

    for u in users_data:
        # Склеиваем место образования и класс в одну строку, если нужно
        edu_class = f"{u['education_place']} {u['school_class']}".strip() if u['education_place'] or u[
            'school_class'] else ''
        html_content += f"""
                <tr>
                    <td>{escape_html(u['full_name'])}</td>
                    <td>{escape_html(u['region'])}</td>
                    <td>{escape_html(u['birth_date'])}</td>
                    <td>{escape_html(u['education_place'])}</td>
                    <td>{escape_html(u['school_class'])}</td>
                    <td>{escape_html(u['phone'])}</td>
                </tr>
        """

    html_content += """
            </tbody>
        </table>
        <div class="footer">Сформировано автоматически • Волонтёрский отряд «Крылья»</div>
    </body>
    </html>
    """

    return html_content, 200, {'Content-Type': 'text/html; charset=utf-8'}


def escape_html(s):
    if not s:
        return ''
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


# Генерация одноразовой ссылки на экспорт таблицы смены
@app.route('/api/admin/shifts/<int:shift_number>/generate-link', methods=['POST'])
@login_required
@admin_required
def generate_shift_export_link(shift_number):
    if shift_number not in range(1, 6):
        return jsonify({'success': False, 'message': 'Неверный номер смены'}), 400

    import secrets
    token = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(days=7)  # ссылка действует 7 дней
    max_uses = 1  # одноразовая

    report = SharedReport(
        token=token,
        shift_number=shift_number,
        expires_at=expires_at,
        max_uses=max_uses,
        created_by=current_user.id
    )
    db.session.add(report)
    db.session.commit()

    link = url_for('public_shift_export', token=token, _external=True)
    log_user_action(current_user, "GENERATE_SHARE_LINK", f"Сгенерирована ссылка для смены {shift_number}")

    return jsonify({'success': True, 'link': link, 'expires_at': expires_at.isoformat()})


# Публичный доступ к экспорту по токену (без авторизации)
@app.route('/share/shift-export/<token>')
def public_shift_export(token):
    report = SharedReport.query.filter_by(token=token).first()
    if not report:
        return render_template('errors/404.html'), 404

    if not report.is_valid():
        return render_template('errors/410.html'), 410

    report.use_count += 1
    db.session.commit()

    shift_number = report.shift_number
    participants = ShiftParticipant.query.filter_by(shift_number=shift_number).all()
    users_data = []

    for p in participants:
        user = p.user
        if not user or user.is_deleted or user.is_banned:
            continue
        anketa = AnketaResponse.query.filter_by(user_id=user.id, status='approved') \
            .order_by(AnketaResponse.submitted_at.desc()).first()
        if not anketa:
            continue
        try:
            main = json.loads(anketa.response_data)
        except:
            main = {}
        users_data.append({
            'full_name': f"{user.last_name} {user.first_name}".strip(),
            'region': user.city or '',
            'birth_date': main.get('birth_date', ''),
            'education_place': main.get('education_place', ''),
            'school_class': main.get('finished_class', ''),
            'phone': main.get('phone', ''),
        })

    html_content = f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>Участники смены {shift_number} летняя</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 20px; }}
            h1 {{ text-align: center; margin-bottom: 30px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
            th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
            th {{ background-color: #f2f2f2; }}
            tr:nth-child(even) {{ background-color: #f9f9f9; }}
            .footer {{ margin-top: 30px; text-align: center; font-size: 12px; color: #666; }}
        </style>
    </head>
    <body>
        <h1>Смена {shift_number} летняя — список участников</h1>
        <table>
            <thead><tr><th>Фамилия Имя</th><th>Область</th><th>Дата рождения</th><th>Место образования</th><th>Класс</th><th>Номер телефона</th></tr></thead>
            <tbody>
    """
    for u in users_data:
        html_content += f"""
            <tr>
                <td>{escape_html(u['full_name'])}</td>
                <td>{escape_html(u['region'])}</td>
                <td>{escape_html(u['birth_date'])}</td>
                <td>{escape_html(u['education_place'])}</td>
                <td>{escape_html(u['school_class'])}</td>
                <td>{escape_html(u['phone'])}</td>
            </tr>
        """
    html_content += """
            </tbody>
        </table>
        <div class="footer">Сформировано автоматически • Волонтёрский отряд «Крылья»</div>
    </body>
    </html>
    """
    return html_content, 200, {'Content-Type': 'text/html; charset=utf-8'}


TRUSTED_DOMAINS = ['wngs.by', 'dev2go.xyz', 'zubronok.by']


def get_domain_from_url(url):
    from urllib.parse import urlparse
    parsed = urlparse(url)
    return parsed.netloc.lower().replace('www.', '')


def get_warning_message(domain):
    if domain == 'wngs.by':
        return "Вы остаётесь в безопасной зоне Школы волонтёра «Крылья»."
    elif domain == 'zubronok.by':
        return "Вы будете перенаправлены на официальный сайт НДЦ «Зубрёнок»."
    else:
        return "Внимание! Мы не несём ответственности за содержимое и безопасность внешних сайтов."


# Страница админки для управления короткими ссылками
@app.route('/admin/short-links')
@login_required
@admin_required
def admin_short_links():
    links = ShortLink.query.order_by(ShortLink.created_at.desc()).all()
    return render_template('admin/short_links.html', links=links)


# API: создание короткой ссылки
@app.route('/api/admin/short-links', methods=['POST'])
@login_required
@admin_required
def create_short_link():
    try:
        data = request.get_json()
        original_url = data.get('original_url', '').strip()
        expires_days = data.get('expires_days', 0)  # 0 – бессрочно
        password = data.get('password', '').strip()
        comment = data.get('comment', '').strip()

        if not original_url:
            return jsonify({'success': False, 'message': 'URL обязателен'}), 400

        # Добавляем http:// если нет протокола
        if not original_url.startswith(('http://', 'https://')):
            original_url = 'https://' + original_url

        # Генерация уникального токена
        while True:
            token = secrets.token_urlsafe(6)  # 6 байт -> ~8 символов
            if not ShortLink.query.filter_by(token=token).first():
                break

        # Хеширование пароля
        password_hash = generate_password_hash(password) if password else None

        # Дата истечения
        expires_at = None
        if expires_days and expires_days > 0:
            expires_at = datetime.utcnow() + timedelta(days=expires_days)

        link = ShortLink(
            token=token,
            original_url=original_url,
            password_hash=password_hash,
            comment=comment if comment else None,
            expires_at=expires_at,
            created_by=current_user.id
        )
        db.session.add(link)
        db.session.commit()

        short_url = url_for('redirect_short_link', token=token, _external=True)
        log_user_action(current_user, "CREATE_SHORT_LINK", f"Создана ссылка {token} -> {original_url}")

        return jsonify({
            'success': True,
            'short_url': short_url,
            'token': token,
            'message': 'Ссылка успешно создана'
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating short link: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


# API: удаление короткой ссылки
@app.route('/api/admin/short-links/<int:link_id>', methods=['DELETE'])
@login_required
@admin_required
def delete_short_link(link_id):
    try:
        link = ShortLink.query.get_or_404(link_id)
        db.session.delete(link)
        db.session.commit()
        log_user_action(current_user, "DELETE_SHORT_LINK", f"Удалена ссылка {link.token}")
        return jsonify({'success': True, 'message': 'Ссылка удалена'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500


# Основной роут для перехода по короткой ссылке
@app.route('/s/<token>')
def redirect_short_link(token):
    link = ShortLink.query.filter_by(token=token).first()
    if not link:
        abort(404)

    # Проверка срока действия
    if link.is_expired():
        return render_template('short_link_expired.html'), 410

    # Увеличиваем счётчик кликов
    link.click_count += 1
    db.session.commit()

    # Определяем домен для предупреждения
    domain = get_domain_from_url(link.original_url)
    warning_message = get_warning_message(domain)
    is_trusted = domain in TRUSTED_DOMAINS

    # Параметры для буферной страницы
    has_password = link.has_password()
    has_comment = bool(link.comment)

    # Если нет ни пароля, ни комментария – делаем авторедирект через 6 секунд
    auto_redirect = not (has_password or has_comment)

    return render_template(
        'short_link_redirect.html',
        link=link,
        warning_message=warning_message,
        is_trusted=is_trusted,
        has_password=has_password,
        has_comment=has_comment,
        auto_redirect=auto_redirect,
        redirect_delay=6
    )


# Обработка ввода пароля (POST)
@app.route('/s/<token>/verify', methods=['POST'])
def verify_short_link_password(token):
    link = ShortLink.query.filter_by(token=token).first()
    if not link or link.is_expired():
        abort(404)

    password = request.form.get('password')
    if not password or not check_password_hash(link.password_hash, password):
        flash('Неверный пароль', 'danger')
        return redirect(url_for('redirect_short_link', token=token))

    # Сохраняем в сессии, что пароль уже введён (на время сессии)
    session[f'short_link_pass_{token}'] = True
    return redirect(link.original_url)


@app.route('/api/admin/update-user-rating', methods=['POST'])
@login_required
@admin_required
def update_user_rating():
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        rating = data.get('rating')
        comment = data.get('comment', '').strip()

        if not user_id:
            return jsonify({'success': False, 'message': 'ID пользователя обязателен'}), 400

        if rating is not None and (rating < 1 or rating > 10):
            return jsonify({'success': False, 'message': 'Оценка должна быть от 1 до 10'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        # Обновляем только оценку и комментарий
        user.admin_rating = rating
        user.admin_comment = comment

        db.session.commit()
        log_user_action(current_user, "UPDATE_USER_RATING", f"Обновлена оценка/комментарий для {user.username}")
        return jsonify({'success': True, 'message': 'Данные сохранены'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating user rating: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500


# Регистрация роутов для теста
from test_routes import register_test_routes

register_test_routes(app)

# Регистрация CLI команд
from seed_questions import register_commands

register_commands(app)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=6060)