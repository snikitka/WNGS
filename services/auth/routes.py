import uuid
from datetime import datetime, timedelta

from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, current_app, session
from flask_login import login_user, logout_user, login_required, current_user
from pymysql import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from task_queue import queue
from tasks import send_password_reset_email_task

from models import db, User, generate_uid, generate_verification_code, PasswordResetToken, OldPassword
from forms import RegistrationForm, LoginForm, EmailVerificationForm, PasswordResetForm, PasswordResetRequestForm, \
    ChangePasswordForm
from decorators import rate_limit, is_safe_next_url  # Импортируем декоратор
from logger import log_user_action, log_anonymous_action  # Импортируем логирование
from log_collector import log_user_action_remote  # Удаленное логирование
from email_sender import send_verification_email, send_status_notification, send_ban_notification, \
    send_password_reset_email
from email_sender import send_password_reset_email
from session_manager import session_manager
from session_security import session_security
auth = Blueprint('auth', __name__)


@auth.route('/register', methods=['GET', 'POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@rate_limit(limit=10, window=600, count_get=False)
def register():
    if current_user.is_authenticated:
        return redirect(url_for('profile'))

    form = RegistrationForm()
    if form.validate_on_submit():
        max_attempts = 10  # Максимальное количество попыток генерации UID
        user = None

        for attempt in range(max_attempts):
            try:
                # Генерируем UID
                uid = generate_uid()

                # Проверяем уникальность UID в транзакции
                existing_user = User.query.filter_by(uid=uid).first()
                if existing_user:
                    if attempt == max_attempts - 1:
                        flash('Не удалось создать уникальный идентификатор. Попробуйте еще раз.', 'danger')
                        return redirect(url_for('auth.register'))
                    continue

                # Generate verification code
                verification_code = generate_verification_code()

                user = User(
                    username=form.username.data,
                    email=form.email.data,
                    password_hash=generate_password_hash(form.password.data),
                    first_name=form.first_name.data,
                    last_name=form.last_name.data,
                    city=form.city.data,
                    uid=uid,
                    verification_code=verification_code,
                    verification_code_sent_at=db.func.now()
                )

                db.session.add(user)
                db.session.commit()
                break  # Успешно создали пользователя

            except IntegrityError as e:
                db.session.rollback()
                error_msg = str(e).lower()

                if 'uid' in error_msg and attempt < max_attempts - 1:
                    # Пробуем снова с новым UID
                    continue
                elif 'email' in error_msg:
                    current_app.logger.error(f"Duplicate email during registration: {form.email.data}")
                    flash('Пользователь с таким email уже зарегистрирован. Попробуйте войти или используйте другой email.', 'danger')
                    return redirect(url_for('auth.register'))
                elif 'username' in error_msg:
                    current_app.logger.error(f"Duplicate username during registration: {form.username.data}")
                    flash('Пользователь с таким именем уже существует. Выберите другое имя пользователя.', 'danger')
                    return redirect(url_for('auth.register'))
                else:
                    current_app.logger.error(f"Integrity error during registration: {str(e)}")
                    flash('Ошибка при регистрации. Попробуйте еще раз.', 'danger')
                    return redirect(url_for('auth.register'))
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Unexpected error during registration: {str(e)}")
                flash('Ошибка при регистрации. Попробуйте еще раз.', 'danger')
                return redirect(url_for('auth.register'))

        if not user:
            flash('Не удалось завершить регистрацию. Попробуйте еще раз.', 'danger')
            return redirect(url_for('auth.register'))

        # Send verification email
        try:
            send_verification_email(user.email, verification_code, user.first_name)
            flash('Код подтверждения отправлен на вашу электронную почту.', 'success')
        except Exception as e:
            # SMTP недоступен (535 и т.п.) — НЕ блокируем и НЕ удаляем
            # пользователя: подтверждаем email автоматически, иначе никто не
            # сможет зарегистрироваться вообще. Письма придут, как только
            # SMTP починят.
            current_app.logger.error(f"Failed to send verification email: {str(e)}")
            user.email_verified = True
            user.verification_code = None
            db.session.commit()
            flash('Регистрация успешна! Подтверждение по email временно '
                  'недоступно — аккаунт активирован автоматически.', 'warning')
            return redirect(url_for('auth.login'))

        # Логируем регистрацию пользователя

        try:
            log_user_action_remote(user, "REGISTRATION", f"Успешная регистрация нового пользователя: {user.username}, email: {user.email}, город: {user.city}")
        except Exception as log_error:
            current_app.logger.error(f"Не удалось записать лог регистрации: {log_error}")
        flash('Регистрация успешна! Подтвердите ваш email для активации аккаунта.', 'success')
        return redirect(url_for('auth.verify_email', user_id=user.id))

    # Логируем посещение страницы регистрации
    log_user_action_remote(None, "VISIT_REGISTER", "Посещение страницы регистрации", severity='INFO')

    return render_template('register.html', form=form)


@auth.route('/verify-email/<int:user_id>', methods=['GET', 'POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
def verify_email(user_id):
    user = User.query.get_or_404(user_id)

    if user.email_verified:
        flash('Email уже подтвержден. Теперь вы можете войти.', 'success')
        return redirect(url_for('auth.login'))

    form = EmailVerificationForm()

    if form.validate_on_submit():
        # Срок действия кода — 24 часа (как заявлено в письме)
        if user.verification_code_sent_at is not None:
            sent_at = user.verification_code_sent_at
            if sent_at.tzinfo is not None:
                sent_at = sent_at.replace(tzinfo=None)
            if datetime.utcnow() - sent_at > timedelta(hours=24):
                flash('Срок действия кода подтверждения истёк. Запросите новый код.', 'danger')
                return redirect(url_for('auth.resend_verification', user_id=user_id))

        if user.verification_code == form.verification_code.data:
            user.email_verified = True
            user.verification_code = None
            db.session.commit()

            # Логируем подтверждение email
            log_user_action_remote(user, "EMAIL_VERIFIED", "Email успешно подтвержден")

            flash('Email успешно подтвержден! Теперь вы можете войти.', 'success')
            return redirect(url_for('auth.login'))
        else:
            flash('Неверный код подтверждения. Попробуйте снова.', 'danger')

    return render_template('verify_email.html', form=form, user=user, user_id=user_id)


@auth.route('/resend-verification/<int:user_id>')
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@rate_limit(limit=5, window=300)
def resend_verification(user_id):
    user = User.query.get_or_404(user_id)

    if user.email_verified:
        flash('Email уже подтвержден.', 'info')
        return redirect(url_for('auth.login'))

    # Generate new verification code
    new_code = generate_verification_code()
    user.verification_code = new_code
    user.verification_code_sent_at = db.func.now()
    db.session.commit()

    try:
        send_verification_email(user.email, new_code, user.first_name)
        flash('Новый код подтверждения отправлен на вашу электронную почту.', 'success')
    except Exception as e:
        current_app.logger.error(f"Failed to resend verification email: {str(e)}")
        flash('Ошибка при отправке кода подтверждения. Пожалуйста, попробуйте позже.', 'danger')

    return redirect(url_for('auth.verify_email', user_id=user_id))


@auth.route('/login', methods=['GET', 'POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@rate_limit(limit=20, window=300, count_get=False)
def login():

    if current_user.is_authenticated:
        if current_user.is_deleted:
            logout_user()
            return render_template('errors/account_deleted.html'), 403
        return redirect(url_for('profile'))

    form = LoginForm()
    if form.validate_on_submit():
        # Приводим username к нижнему регистру для поиска
        username_lower = form.username.data.lower()
        user = User.query.filter(db.func.lower(User.username) == username_lower).first()
        if user and check_password_hash(user.password_hash, form.password.data):
            # Проверяем, не удален ли аккаунт
            if user.is_deleted:
                flash('Ваш аккаунт был удален.', 'danger')
                log_user_action_remote(None, "LOGIN_ATTEMPT_DELETED",
                                   f"Попытка входа в удаленный аккаунт: {form.username.data}", severity='WARNING')
                return redirect(url_for('auth.login'))

            if not user.email_verified:
                flash('Пожалуйста, подтвердите ваш email перед входом.', 'warning')
                return redirect(url_for('auth.verify_email', user_id=user.id))

            if user.is_banned:
                flash('Ваш аккаунт заблокирован.', 'danger')
                log_user_action_remote(None, "LOGIN_ATTEMPT_BANNED",
                                   f"Попытка входа в заблокированный аккаунт: {form.username.data}", severity='WARNING')
                return redirect(url_for('auth.login'))
            session_security.rotate_session_after_login()

            log_user_action(user, "SECURE_LOGIN",
                            f"Успешный вход с IP: {request.remote_addr}")
            login_user(user, remember=True)
            log_user_action_remote(user, "LOGIN", f"Успешный вход в систему с IP: {request.remote_addr}, User-Agent: {request.headers.get('User-Agent', 'Unknown')}")

            # Отправляем уведомление в Telegram только для root пользователей
            try:
                if user.telegram_id and user.role == 'root':
                    from log_client import send_login_notification
                    send_login_notification(
                        telegram_chat_id=str(user.telegram_id),
                        user_name=user.username,
                        user_id=user.id,
                        uid=user.uid,
                        ip_address=request.remote_addr,
                        user_agent=request.headers.get('User-Agent')
                    )
            except Exception as e:
                current_app.logger.error(f"Failed to send login notification: {str(e)}")

            next_page = request.args.get('next')
            if next_page and is_safe_next_url(next_page):
                return redirect(next_page)
            return redirect(url_for('profile'))
        else:
            flash('Неверное имя пользователя или пароль.', 'danger')
            log_user_action_remote(None, "LOGIN_FAILED", f"Неудачная попытка входа: {form.username.data}, IP: {request.remote_addr}", severity='WARNING')

    log_user_action_remote(None, "VISIT_LOGIN", "Посещение страницы входа", severity='INFO')
    return render_template('login.html', form=form)

@auth.route('/logout')
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@login_required
def logout():
    # Логируем выход из системы перед logout_user
    log_user_action_remote(current_user, "LOGOUT", f"Выход из системы, IP: {request.remote_addr}")
    session.clear()
    logout_user()

    flash('Вы вышли из системы.', 'info')
    return redirect(url_for('index'))


# --- JSON API авторизации (этап «перехода на API», см. DOCUMENTATION.md §8.1) ---

def _user_public_payload(user):
    """Публичные (безопасные) данные пользователя для фронта."""
    return {
        'id': user.id,
        'uid': user.uid,
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'city': user.city,
        'role': user.role,
        'avatar_url': user.avatar_url,
        'email_verified': bool(user.email_verified),
        'is_banned': bool(user.is_banned),
        'is_deleted': bool(user.is_deleted),
        'telegram_linked': bool(user.telegram_linked),
        'telegram_username': user.telegram_username,
        'profile_completed': bool(user.profile_completed),
        'anketa_completed': bool(user.anketa_completed),
        'second_anketa_completed': bool(user.second_anketa_completed),
        'third_anketa_completed': bool(user.third_anketa_completed),
        'fourth_anketa_completed': bool(user.fourth_anketa_completed),
        'test_completed': bool(user.test_completed),
        'admin_rating': user.admin_rating,
        'created_at': user.created_at.isoformat() if user.created_at else None,
    }


@auth.route('/api/auth/me')
def api_auth_me():
    """Текущий пользователь. 401 — если не вошёл (JSON, не редирект)."""
    if not current_user.is_authenticated:
        return jsonify({'success': False, 'message': 'Требуется вход'}), 401
    return jsonify({'success': True, 'user': _user_public_payload(current_user)})


@auth.route('/api/auth/logout', methods=['POST'])
def api_auth_logout():
    """Выход из системы (JSON-вариант /logout). Работает и анонимно."""
    if current_user.is_authenticated:
        log_user_action_remote(current_user, "LOGOUT",
                               f"Выход из системы (API), IP: {request.remote_addr}")
    session.clear()
    logout_user()
    return jsonify({'success': True, 'message': 'Вы вышли из системы.'})


@auth.route('/api/auth/login', methods=['POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@rate_limit(limit=20, window=300, count_get=False)
def api_auth_login():
    """Вход по JSON: {username, password}.

    Те же проверки, что и в серверном /login: удалённый/забаненный аккаунт,
    неподтверждённый email. Успешный вход возвращает профиль (см. /api/auth/me).
    """
    if current_user.is_authenticated:
        return jsonify({'success': True,
                        'user': _user_public_payload(current_user),
                        'already_authenticated': True})

    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''

    if not username or not password:
        return jsonify({'success': False,
                        'message': 'Укажите имя пользователя и пароль.'}), 400

    user = User.query.filter(db.func.lower(User.username) == username.lower()).first()

    if not user or not check_password_hash(user.password_hash, password):
        log_user_action_remote(None, "LOGIN_FAILED",
                               f"Неудачная попытка входа (API): {username}, "
                               f"IP: {request.remote_addr}", severity='WARNING')
        return jsonify({'success': False,
                        'message': 'Неверное имя пользователя или пароль.'}), 401

    if user.is_deleted:
        log_user_action_remote(None, "LOGIN_ATTEMPT_DELETED",
                               f"Попытка входа в удаленный аккаунт: {username}",
                               severity='WARNING')
        return jsonify({'success': False,
                        'message': 'Ваш аккаунт был удален.'}), 403

    if not user.email_verified:
        return jsonify({'success': False,
                        'message': 'Пожалуйста, подтвердите ваш email перед входом.',
                        'needs_verification': True,
                        'user_id': user.id}), 403

    if user.is_banned:
        log_user_action_remote(None, "LOGIN_ATTEMPT_BANNED",
                               f"Попытка входа в заблокированный аккаунт: {username}",
                               severity='WARNING')
        return jsonify({'success': False,
                        'message': 'Ваш аккаунт заблокирован.'}), 403

    session_security.rotate_session_after_login()
    login_user(user, remember=bool(data.get('remember')))

    log_user_action(user, "SECURE_LOGIN",
                    f"Успешный вход с IP: {request.remote_addr}")
    log_user_action_remote(user, "LOGIN",
                           f"Успешный вход в систему с IP: {request.remote_addr}, "
                           f"User-Agent: {request.headers.get('User-Agent', 'Unknown')}")

    # Уведомление в Telegram — только для root (как в серверном /login)
    try:
        if user.telegram_id and user.role == 'root':
            from log_client import send_login_notification
            send_login_notification(
                telegram_chat_id=str(user.telegram_id),
                user_name=user.username,
                user_id=user.id,
                uid=user.uid,
                ip_address=request.remote_addr,
                user_agent=request.headers.get('User-Agent')
            )
    except Exception as e:
        current_app.logger.error(f"Failed to send login notification: {str(e)}")

    return jsonify({'success': True,
                    'message': 'Вход выполнен.',
                    'user': _user_public_payload(user)})


# Telegram linking API
@auth.route('/api/link-telegram', methods=['POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@login_required
@rate_limit(limit=5, window=60)
def link_telegram():
    """Привязка Telegram аккаунта к пользователю"""
    try:
        data = request.get_json()

        if not data or 'telegram_id' not in data:
            return jsonify({'success': False, 'message': 'Неверные данные'}), 400

        telegram_id = str(data['telegram_id'])
        telegram_username = data.get('telegram_username', '')
        photo_url = data.get('photo_url', '')
        # Проверяем, не привязан ли этот Telegram аккаунт уже к другому пользователю
        existing_user = User.query.filter_by(telegram_id=telegram_id).first()
        if existing_user and existing_user.id != current_user.id:
            return jsonify({
                'success': False,
                'message': 'Этот Telegram аккаунт уже привязан к другому пользователю'
            }), 400

        # Проверяем по username (если предоставлен)
        if telegram_username:
            existing_by_username = User.query.filter_by(telegram_username=telegram_username).first()
            if existing_by_username and existing_by_username.id != current_user.id:
                return jsonify({
                    'success': False,
                    'message': 'Этот Telegram username уже привязан к другому пользователю'
                }), 400

        # Если у пользователя уже был привязан другой Telegram, логируем это
        old_telegram_id = current_user.telegram_id
        old_telegram_username = current_user.telegram_username

        # Обновляем данные Telegram
        current_user.telegram_linked = True
        current_user.telegram_id = telegram_id
        current_user.telegram_username = telegram_username
        current_user.telegram_auth_date = datetime.utcnow()
        if photo_url:
            current_user.telegram_photo_url = photo_url
            current_user.avatar_updated_at = datetime.utcnow()

            # Можно автоматически скачать аватар для локального хранения
            # download_telegram_avatar(photo_url, current_user.id)
        db.session.commit()

        # Логируем привязку/изменение Telegram
        if old_telegram_id:
            log_user_action_remote(current_user, "TELEGRAM_CHANGED",
                            f"Telegram изменен с {old_telegram_username or old_telegram_id} на {telegram_username or telegram_id}")
        else:
            log_user_action_remote(current_user, "TELEGRAM_LINKED",
                            f"Привязан Telegram: {telegram_username or telegram_id}")

        return jsonify({
            'success': True,
            'message': 'Telegram аккаунт успешно привязан' if not old_telegram_id else 'Telegram аккаунт успешно изменен',
            'has_avatar': bool(photo_url)
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error linking Telegram: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при привязке Telegram аккаунта'}), 500

@auth.route('/api/unlink-telegram', methods=['POST'])
@login_required
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@rate_limit(limit=5, window=60)
def unlink_telegram():
    """Отвязка Telegram аккаунта"""
    try:
        if not current_user.telegram_linked:
            return jsonify({'success': False, 'message': 'Telegram аккаунт не привязан'}), 400

        # Сохраняем старые данные для логов
        old_telegram_id = current_user.telegram_id
        old_telegram_username = current_user.telegram_username

        # Отвязываем Telegram
        current_user.telegram_linked = False
        current_user.telegram_id = None
        current_user.telegram_username = None
        current_user.telegram_auth_date = None
        current_user.telegram_photo_url = None

        db.session.commit()

        log_user_action_remote(current_user, "TELEGRAM_UNLINKED",
                      f"Отвязан Telegram: {old_telegram_username or old_telegram_id}")

        return jsonify({'success': True, 'message': 'Telegram аккаунт успешно отвязан'})

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error unlinking Telegram: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при отвязке Telegram аккаунта'}), 500

def _verify_telegram_widget_hash(data: dict) -> bool:
    """Проверяет подпись данных Telegram Login Widget (HMAC-SHA256).

    Алгоритм (https://core.telegram.org/widgets/login#checking-authorization):
      secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
      hash = HMAC_SHA256(key=secret_key, msg=data_check_string)
    """
    import hashlib
    import hmac

    bot_token = current_app.config.get('TELEGRAM_BOT_TOKEN')
    if not bot_token:
        current_app.logger.error("TELEGRAM_BOT_TOKEN is not configured")
        return False

    received_hash = data.get('hash', '')
    if not received_hash:
        return False

    # data_check_string: поля кроме hash, отсортированные по имени, через \n
    check_pairs = {k: v for k, v in data.items() if k != 'hash'}
    data_check_string = '\n'.join(
        f'{key}={check_pairs[key]}' for key in sorted(check_pairs)
    )

    secret_key = hashlib.sha256(b'WebAppData' + bot_token.encode()).digest()
    computed_hash = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(computed_hash, received_hash)


@auth.route('/api/telegram/widget-auth', methods=['POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@rate_limit(limit=20, window=300)
def telegram_widget_auth():
    """
    Аутентификация через Telegram Widget
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'Неверные данные'}), 400

        # Проверяем обязательные поля
        required_fields = ['id', 'first_name', 'auth_date', 'hash']
        for field in required_fields:
            if field not in data:
                return jsonify({'success': False, 'message': f'Отсутствует обязательное поле: {field}'}), 400

        # Криптоподпись обязательна: без неё данные можно подделать
        if not _verify_telegram_widget_hash(data):
            log_user_action_remote(
                None, "TELEGRAM_LOGIN_BAD_SIGNATURE",
                "Неверная подпись данных Telegram Widget",
                severity='WARNING'
            )
            return jsonify({
                'success': False,
                'message': 'Подпись данных Telegram недействительна. Обновите страницу и попробуйте снова.'
            }), 403

        # Давность авторизации (защита от повторного использования старых данных)
        try:
            auth_age = int(datetime.utcnow().timestamp()) - int(data['auth_date'])
            if auth_age > 86400:
                return jsonify({
                    'success': False,
                    'message': 'Данные авторизации устарели. Обновите страницу и попробуйте снова.'
                }), 403
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Некорректное поле auth_date'}), 400

        telegram_id = str(data['id'])
        first_name = data.get('first_name', '')
        last_name = data.get('last_name', '')
        username = data.get('username', '')
        photo_url = data.get('photo_url', '')

        # Ищем пользователя по Telegram ID
        user = User.query.filter_by(telegram_id=telegram_id).first()

        if user:
            # Проверяем, не удален ли аккаунт
            if user.is_deleted:
                log_user_action_remote(None, "TELEGRAM_LOGIN_DELETED",
                                   f"Попытка входа в удаленный аккаунт через Telegram: {username}", severity='WARNING')
                return jsonify({'success': False, 'message': 'Ваш аккаунт был удален администратором.'}), 403

            if user.is_banned:
                log_user_action_remote(None, "TELEGRAM_LOGIN_BANNED",
                                   f"Попытка входа в заблокированный аккаунт через Telegram: {username}", severity='WARNING')
                return jsonify({'success': False, 'message': 'Ваш аккаунт заблокирован.'}), 403

            login_user(user, remember=True)
            log_user_action_remote(user, "TELEGRAM_LOGIN", f"Успешный вход через Telegram, username: {username}")

            # Отправляем уведомление в Telegram только для root пользователей
            try:
                if user.role == 'root':
                    from log_client import send_login_notification
                    send_login_notification(
                        telegram_chat_id=telegram_id,
                        user_name=user.username,
                        user_id=user.id,
                        uid=user.uid,
                        ip_address=request.remote_addr,
                        user_agent=request.headers.get('User-Agent')
                    )
            except Exception as e:
                current_app.logger.error(f"Failed to send Telegram login notification: {str(e)}")

            return jsonify({
                'success': True,
                'message': 'Успешный вход через Telegram',
                'user': {
                    'username': user.username,
                    'first_name': user.first_name,
                    'last_name': user.last_name
                },
                'redirect': url_for('profile')
            })
        else:
            # Пользователь не найден - предлагаем привязать аккаунт
            log_user_action_remote(None, "TELEGRAM_LOGIN_FAILED", f"Пользователь Telegram {username} не найден в системе", severity='INFO')
            return jsonify({
                'success': False,
                'message': 'Аккаунт не найден. Пожалуйста, сначала зарегистрируйтесь на сайте, затем привяжите Telegram в личном кабинете.',
                'need_registration': True
            }), 404

    except Exception as e:
        current_app.logger.error(f"Telegram widget auth error: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка аутентификации'}), 500


@auth.route('/forgot-password', methods=['GET', 'POST'])
@rate_limit(limit=5, window=300, count_get=False)
def forgot_password():
    # if current_user.is_authenticated:
    #     return redirect(url_for('logout'))

    form = PasswordResetRequestForm()

    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data, is_deleted=False).first()

        if user and user.email_verified:
            # Удаляем старые неиспользованные токены
            PasswordResetToken.query.filter_by(user_id=user.id, used=False).delete()

            # Создаём новый токен
            token = str(uuid.uuid4())
            reset_token = PasswordResetToken(
                user_id=user.id,
                token=token,
                expires_at=datetime.utcnow() + timedelta(hours=24)
            )
            db.session.add(reset_token)
            db.session.commit()

            # Отправляем письмо СИНХРОННО
            try:
                send_password_reset_email(
                    recipient=user.email,
                    reset_token=token,
                    user_name=user.first_name,
                    is_admin_initiated=False
                )
                flash('Ссылка для восстановления пароля отправлена на ваш email.', 'success')
            except Exception as e:
                current_app.logger.error(f"Failed to send password reset email: {str(e)}")
                flash('Ошибка при отправке письма. Попробуйте позже.', 'danger')
            return redirect(url_for('auth.login'))
        else:
            flash('Аккаунт с таким email не найден или email не подтверждён.', 'warning')

    return render_template('forgot_password.html', form=form)


@auth.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):

    reset_token = PasswordResetToken.query.filter_by(token=token, used=False).first()
    if not reset_token or reset_token.expires_at < datetime.utcnow():
        flash('Ссылка недействительна или устарела.', 'danger')
        return redirect(url_for('auth.forgot_password'))

    user = User.query.get(reset_token.user_id)
    if not user or user.is_deleted:
        flash('Пользователь не найден.', 'danger')
        return redirect(url_for('auth.forgot_password'))

    form = PasswordResetForm()

    if form.validate_on_submit():
        try:
            # Сохраняем старый пароль в историю
            old_password = OldPassword(user_id=user.id, password_hash=user.password_hash)
            db.session.add(old_password)

            # Устанавливаем новый пароль
            user.password_hash = generate_password_hash(form.password.data)
            reset_token.used = True
            db.session.commit()

            log_user_action(user, "PASSWORD_RESET", "Пароль изменён через email")
            flash('Пароль успешно изменён. Теперь вы можете войти.', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Reset error: {str(e)}")
            flash('Ошибка при изменении пароля.', 'danger')

    # Передаём в шаблон user, чтобы отобразить email и логин
    return render_template('reset_password.html', form=form, user=user)

@auth.route('/change-password', methods=['GET', 'POST'])
@session_manager.retry_on_error(template_name='errors/retry_page.html')
@login_required
def change_password():
    form = ChangePasswordForm()

    if form.validate_on_submit():
        # Проверяем текущий пароль
        if not check_password_hash(current_user.password_hash, form.current_password.data):
            flash('Текущий пароль неверен.', 'danger')
            return render_template('change_password.html', form=form)

        # Проверяем, что новый пароль не совпадает со старым
        if check_password_hash(current_user.password_hash, form.new_password.data):
            flash('Новый пароль не должен совпадать с текущим.', 'danger')
            return render_template('change_password.html', form=form)

        try:
            # Сохраняем старый пароль
            old_password = OldPassword(
                user_id=current_user.id,
                password_hash=current_user.password_hash
            )
            db.session.add(old_password)

            # Устанавливаем новый пароль
            current_user.password_hash = generate_password_hash(form.new_password.data)

            db.session.commit()

            log_user_action(current_user, "PASSWORD_CHANGED", "Пароль успешно изменен")

            flash('Пароль успешно изменен.', 'success')
            return redirect(url_for('profile'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error changing password: {str(e)}")
            flash('Ошибка при изменении пароля. Пожалуйста, попробуйте позже.', 'danger')

    return render_template('change_password.html', form=form)

@auth.route('/telegram-callback')
@login_required
def telegram_callback():
    """Простой callback для Telegram Widget"""
    # Данные уже обрабатываются через JavaScript, поэтому просто редиректим
    flash('Telegram успешно привязан!', 'success')
    return redirect(url_for('profile'))