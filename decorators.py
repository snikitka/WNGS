from flask import current_app, request, jsonify,  url_for, flash
from datetime import datetime


from models import User, db
from functools import wraps
from flask import redirect, url_for, render_template
from flask_login import current_user
from logger import log_user_action
import logging
def is_service_account(user):
    """Проверяет, является ли пользователь сервисным аккаунтом"""
    return user.username.lower() == 'adp_service'
from urllib.parse import urlparse, urljoin
from flask import request, url_for

def is_safe_next_url(target):
    if not target:
        return False
    host_url = request.host_url
    test_url = urljoin(host_url, target)
    return urlparse(test_url).netloc == urlparse(host_url).netloc

def rate_limit(limit=100, window=900, count_get=True):
    """Скользящее окно запросов.

    Счётчики хранятся в Redis (общие для всех gunicorn-воркеров),
    при недоступности Redis — откат на локальный словарь в памяти.

    count_get=False — считать только POST/PUT/DELETE (полезно для форм:
    GET-просмотр страницы не должен тратить лимит, а отправка формы — должна).
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not count_get and request.method == 'GET':
                return f(*args, **kwargs)

            identifier = f"{request.remote_addr}_{request.endpoint}"
            key = f"rl:{identifier}"
            now = datetime.utcnow().timestamp()
            window_start = now - window

            allowed, retry_after = _rate_limit_check(key, now, window_start, limit, window)
            if not allowed:
                headers = {'Retry-After': str(int(retry_after))}
                if request.path.startswith('/api/'):
                    return jsonify({'success': False,
                                    'message': 'Слишком много запросов'}), 429, headers
                flash('Слишком много запросов. Попробуйте позже.', 'warning')
                return redirect(request.referrer or url_for('index')), 429, headers

            return f(*args, **kwargs)

        return decorated_function

    return decorator


# Предупреждение о недоступности Redis логируем один раз на процесс,
# а не на каждом запросе
_redis_unavailable_logged = False


def _rate_limit_check(key, now, window_start, limit, window):
    """Возвращает (allowed, retry_after)."""
    global _redis_unavailable_logged
    try:
        from redis_client import redis_client

        pipe = redis_client.pipeline()
        pipe.zremrangebyscore(key, 0, window_start)
        pipe.zadd(key, {f"{now}": now})
        pipe.zcard(key)
        pipe.expire(key, int(window) + 1)
        _, _, count, _ = pipe.execute()

        if count > limit:
            # Время до истечения старейшей записи в окне
            oldest = redis_client.zrange(key, 0, 0, withscores=True)
            retry_after = max(1, int(window - (now - oldest[0][1]))) if oldest else 1
            redis_client.zrem(key, f"{now}")
            return False, retry_after
        return True, 0
    except Exception as e:
        if not _redis_unavailable_logged:
            logging.warning(f"rate_limit Redis unavailable, using in-memory: {e}")
            _redis_unavailable_logged = True
        return _rate_limit_check_memory(key, now, window_start, limit, window)


def _rate_limit_check_memory(key, now, window_start, limit, window):
    """Локальный fallback, если Redis недоступен."""
    from flask import current_app
    if not hasattr(current_app, 'rate_limits'):
        current_app.rate_limits = {}

    timestamps = [t for t in current_app.rate_limits.get(key, []) if t > window_start]
    if len(timestamps) >= limit:
        retry_after = max(1, int(window - (now - min(timestamps))))
        return False, retry_after

    timestamps.append(now)
    current_app.rate_limits[key] = timestamps
    return True, 0

def check_account_active(f):
    """Проверяет, что аккаунт пользователя не удален"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated and current_user.is_deleted:
            # Для API — JSON, для страниц — HTML-страница ошибки
            if request.path.startswith('/api/') or request.is_json:
                return jsonify({'success': False,
                                'message': 'Ваш аккаунт был удален.'}), 403
            return render_template('errors/account_deleted.html'), 403
        return f(*args, **kwargs)
    return decorated_function


def root_required(f):
    """Требует права root"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'root':
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'Требуются права root'}), 403
            else:
                flash('Эта функция доступна только для пользователей с правами root.', 'danger')
                return redirect(url_for('admin.admin_dashboard'))
        return f(*args, **kwargs)
    return decorated_function




def protect_user_management(f):
    """Защита управления пользователями - проверка прав без блокировки"""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Пропускаем проверку если текущий пользователь root (у них все права)
        if current_user.role == 'root':
            return f(*args, **kwargs)

        # Пропускаем проверку если это не admin (должно быть обработано admin_required)
        if current_user.role != 'admin':
            return f(*args, **kwargs)

        # Получаем ID целевого пользователя
        target_user_id = extract_target_user_id(kwargs, request)

        # Если target_user_id не указан, пропускаем проверку
        if not target_user_id:
            return f(*args, **kwargs)

        # Валидация ID
        try:
            target_user_id = int(target_user_id)
        except (ValueError, TypeError):
            logging.warning(f"Invalid user_id format from admin {current_user.id}: {target_user_id}")
            return jsonify({'success': False, 'message': 'Неверный формат ID пользователя'}), 400

        # Получаем целевого пользователя
        target_user = User.query.get(target_user_id)
        if not target_user:
            logging.warning(f"Target user not found by admin {current_user.id}: {target_user_id}")
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        # Проверяем права доступа
        if not current_user.can_manage_user(target_user):
            error_message = 'Недостаточно прав для управления этим пользователем'

            # Логируем попытку доступа к admin/root
            if target_user.role in ['admin', 'root']:
                log_user_action(current_user, "UNAUTHORIZED_ACCESS_ATTEMPT",
                                f"Попытка доступа к пользователю {target_user.username} (роль: {target_user.role})")
                error_message = 'Недостаточно прав для управления администраторами'

            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': error_message}), 403
            else:
                flash(error_message, 'danger')
                return redirect(url_for('admin.user_management'))

        return f(*args, **kwargs)

    return decorated_function


def protect_user_management_get(f):
    """Защита для GET запросов с user_id в URL"""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Пропускаем проверку если текущий пользователь root
        if current_user.role == 'root':
            return f(*args, **kwargs)

        # Пропускаем проверку если это не admin
        if current_user.role != 'admin':
            return f(*args, **kwargs)

        # Проверяем наличие user_id в kwargs
        if 'user_id' in kwargs:
            target_user_id = kwargs['user_id']

            try:
                target_user_id = int(target_user_id)
                target_user = User.query.get(target_user_id)

                if target_user and not current_user.can_manage_user(target_user):
                    error_message = 'Недостаточно прав для просмотра этого пользователя'

                    if target_user.role in ['admin', 'root']:
                        log_user_action(current_user, "UNAUTHORIZED_ACCESS_ATTEMPT",
                                        f"Попытка просмотра пользователя {target_user.username} (роль: {target_user.role})")
                        error_message = 'Недостаточно прав для просмотра администраторов'

                    flash(error_message, 'danger')
                    return redirect(url_for('admin.user_management'))

            except (ValueError, TypeError):
                flash('Неверный формат ID пользователя.', 'danger')
                return redirect(url_for('admin.user_management'))
            except Exception as e:
                logging.error(f"Error in protect_user_management_get: {str(e)}")
                flash('Ошибка при проверке прав доступа.', 'danger')
                return redirect(url_for('admin.user_management'))

        return f(*args, **kwargs)

    return decorated_function


def extract_target_user_id(kwargs, request):
    """Извлекает ID целевого пользователя из различных источников"""
    target_user_id = None

    # 1. Проверяем kwargs (URL параметры)
    if 'user_id' in kwargs:
        target_user_id = kwargs['user_id']

    # 2. Проверяем JSON тело запроса
    if not target_user_id and request.is_json and request.data:
        try:
            data = request.get_json()
            target_user_id = data.get('user_id')
        except Exception as e:
            logging.warning(f"Error parsing JSON in extract_target_user_id: {str(e)}")

    # 3. Проверяем form данные
    if not target_user_id and request.form:
        target_user_id = request.form.get('user_id')

    # 4. Проверяем query параметры
    if not target_user_id and request.args:
        target_user_id = request.args.get('user_id')

    return target_user_id



