import logging
import uuid
import os
import shutil
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
import mimetypes
from config import Config
from query_optimizer import query_optimizer
from session_manager import session_manager
import requests
from flask import Blueprint, render_template, jsonify, request, flash, redirect, url_for, current_app, abort
from flask_login import login_required, current_user
from extensions import cache
from forms import TicketReplyForm, SendMessageForm, BroadcastMessageForm, VolunteerForm
from logger import log_user_action
from models import db, User, AnketaResponse, Song, AudioMessage, UserLog, SecondAnketaResponse, ThirdAnketaResponse, \
    OneTimeToken, FourthAnketaResponse, SupportTicket, TicketMessage, PasswordResetToken, Invitation, Volunteer, \
    UserTestAttempt, UserTestAnswer, QuestionBank, PreliminaryShiftParticipant, ShiftParticipant
from datetime import datetime, timedelta
import json
from decorators import rate_limit, root_required, protect_user_management, protect_user_management_get, \
    protect_user_management, protect_user_management_get  # Импортируем декоратор
from email_sender import send_ban_notification, send_status_notification, send_ticket_reply_notification, \
    send_ticket_status_notification, send_password_reset_email, send_account_deletion_notification, \
    send_direct_message_email, send_telegram_message, send_user_notification
from task_queue import queue
from tasks import send_password_reset_email_task

admin = Blueprint('admin', __name__)

@admin.before_request
def restrict_admin_to_admins():
    # Для API-запросов отдаём JSON (401/403), а не HTML-редирект:
    # фронт по API сам решает, куда перенаправлять пользователя.
    wants_json = request.path.startswith('/api/') or request.is_json

    if not current_user.is_authenticated:
        if wants_json:
            return jsonify({'success': False, 'message': 'Требуется вход.'}), 401
        return redirect(url_for('auth.login'))
    if current_user.role not in ['admin', 'root']:
        if wants_json:
            return jsonify({'success': False,
                            'message': 'Требуются права администратора.'}), 403
        flash('Доступ запрещен.', 'danger')
        return redirect(url_for('index'))
def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in ['admin', 'root']:
            if request.path.startswith('/api/') or request.is_json:
                return jsonify({'success': False,
                                'message': 'Требуются права администратора.'}), 403
            flash('Доступ запрещен.', 'danger')
            return redirect(url_for('index'))
        return f(*args, **kwargs)

    return decorated_function


@admin.before_request
def check_admin_permissions():
    """Глобальная проверка прав для админки"""
    if not current_user.is_authenticated:
        return

    # Проверяем, что пользователь имеет права админа
    if not current_user.is_admin():
        if request.path.startswith('/api/') or request.is_json:
            return jsonify({'success': False,
                            'message': 'Требуются права администратора.'}), 403
        flash('Доступ запрещен. Требуются права администратора.', 'danger')
        return redirect(url_for('index'))

    # Логируем доступ к админке

@admin.route('/admin')
@login_required
@admin_required
def admin_dashboard():
    stats = {
        'total_users': User.query.count(),
        'active_users': User.query.filter_by(is_banned=False).count(),
        'completed_anketa': User.query.filter_by(anketa_completed=True).count(),
        'telegram_linked': User.query.filter_by(telegram_linked=True).count(),
        'email_verified': User.query.filter_by(email_verified=True).count(),
        'second_anketa_completed': User.query.filter_by(second_anketa_completed=True).count(),
        'third_anketa_completed': User.query.filter_by(third_anketa_completed=True).count(),
        'fourth_anketa_completed': User.query.filter_by(fourth_anketa_completed=True).count(),
        'test_completed': User.query.filter_by(test_completed=True).count()
    }
    return render_template('admin/dashboard.html', stats=stats)


@admin.route('/admin/users')
@login_required
@admin_required
def user_management():
    users = query_optimizer.get_admin_users_list()
    return render_template('admin/users.html', users=users)


@admin.route('/admin/user/<int:user_id>')
@login_required
@admin_required

@protect_user_management_get
def user_detail(user_id):
    user = query_optimizer.get_user_detail_optimized(user_id)
    if not user:
        flash('Пользователь не найден', 'danger')
        return redirect(url_for('admin.user_management'))
    return render_template('admin/user_detail.html', user=user)


@admin.route('/admin/anketas')
@login_required
@admin_required
def anketas_list():
    responses = AnketaResponse.query.all()
    return render_template('admin/anketas.html', responses=responses)


@admin.route('/admin/anketa/<int:anketa_id>')
@login_required
@admin_required
def anketa_detail(anketa_id):
    response = db.session.get(AnketaResponse, anketa_id)
    return render_template('admin/anketa_detail.html', response=response)


# Новый маршрут для просмотра логов
@admin.route('/admin/logs')
@login_required
@root_required
def view_logs():

    page = request.args.get('page', 1, type=int)
    per_page = 50
    logs_enabled = current_app.config["LOGS"]

    logs = []
    if logs_enabled:
        logs = logs = UserLog.query.order_by(UserLog.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    else:
        logs = logs = UserLog.query.order_by(UserLog.created_at.desc()).paginate(page=page, per_page=per_page,
                                                                                 error_out=True)
    return render_template("admin/logs.html",
                           logs=logs,
                           logs_enabled=logs_enabled)


# --- Трекинг запросов (request_id, «брандмауэр») -------------------------------
@admin.route('/admin/requests')
@login_required
@root_required
def request_logs():
    """Лог HTTP-запросов: request_id, IP, пользователь, статус, длительность.

    Плюс «подсветка» связок: один IP — несколько аккаунтов (возможные
    мультиаккаунты). Данные — из Redis (срок жизни лога — 7 дней).

    Параметры:
      rid — прямой переход к деталям запроса (поиск по номеру из ответа)
      ip / uid — фильтр по IP или пользователю
      errors=1 — только ошибки (5xx и необработанные исключения)
      limit — сколько записей показать
    """
    import requestlog

    # Поиск по request_id (номер из X-Request-ID / страницы 500) → детали
    rid = request.args.get('rid', '').strip()
    if rid:
        return redirect(url_for('admin.request_detail', request_id=rid))

    ip = request.args.get('ip', '').strip()
    uid = request.args.get('uid', type=int)
    errors_only = request.args.get('errors') == '1'
    limit = min(request.args.get('limit', 200, type=int) or 200, 1000)

    if errors_only:
        entries = requestlog.error_entries(limit)
        mode = 'errors'
    elif ip:
        entries = requestlog.entries_by_ip(ip, limit)
        mode = 'ip'
    elif uid:
        entries = requestlog.entries_by_user(uid, limit)
        mode = 'user'
    else:
        entries = requestlog.recent_entries(limit)
        mode = 'recent'

    links = requestlog.ip_account_links()

    # Человекочитаемое время для шаблона
    from datetime import datetime
    for e in entries:
        try:
            e['when'] = datetime.fromtimestamp(e['ts']).strftime('%d.%m.%Y %H:%M:%S')
        except (KeyError, TypeError, ValueError, OSError):
            e['when'] = '-'

    return render_template('admin/requests.html',
                           entries=entries, links=links,
                           ip=ip, uid=uid, limit=limit, mode=mode,
                           errors_only=errors_only)


@admin.route('/admin/requests/<request_id>')
@login_required
@root_required
def request_detail(request_id):
    """Детали одного запроса по request_id.

    Всё, что известно о запросе: путь, метод, параметры, IP, пользователь,
    User-Agent, referer, длительность, ошибка (тип, сообщение, полный стек)
    и «окружение» — соседние запросы того же IP/пользователя (±5 минут).
    """
    import requestlog
    from datetime import datetime

    entry = requestlog.entry_by_id(request_id)
    if not entry:
        flash('Запрос не найден: возможно, истёк срок хранения лога (7 дней).',
              'warning')
        return redirect(url_for('admin.request_logs'))

    tb = requestlog.error_traceback(request_id)
    neighbors = requestlog.neighbors(entry)

    def when(ts):
        try:
            return datetime.fromtimestamp(ts).strftime('%d.%m.%Y %H:%M:%S')
        except (TypeError, ValueError, OSError):
            return '-'

    entry['when'] = when(entry.get('ts'))
    for n in neighbors:
        n['when'] = when(n.get('ts'))

    return render_template('admin/request_detail.html',
                           e=entry, tb=tb, neighbors=neighbors)


# API endpoints for admin actions
@admin.route('/api/admin/reset-anketa', methods=['POST'])
@login_required
@admin_required
@rate_limit(limit=10, window=60)
def api_reset_anketa():
    data = request.get_json()
    user_id = data.get('user_id')

    user = User.query.get(user_id)
    if user:
        try:
            # Сбрасываем флаги заполнения всех анкет
            user.anketa_completed = False
            user.second_anketa_completed = False
            user.third_anketa_completed = False
            user.fourth_anketa_completed = False

            # Удаляем все токены
            OneTimeToken.query.filter_by(user_id=user_id).delete()

            # Удаляем ВСЕ анкеты пользователя (а не только первую)
            AnketaResponse.query.filter_by(user_id=user_id).delete()
            SecondAnketaResponse.query.filter_by(user_id=user_id).delete()
            ThirdAnketaResponse.query.filter_by(user_id=user_id).delete()
            FourthAnketaResponse.query.filter_by(user_id=user_id).delete()

            db.session.commit()

            # Логируем действие


            # Сообщаем пользователю, что его анкеты обнулены
            try:
                from notifications import notify_user
                notify_user(user, 'Анкеты обнулены',
                            'Организаторы сбросили ваши ответы — задания нужно пройти заново.',
                            link='/volunteer-school')
            except Exception as e:
                current_app.logger.error(f"Failed to notify reset: {str(e)}")

            return jsonify({'success': True, 'message': 'Все анкеты пользователя полностью обнулены'})
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error resetting anketa for user {user_id}: {str(e)}")
            return jsonify({'success': False, 'message': f'Ошибка при обнулении анкет: {str(e)}'})

    return jsonify({'success': False, 'message': 'Пользователь не найден'})
# Эндпоинт для удаления анкеты (админ)
@admin.route('/api/admin/delete-anketa', methods=['POST'])
@login_required
@root_required  # Только root может удалять анкеты
@rate_limit(limit=10, window=60)
def delete_anketa():
    data = request.get_json()
    user_id = data.get('user_id')

    user = db.session.get(User, user_id) if user_id else None

    if user:
        try:
            # Сбрасываем флаги заполнения всех анкет
            user.anketa_completed = False
            user.second_anketa_completed = False
            user.third_anketa_completed = False
            user.fourth_anketa_completed = False
            user.test_completed = False

            # Удаляем все токены
            OneTimeToken.query.filter_by(user_id=user_id).delete()

            # Удаляем ВСЕ анкеты пользователя (а не только первую)
            AnketaResponse.query.filter_by(user_id=user_id).delete()
            SecondAnketaResponse.query.filter_by(user_id=user_id).delete()
            ThirdAnketaResponse.query.filter_by(user_id=user_id).delete()
            FourthAnketaResponse.query.filter_by(user_id=user_id).delete()

            # Удаляем данные теста
            UserTestAttempt.query.filter_by(user_id=user_id).delete()
            # UserTestAnswer удалится автоматически через cascade

            db.session.commit()

            # Логируем действие


            try:
                from notifications import notify_user
                notify_user(user, 'Анкеты и тест обнулены',
                            'Организаторы сбросили ваши ответы и результат теста — задания нужно пройти заново.',
                            link='/volunteer-school')
            except Exception as e:
                current_app.logger.error(f"Failed to notify delete-anketa: {str(e)}")

            return jsonify({'success': True, 'message': 'Все анкеты пользователя полностью обнулены'})
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error resetting anketa for user {user_id}: {str(e)}")
            return jsonify({'success': False, 'message': f'Ошибка при обнулении анкет: {str(e)}'})

    return jsonify({'success': False, 'message': 'Пользователь не найден'})


@admin.route('/api/admin/recent-activities')
@login_required
@admin_required
def recent_activities():
    """Получение последних активностей для dashboard"""
    try:
        # Берем последние 10 действий (исключая Telegram)
        activities = UserLog.query.filter(
            ~UserLog.action_type.in_(['TELEGRAM_LINKED', 'TELEGRAM_LOGIN'])
        ).order_by(UserLog.created_at.desc()).limit(10).all()

        activities_list = []
        for activity in activities:
            activities_list.append({
                'id': activity.id,
                'action_type': activity.action_type,
                'action_details': activity.action_details,
                'user_name': f"{activity.user.first_name} {activity.user.last_name}" if activity.user else "Аноним",
                'username': activity.user.username if activity.user else None,
                'created_at': activity.created_at.isoformat(),
                'ip_address': activity.ip_address
            })

        return jsonify({'success': True, 'activities': activities_list})
    except Exception as e:
        current_app.logger.error(f"Error getting recent activities: {str(e)}")
        return jsonify({'success': False, 'activities': []})


@admin.route('/api/admin/users-same-ip')
@login_required
@admin_required
def get_users_same_ip():
    """Получение пользователей с одинаковыми IP"""
    try:
        from sqlalchemy import func

        # Находим IP, которые встречаются у нескольких пользователей в REGISTRATION или LOGIN
        ip_counts = db.session.query(
            UserLog.ip_address,
            func.count(func.distinct(UserLog.user_id)).label('user_count')
        ).filter(
            UserLog.ip_address.isnot(None),
            UserLog.ip_address != '',
            UserLog.action_type.in_(['REGISTRATION', 'LOGIN'])
        ).group_by(UserLog.ip_address).having(
            func.count(func.distinct(UserLog.user_id)) > 1
        ).all()

        same_ip_users = []
        for ip_addr, user_count in ip_counts:
            # Получаем пользователей для этого IP
            users_on_ip = User.query.join(
                UserLog, User.id == UserLog.user_id
            ).filter(
                UserLog.ip_address == ip_addr,
                UserLog.action_type.in_(['REGISTRATION', 'LOGIN'])
            ).distinct(User.id).all()

            if len(users_on_ip) > 1:
                user_data = []
                for user in users_on_ip:
                    # Находим последнюю активность пользователя с этим IP
                    last_activity = UserLog.query.filter(
                        UserLog.user_id == user.id,
                        UserLog.ip_address == ip_addr
                    ).order_by(UserLog.created_at.desc()).first()

                    user_data.append({
                        'id': user.id,
                        'username': user.username,
                        'name': f"{user.first_name} {user.last_name}",
                        'last_action': last_activity.action_type if last_activity else 'unknown',
                        'last_action_time': last_activity.created_at if last_activity else None
                    })

                same_ip_users.append({
                    'ip_address': ip_addr,
                    'user_count': len(users_on_ip),
                    'users': user_data
                })

        return jsonify({'success': True, 'same_ip_users': same_ip_users})
    except Exception as e:
        current_app.logger.error(f"Error getting same IP users: {str(e)}")
        return jsonify({'success': False, 'same_ip_users': []})


@admin.route('/api/admin/same-ip-addresses')
@login_required
@admin_required
def get_same_ip_addresses():
    """Получение списка IP, которые встречаются у нескольких пользователей"""
    try:
        from sqlalchemy import func

        ip_counts = db.session.query(
            UserLog.ip_address,
            func.count(func.distinct(UserLog.user_id)).label('user_count')
        ).filter(
            UserLog.ip_address.isnot(None),
            UserLog.ip_address != ''
        ).group_by(UserLog.ip_address).having(
            func.count(func.distinct(UserLog.user_id)) > 1
        ).all()

        same_ips = [ip for ip, count in ip_counts if ip]
        return jsonify({'success': True, 'same_ips': same_ips})
    except Exception as e:
        current_app.logger.error(f"Error getting same IP addresses: {str(e)}")
        return jsonify({'success': False, 'same_ips': []})


@admin.route('/api/admin/block-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management
@rate_limit(limit=10, window=60)
def api_block_user():
    data = request.get_json()
    user_id = data.get('user_id')

    user = User.query.get(user_id)
    if user:
        # Дополнительная проверка для admin
        if current_user.role == 'admin' and not current_user.can_manage_user(user):
            return jsonify({'success': False, 'message': 'Недостаточно прав'}), 403

        user.is_banned = True
        db.session.commit()

        from async_tasks import send_ban_notification_task
        send_ban_notification_task(current_app._get_current_object(), user.id)

        # Уведомление на сайте + в Telegram (пользователь больше не зайдёт —
        # увидит хотя бы в Telegram, если бот привязан)
        try:
            from notifications import notify_user
            notify_user(user, 'Аккаунт заблокирован',
                        'Ваш аккаунт заблокирован организаторами. Подробности — в поддержке: https://help.wngs.by',
                        link='/')
        except Exception as e:
            current_app.logger.error(f"Failed to notify ban: {str(e)}")

        return jsonify({'success': True})
    return jsonify({'success': False})
@admin.route('/api/admin/update-anketa-status', methods=['POST'])
@login_required
@admin_required
@rate_limit(limit=10, window=60)
def update_anketa_status():
    try:
        if current_user.role not in ['admin', 'root']:
            return jsonify({'success': False, 'message': 'Доступ запрещен'}), 403

        data = request.get_json()

        if not data:
            return jsonify({'success': False, 'message': 'Отсутствуют данные запроса'}), 400

        anketa_id = data.get('anketa_id')
        status = data.get('status')
        rejection_reason = data.get('rejection_reason', '')

        if not anketa_id:
            return jsonify({'success': False, 'message': 'Не указан ID анкеты'}), 400

        if not status:
            return jsonify({'success': False, 'message': 'Не указан статус'}), 400

        # ОБНОВЛЕННЫЙ СПИСОК СТАТУСОВ
        valid_statuses = ['sent', 'under_review', 'stage1_passed', 'stage2_passed',
                          'stage3_passed', 'stage4_passed', 'approved', 'rejected', 'pending']

        if status not in valid_statuses:
            return jsonify({
                'success': False,
                'message': f'Неверный статус. Допустимые значения: {", ".join(valid_statuses)}'
            }), 400

        anketa = db.session.get(AnketaResponse, anketa_id)
        if not anketa:
            return jsonify({'success': False, 'message': 'Анкета не найдена'}), 404

        old_status = anketa.status
        anketa.status = status

        if status == 'rejected':
            anketa.rejection_reason = rejection_reason
        else:
            anketa.rejection_reason = None

        db.session.commit()

        # Отправляем уведомление если статус изменился
        if old_status != status:
            try:
                from async_tasks import send_status_notification_task
                send_status_notification_task(current_app._get_current_object(), anketa.user.id, old_status, status)
            except Exception as e:
                current_app.logger.error(f"Failed to send status notification: {str(e)}")

            # Уведомление на сайте (колокольчик) + в Telegram
            try:
                from notifications import notify_user
                status_titles = {
                    'sent': 'Отправлено', 'under_review': 'На проверке',
                    'stage1_passed': 'Пройден первый этап', 'stage2_passed': 'Пройден второй этап',
                    'stage3_passed': 'Пройден третий этап', 'stage4_passed': 'Пройден четвёртый этап',
                    'approved': 'Одобрено', 'rejected': 'Отказано', 'pending': 'Ожидает решения',
                }
                if status == 'rejected':
                    body = f'Причина: {rejection_reason or "не указана"}'
                else:
                    body = f'Статус вашей основной анкеты: «{status_titles.get(status, status)}».'
                notify_user(anketa.user, f'Статус анкеты: {status_titles.get(status, status)}',
                            body, link='/profile')
            except Exception as e:
                current_app.logger.error(f"Failed to create site notification: {str(e)}")



        return jsonify({
            'success': True,
            'message': 'Статус анкеты обновлен',
            'anketa_id': anketa_id,
            'new_status': status
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating anketa status: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при обновлении статуса'}), 500

@admin.route('/admin/server')
@login_required
@admin_required
def server_management():
    """Страница управления сервером"""
    return render_template('admin/server_management.html')


@admin.route('/api/admin/toggle-server', methods=['POST'])
@login_required
@admin_required
def api_toggle_server():
    """Включение/выключение сервера"""
    try:
        data = request.get_json()
        new_status = data.get('status', True)

        # Здесь можно реализовать логику изменения статуса сервера
        # Например, запись в базу данных или глобальную переменную

        current_app.config['STATUS_SERVER'] = new_status



        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@admin.route('/api/admin/clear-cache', methods=['POST'])
@login_required
@admin_required
def api_clear_cache():
    """Очистка кэша"""
    try:
        # Здесь можно реализовать очистку кэша
        # Например, если используете Redis или Memcached



        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
@admin.route('/api/admin/unblock-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management

@rate_limit(limit=10, window=60)
def api_unblock_user():
    data = request.get_json()
    user_id = data.get('user_id')

    user = User.query.get(user_id)
    if user:
        user.is_banned = False
        db.session.commit()
        return jsonify({'success': True})

    return jsonify({'success': False})


@admin.route('/api/admin/update-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management

@rate_limit(limit=10, window=60)
def api_update_user():
    data = request.get_json()
    user_id = data.get('user_id')

    user = User.query.get(user_id)
    if user:
        user.first_name = data.get('first_name', user.first_name)
        user.last_name = data.get('last_name', user.last_name)
        user.city = data.get('city', user.city)
        user.role = data.get('role', user.role)

        db.session.commit()
        return jsonify({'success': True})

    return jsonify({'success': False})


@admin.route('/admin/support')
@login_required
@root_required
def admin_support():
    """Админка - список всех тикетов"""
    status_filter = request.args.get('status', 'new')
    page = request.args.get('page', 1, type=int)

    if status_filter == 'all':
        query = SupportTicket.query
    else:
        query = SupportTicket.query.filter_by(status=status_filter)

    tickets = query.order_by(SupportTicket.updated_at.desc()) \
        .paginate(page=page, per_page=20, error_out=False)

    # Статистика
    stats = {
        'new': SupportTicket.query.filter_by(status='new').count(),
        'in_progress': SupportTicket.query.filter_by(status='in_progress').count(),
        'closed': SupportTicket.query.filter_by(status='closed').count(),
        'total': SupportTicket.query.count()
    }

    return render_template('admin/support_tickets.html',
                           tickets=tickets,
                           status_filter=status_filter,
                           stats=stats)


@admin.route('/admin/support/ticket/<int:ticket_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def admin_support_ticket_detail(ticket_id):
    """Админка - детали тикета"""
    from forms import TicketReplyForm  # Добавьте импорт

    ticket = SupportTicket.query.get_or_404(ticket_id)
    form = TicketReplyForm()

    if form.validate_on_submit():
        # Создаем ответ администратора
        message = TicketMessage(
            ticket_id=ticket.id,
            user_id=current_user.id,
            message=form.message.data,
            is_admin_reply=True
        )

        # Обновляем статус
        if ticket.status == 'new':
            ticket.status = 'in_progress'

        ticket.updated_at = datetime.utcnow()
        db.session.add(message)
        db.session.commit()

        # Уведомляем пользователя асинхронно
        from async_tasks import send_ticket_reply_notification_task
        send_ticket_reply_notification_task(current_app._get_current_object(), ticket.id, message.id, True)

        flash('Ответ отправлен пользователю.', 'success')
        return redirect(url_for('admin.admin_support_ticket_detail', ticket_id=ticket_id))

    return render_template('admin/support_ticket_detail.html', ticket=ticket, form=form)


@admin.route('/admin/support/ticket/<int:ticket_id>/update-status', methods=['POST'])
@login_required
@admin_required
def admin_update_ticket_status(ticket_id):
    """Обновление статуса тикета"""
    ticket = SupportTicket.query.get_or_404(ticket_id)
    new_status = request.form.get('status')

    valid_statuses = ['new', 'in_progress', 'closed', 'rejected']
    if new_status not in valid_statuses:
        flash('Неверный статус.', 'danger')
        return redirect(url_for('admin.admin_support_ticket_detail', ticket_id=ticket_id))

    old_status = ticket.status
    ticket.status = new_status
    ticket.updated_at = datetime.utcnow()

    db.session.commit()

    # Уведомляем пользователя об изменении статуса асинхронно
    from async_tasks import send_ticket_status_notification_task
    send_ticket_status_notification_task(current_app._get_current_object(), ticket.id, old_status)

    flash('Статус тикета обновлен.', 'success')
    return redirect(url_for('admin.admin_support_ticket_detail', ticket_id=ticket_id))


# --- JSON API тикетов для админки (этап «перехода на API», §8.1) -----------
# Серверные маршруты выше оставлены, API добавлен параллельно.

@admin.route('/api/admin/tickets/<int:ticket_id>')
@login_required
@admin_required
def api_admin_ticket_detail(ticket_id):
    """Тикет с сообщениями (для админки)."""
    from app import _ticket_payload  # общий сериализатор (раздел «JSON API тикетов»)
    ticket = SupportTicket.query.get_or_404(ticket_id)
    return jsonify({'success': True, 'ticket': _ticket_payload(ticket, with_messages=True)})


@admin.route('/api/admin/tickets')
@login_required
@admin_required
def api_admin_tickets_list():
    """Список всех тикетов (+ фильтр ?status=new)."""
    status_filter = request.args.get('status')
    query = SupportTicket.query
    if status_filter:
        query = query.filter_by(status=status_filter)
    tickets = query.order_by(SupportTicket.updated_at.desc()).limit(200).all()

    def payload(t):
        return {
            'id': t.id,
            'subject': t.subject,
            'status': t.status,
            'user': {'id': t.user.id, 'username': t.user.username,
                     'email': t.user.email} if t.user else None,
            'messages_count': len(t.messages),
            'created_at': t.created_at.isoformat() if t.created_at else None,
            'updated_at': t.updated_at.isoformat() if t.updated_at else None,
        }

    return jsonify({'success': True, 'tickets': [payload(t) for t in tickets]})


@admin.route('/api/admin/tickets/<int:ticket_id>/messages', methods=['POST'])
@login_required
@admin_required
@rate_limit(limit=30, window=300, count_get=False)
def api_admin_ticket_reply(ticket_id):
    """Ответ администратора: {message}."""
    ticket = SupportTicket.query.get_or_404(ticket_id)
    data = request.get_json(silent=True) or {}
    message_text = (data.get('message') or '').strip()
    if not message_text:
        return jsonify({'success': False, 'message': 'Пустое сообщение.'}), 400
    if len(message_text) > 5000:
        return jsonify({'success': False, 'message': 'Сообщение слишком длинное.'}), 400

    message = TicketMessage(ticket_id=ticket.id, user_id=current_user.id,
                            message=message_text, is_admin_reply=True)
    if ticket.status == 'new':
        ticket.status = 'in_progress'
    ticket.updated_at = datetime.utcnow()
    db.session.add(message)
    db.session.commit()

    try:
        from async_tasks import send_ticket_reply_notification_task
        send_ticket_reply_notification_task(current_app._get_current_object(),
                                            ticket.id, message.id, True)
    except Exception as e:
        current_app.logger.error(f"Ticket reply notification failed: {e}")

    return jsonify({'success': True, 'message': 'Ответ отправлен пользователю.',
                    'reply': {'id': message.id, 'ticket_id': ticket.id,
                              'message': message.message,
                              'is_admin_reply': True,
                              'created_at': message.created_at.isoformat()}}), 201


@admin.route('/api/admin/tickets/<int:ticket_id>/status', methods=['POST'])
@login_required
@admin_required
def api_admin_ticket_status(ticket_id):
    """Смена статуса: {status: new|in_progress|closed|rejected}."""
    ticket = SupportTicket.query.get_or_404(ticket_id)
    data = request.get_json(silent=True) or {}
    new_status = data.get('status')

    valid_statuses = ['new', 'in_progress', 'closed', 'rejected']
    if new_status not in valid_statuses:
        return jsonify({'success': False,
                        'message': f'Неверный статус. Допустимы: {", ".join(valid_statuses)}'}), 400

    old_status = ticket.status
    ticket.status = new_status
    ticket.updated_at = datetime.utcnow()
    db.session.commit()

    try:
        from async_tasks import send_ticket_status_notification_task
        send_ticket_status_notification_task(current_app._get_current_object(),
                                             ticket.id, old_status)
    except Exception as e:
        current_app.logger.error(f"Ticket status notification failed: {e}")

    return jsonify({'success': True, 'message': 'Статус тикета обновлён.',
                    'status': new_status})



@admin.route('/api/admin/soft-delete-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management

@rate_limit(limit=10, window=60)
def api_soft_delete_user():
    data = request.get_json()
    user_id = data.get('user_id')
    deletion_reason = data.get('deletion_reason', '')

    user = User.query.get(user_id)
    if user:
        # Дополнительная проверка для admin
        if current_user.role == 'admin' and not current_user.can_manage_user(user):
            return jsonify({'success': False, 'message': 'Недостаточно прав'}), 403
        try:
            user.is_deleted = True
            user.deleted_at = datetime.utcnow()
            user.deleted_by = current_user.id

            # Разлогиниваем пользователя, если он онлайн
            from flask_login import logout_user
            # Здесь мы не можем напрямую разлогинить пользователя,
            # но при следующем запросе система сама его разлогинит

            db.session.commit()

            # Отправляем уведомление на email асинхронно
            from async_tasks import send_account_deletion_notification_task
            send_account_deletion_notification_task(current_app._get_current_object(), user.email, user.first_name, user.last_name, deletion_reason)


            return jsonify({'success': True, 'message': 'Пользователь удален'})
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error soft deleting user {user_id}: {str(e)}")
            return jsonify({'success': False, 'message': f'Ошибка при удалении: {str(e)}'})

    return jsonify({'success': False, 'message': 'Пользователь не найден'})

@admin.route('/api/admin/restore-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management
@rate_limit(limit=10, window=60)
def api_restore_user():
    data = request.get_json()
    user_id = data.get('user_id')

    user = User.query.get(user_id)
    if user and user.is_deleted:
        try:
            user.is_deleted = False
            user.deleted_at = None
            user.deleted_by = None

            db.session.commit()



            return jsonify({'success': True, 'message': 'Пользователь восстановлен'})
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error restoring user {user_id}: {str(e)}")
            return jsonify({'success': False, 'message': f'Ошибка при восстановлении: {str(e)}'})

    return jsonify({'success': False, 'message': 'Пользователь не найден или не удален'})




@admin.route('/api/admin/send-password-reset', methods=['POST'])
@login_required
@root_required  # Только root может отправлять ссылки восстановления
def api_send_password_reset():
    data = request.get_json()
    user_id = data.get('user_id')

    user = User.query.get(user_id)
    if user and not user.is_deleted:
        try:
            # Удаляем старые токены
            PasswordResetToken.query.filter_by(user_id=user.id, used=False).delete()

            # Создаем новый токен
            token = str(uuid.uuid4())
            reset_token = PasswordResetToken(
                user_id=user.id,
                token=token,
                expires_at=datetime.utcnow() + timedelta(hours=24)
            )

            db.session.add(reset_token)
            db.session.commit()

            # Отправляем email
            queue.enqueue(send_password_reset_email_task, user.email, token, user.first_name, True)



            return jsonify({'success': True, 'message': 'Ссылка для восстановления отправлена'})

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Error sending password reset: {str(e)}")
            return jsonify({'success': False, 'message': f'Ошибка: {str(e)}'})

    return jsonify({'success': False, 'message': 'Пользователь не найден'})

@admin.route('/admin/send-message/<int:user_id>', methods=['GET', 'POST'])
@login_required
@admin_required
@protect_user_management
def send_message_to_user(user_id):
    user = User.query.get_or_404(user_id)
    form = SendMessageForm()

    if form.validate_on_submit():
        try:
            # Используем асинхронную систему уведомлений
            from async_tasks import send_user_notification_task
            send_user_notification_task(current_app._get_current_object(), user.id, form.subject.data, form.message.data, form.send_email.data, form.send_telegram.data)

            # Формируем сообщение о результате
            message_parts = []
            if form.send_email.data:
                message_parts.append("Email отправляется")
            if form.send_telegram.data:
                message_parts.append("Telegram отправляется")

            if message_parts:
                flash(f"Сообщение отправлено в очередь: {', '.join(message_parts)}", 'success')
            else:
                flash("Не выбран ни один способ отправки", 'warning')



            return redirect(url_for('admin.user_detail', user_id=user_id))

        except Exception as e:
            current_app.logger.error(f"Error sending message to user {user_id}: {str(e)}")
            flash('Ошибка при отправке сообщения.', 'danger')

    return render_template('admin/send_message.html', user=user, form=form)

@admin.route('/admin/broadcast', methods=['GET', 'POST'])
@login_required
@root_required
def broadcast_message():
    """Рассылка сообщений пользователям (email / Telegram)."""
    from async_tasks import send_user_notification_task

    form = BroadcastMessageForm()
    success_count = 0
    fail_count = 0

    if form.validate_on_submit():
        target_group = form.target_group.data
        send_email = bool(form.send_email.data)
        send_telegram = bool(form.send_telegram.data)

        # Целевая группа пользователей
        query = User.query.filter_by(is_deleted=False, is_banned=False)
        if target_group == 'with_telegram':
            query = query.filter(User.telegram_linked.is_(True))
        elif target_group == 'with_email':
            query = query.filter(User.email_verified.is_(True))
        elif target_group == 'completed_anketa':
            query = query.filter(User.anketa_completed.is_(True))

        users_to_notify = query.all()

        for user in users_to_notify:
            try:
                send_user_notification_task(
                    current_app._get_current_object(),
                    user.id,
                    form.subject.data,
                    form.message.data,
                    send_email,
                    send_telegram,
                )
                success_count += 1
            except Exception as e:
                current_app.logger.error(f"Error sending broadcast to user {user.id}: {str(e)}")
                fail_count += 1

        if fail_count == 0:
            flash(f'Рассылка поставлена в очередь для {success_count} пользователей.', 'success')
        else:
            flash(f'Рассылка: {success_count} в очередь, ошибок: {fail_count}.', 'warning')
        return redirect(url_for('admin.broadcast_message'))

    return render_template('admin/broadcast.html', form=form)


@admin.route('/api/admin/check-telegram-bot')
@login_required
@admin_required
def check_telegram_bot():
    """Проверка статуса Telegram бота"""
    try:
        bot_token = current_app.config.get('TELEGRAM_BOT_TOKEN')
        if not bot_token:
            return jsonify({'success': False, 'message': 'Токен бота не настроен'})

        url = f"https://api.telegram.org/bot{bot_token}/getMe"
        response = requests.get(url, timeout=10)

        if response.status_code == 200:
            data = response.json()
            if data.get('ok'):
                bot_info = data.get('result', {})
                return jsonify({
                    'success': True,
                    'bot_username': bot_info.get('username'),
                    'bot_name': bot_info.get('first_name')
                })
            else:
                return jsonify({'success': False, 'message': data.get('description', 'Неизвестная ошибка')})
        else:
            return jsonify({'success': False, 'message': f'HTTP ошибка: {response.status_code}'})

    except Exception as e:
        return jsonify({'success': False, 'message': f'Ошибка: {str(e)}'})


@admin.route('/admin/songs')
@login_required
@root_required
def admin_songs():
    if not current_user.is_admin():
        flash('Доступ запрещён', 'danger')
        return redirect(url_for('index'))

    songs = Song.query.order_by(Song.order).all()
    return render_template('admin/admin_songs.html', songs=songs)


@admin.route('/api/admin/songs', methods=['POST'])
@login_required
@root_required
def admin_create_song():
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        data = request.get_json()

        song = Song(
            title=data.get('title'),
            artist=data.get('artist', 'Отряд "Крылья"'),
            filename=data.get('filename'),
            lyrics=data.get('lyrics'),
            order=data.get('order', 0),
            is_active=data.get('is_active', True)
        )

        db.session.add(song)
        db.session.commit()

        return jsonify({'success': True, 'message': 'Песня успешно добавлена'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating song: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при добавлении песни'}), 500


@admin.route('/api/admin/songs/<int:song_id>', methods=['GET'])
@login_required
@root_required
def admin_get_song(song_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    song = Song.query.get_or_404(song_id)
    return jsonify({
        'success': True,
        'song': {
            'id': song.id,
            'title': song.title,
            'artist': song.artist,
            'filename': song.filename,
            'lyrics': song.lyrics,
            'order': song.order,
            'is_active': song.is_active
        }
    })


@admin.route('/api/admin/songs/<int:song_id>', methods=['PUT'])
@login_required
@root_required
def admin_update_song(song_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        song = Song.query.get_or_404(song_id)
        data = request.get_json()

        song.title = data.get('title', song.title)
        song.artist = data.get('artist', song.artist)
        song.filename = data.get('filename', song.filename)
        song.lyrics = data.get('lyrics', song.lyrics)
        song.order = data.get('order', song.order)
        song.is_active = data.get('is_active', song.is_active)

        db.session.commit()

        return jsonify({'success': True, 'message': 'Песня успешно обновлена'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating song: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при обновлении песни'}), 500


@admin.route('/api/admin/songs/<int:song_id>', methods=['DELETE'])
@login_required
@root_required
def admin_delete_song(song_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        song = Song.query.get_or_404(song_id)
        db.session.delete(song)
        db.session.commit()

        return jsonify({'success': True, 'message': 'Песня успешно удалена'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting song: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при удалении песни'}), 500


@admin.route('/admin/invitations')
@login_required
@root_required
def admin_invitations():
    if not current_user.is_admin():
        flash('Доступ запрещён', 'danger')
        return redirect(url_for('index'))

    invitations = Invitation.query.order_by(Invitation.created_at.desc()).all()
    return render_template('admin/admin_invitations.html', invitations=invitations)


@admin.route('/api/admin/invitations', methods=['POST'])
@login_required
@root_required
def admin_create_invitation():
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        data = request.get_json()

        # Проверяем обязательные поля
        code = data.get('code', '').strip()
        password = data.get('password', '').strip()

        if not code or not password:
            return jsonify({'success': False, 'message': 'Заполните код и пароль приглашения'}), 400

        # Проверяем уникальность кода
        existing = Invitation.query.filter_by(code=code).first()
        if existing:
            return jsonify({'success': False, 'message': 'Код приглашения уже существует'}), 400

        # Обрабатываем max_uses
        max_uses_str = data.get('max_uses', '1')
        try:
            max_uses = int(max_uses_str) if max_uses_str and max_uses_str not in ['', 'None'] else 1
        except (ValueError, TypeError):
            max_uses = 1

        # Обрабатываем expires_days
        expires_days_str = data.get('expires_days', '30')
        expires_at = None

        if expires_days_str and expires_days_str not in ['', 'None']:
            try:
                expires_days = int(expires_days_str)
                expires_at = datetime.utcnow() + timedelta(days=expires_days)
            except (ValueError, TypeError):
                expires_at = datetime.utcnow() + timedelta(days=30)
        else:
            expires_at = datetime.utcnow() + timedelta(days=30)

        # Создаем приглашение
        invitation = Invitation(
            code=code,
            password_hash=generate_password_hash(password),
            max_uses=max_uses,
            created_by=current_user.id,
            expires_at=expires_at,
            is_active=True
        )

        db.session.add(invitation)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'Приглашение успешно создано! Код: {code}, максимальное использование: {max_uses} раз'
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating invitation: {str(e)}", exc_info=True)
        return jsonify({
            'success': False,
            'message': f'Ошибка при создании приглашения: {str(e)}'
        }), 500

@admin.route('/api/admin/invitations/<int:invitation_id>/toggle', methods=['POST'])
@login_required
@root_required
def admin_toggle_invitation(invitation_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        invitation = Invitation.query.get_or_404(invitation_id)
        invitation.is_active = not invitation.is_active
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'Приглашение {"активировано" if invitation.is_active else "деактивировано"}',
            'is_active': invitation.is_active
        })
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error toggling invitation: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при изменении статуса'}), 500


@admin.route('/api/admin/invitations/<int:invitation_id>', methods=['DELETE'])
@login_required
@root_required
def admin_delete_invitation(invitation_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'message': 'Доступ запрещён'}), 403

    try:
        invitation = Invitation.query.get_or_404(invitation_id)
        db.session.delete(invitation)
        db.session.commit()

        return jsonify({'success': True, 'message': 'Приглашение успешно удалено'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting invitation: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка при удалении приглашения'}), 500

# ---------------------------------------------------------------------------
# Локальное файловое хранилище (бывший внешний S3 storage-623.s3hoster.by).
# Хост S3 больше не существует в DNS, поэтому все файлы раздаются локально
# из static/s3/<bucket>/<key> по URL /static/s3/<bucket>/<key>.
# ---------------------------------------------------------------------------
S3_ALLOWED_BUCKETS = ('gallery', 'index', 'wngs', 'ludi', 'music', 'zubronok')


def _s3_root():
    """Корень локального файлового хранилища."""
    return os.path.abspath(os.path.join(current_app.static_folder, 's3'))


def _s3_safe_path(bucket, key):
    """Безопасный путь к файлу (защита от выхода за пределы хранилища)."""
    if bucket not in S3_ALLOWED_BUCKETS:
        raise ValueError(f'Неизвестный bucket: {bucket}')
    root = _s3_root()
    path = os.path.abspath(os.path.join(root, bucket, (key or '').lstrip('/')))
    if path != root and not path.startswith(root + os.sep):
        raise ValueError('Недопустимый путь файла')
    return path


def upload_to_s3(file_obj, key, content_type=None):
    """Сохраняет файл в локальное хранилище и возвращает публичный URL."""
    bucket = current_app.config.get('S3_PP_BUCKET', 'ludi')
    path = _s3_safe_path(bucket, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    file_obj.save(path)
    return f"/static/s3/{bucket}/{(key or '').lstrip('/')}"


def normalize_instagram_url(raw_url):
    if not raw_url:
        return None
    raw_url = raw_url.strip()
    # Если уже содержит протокол – оставляем как есть
    if raw_url.startswith(('http://', 'https://')):
        return raw_url
    # Если есть слеш, предполагаем, что это домен с путём
    if '/' in raw_url:
        return 'https://' + raw_url
    # Иначе считаем, что это только логин
    return 'https://instagram.com/' + raw_url.lstrip('@')


@admin.route('/admin/s3')
@login_required
@root_required  # только root может управлять файлами
def s3_manager():
    """Страница управления S3"""
    buckets = ['gallery', 'index', 'wngs', 'ludi', 'music', 'zubronok']
    return render_template('admin/s3_manager.html', buckets=buckets)

@admin.route('/api/admin/s3/list')
@login_required
@root_required
def s3_list():
    """Возвращает список файлов и папок в указанном bucket/prefix"""
    bucket = request.args.get('bucket')
    prefix = request.args.get('prefix', '')
    if not bucket:
        return jsonify({'success': False, 'message': 'Bucket не указан'}), 400

    try:
        # Локальное хранилище: list директорий по префиксу
        base = _s3_safe_path(bucket, prefix)
        folders, files = [], []

        if os.path.isdir(base):
            for entry in sorted(os.scandir(base), key=lambda e: e.name):
                if entry.is_dir(follow_symlinks=True):
                    folders.append({
                        'name': entry.name,
                        'path': (prefix + entry.name + '/').lstrip('/')
                    })
                else:
                    st = entry.stat(follow_symlinks=True)
                    files.append({
                        'name': entry.name,
                        'path': (prefix + entry.name).lstrip('/'),
                        'size': st.st_size,
                        'last_modified': datetime.fromtimestamp(st.st_mtime).isoformat(),
                        'etag': f'{st.st_mtime_ns:x}'
                    })

        return jsonify({
            'success': True,
            'bucket': bucket,
            'prefix': prefix,
            'folders': folders,
            'files': files
        })
    except (ValueError, OSError) as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin.route('/api/admin/s3/upload', methods=['POST'])
@login_required
@root_required
def s3_upload():
    """Загрузка файла в S3"""
    bucket = request.form.get('bucket')
    prefix = request.form.get('prefix', '')
    if not bucket:
        return jsonify({'success': False, 'message': 'Bucket не указан'}), 400

    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'Файл не найден'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'Файл не выбран'}), 400

    # Безопасное имя файла
    filename = secure_filename(file.filename)
    # Полный ключ
    key = os.path.join(prefix, filename).replace('\\', '/')

    # Определяем Content-Type
    content_type = file.content_type or mimetypes.guess_type(filename)[0] or 'application/octet-stream'

    try:
        path = _s3_safe_path(bucket, key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        file.save(path)
        return jsonify({'success': True, 'message': 'Файл загружен', 'key': key})
    except (ValueError, OSError) as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin.route('/api/admin/s3/delete', methods=['POST'])
@login_required
@root_required
def s3_delete():
    """Удаление объекта (файла или папки)"""
    data = request.get_json()
    bucket = data.get('bucket')
    key = data.get('key')
    if not bucket or not key:
        return jsonify({'success': False, 'message': 'Bucket и ключ обязательны'}), 400

    try:
        path = _s3_safe_path(bucket, key)
        if key.endswith('/'):  # папка
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
        return jsonify({'success': True, 'message': 'Объект удалён'})
    except (ValueError, OSError) as e:
        return jsonify({'success': False, 'message': str(e)}), 500
@admin.route('/api/admin/s3/rename', methods=['POST'])
@login_required
@root_required
def s3_rename():
    """Переименование объекта (копирование + удаление)"""
    data = request.get_json()
    bucket = data.get('bucket')
    old_key = data.get('old_key')
    new_key = data.get('new_key')
    if not bucket or not old_key or not new_key:
        return jsonify({'success': False, 'message': 'Bucket, старый и новый ключи обязательны'}), 400

    if old_key == new_key:
        return jsonify({'success': False, 'message': 'Имена совпадают'}), 400

    try:
        old_path = _s3_safe_path(bucket, old_key)
        new_path = _s3_safe_path(bucket, new_key)
        os.makedirs(os.path.dirname(new_path), exist_ok=True)
        os.rename(old_path, new_path)
        return jsonify({'success': True, 'message': 'Объект переименован'})
    except (ValueError, OSError) as e:
        return jsonify({'success': False, 'message': str(e)}), 500
@admin.route('/api/admin/s3/create-folder', methods=['POST'])
@login_required
@root_required
def s3_create_folder():
    """Создание папки (пустого объекта с / на конце)"""
    data = request.get_json()
    bucket = data.get('bucket')
    folder_path = data.get('folder_path')
    if not bucket or not folder_path:
        return jsonify({'success': False, 'message': 'Bucket и путь папки обязательны'}), 400

    # Убедимся, что путь заканчивается на '/'
    if not folder_path.endswith('/'):
        folder_path += '/'

    try:
        path = _s3_safe_path(bucket, folder_path)
        os.makedirs(path, exist_ok=True)
        return jsonify({'success': True, 'message': 'Папка создана', 'path': folder_path})
    except (ValueError, OSError) as e:
        return jsonify({'success': False, 'message': str(e)}), 500
@admin.route('/avolunteers')
@login_required
@admin_required
def volunteers_list():
    search = request.args.get('search', '')
    page = request.args.get('page', 1, type=int)
    per_page = 20

    query = Volunteer.query
    if search:
        query = query.filter(Volunteer.full_name.ilike(f'%{search}%'))
    pagination = query.order_by(Volunteer.full_name).paginate(page=page, per_page=per_page)
    volunteers = pagination.items

    # Если запрос через AJAX, рендерим только таблицу
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render_template('admin/volunteers/_table.html',
                               volunteers=volunteers, pagination=pagination)

    return render_template('admin/volunteers/list.html',
                           volunteers=volunteers, pagination=pagination)


@admin.route('/avolunteers/create', methods=['GET', 'POST'])
@login_required
@admin_required
def volunteers_create():
    form = VolunteerForm()
    if form.validate_on_submit():
        # Нормализация Instagram
        instagram = normalize_instagram_url(form.instagram_url.data)

        # Создаём волонтёра без photo_url (пока не знаем ID)
        volunteer = Volunteer(
            full_name=form.full_name.data,
            photo_url=None,
            instagram_url=instagram,
            description=form.description.data,
            shifts=form.shifts.data
        )
        db.session.add(volunteer)
        db.session.flush()  # получаем ID

        # Обработка загруженного файла (если есть)
        if 'photo_file' in request.files:
            file = request.files['photo_file']
            if file and file.filename:
                # Проверка расширения
                ext = os.path.splitext(file.filename)[1].lower()
                if ext not in ['.jpg', '.jpeg', '.png', '.gif']:
                    flash('Недопустимый формат файла. Разрешены: jpg, jpeg, png, gif', 'danger')
                    db.session.rollback()
                    return render_template('admin/volunteers/form.html', form=form, title='Создание волонтёра')

                # Проверка размера (до 5 МБ)
                file.seek(0, os.SEEK_END)
                size = file.tell()
                file.seek(0)
                if size > 5 * 1024 * 1024:
                    flash('Файл слишком большой. Максимум 5 МБ', 'danger')
                    db.session.rollback()
                    return render_template('admin/volunteers/form.html', form=form, title='Создание волонтёра')

                try:
                    key = f"/v1/{volunteer.id}{ext}"
                    url = upload_to_s3(file, key, file.content_type)
                    volunteer.photo_url = url
                except Exception as e:
                    db.session.rollback()
                    current_app.logger.error(f"S3 upload error: {str(e)}")
                    flash(f'Ошибка загрузки фото: {str(e)}', 'danger')
                    return render_template('admin/volunteers/form.html', form=form, title='Создание волонтёра')
            else:
                # Файл не выбран – используем photo_url из формы
                volunteer.photo_url = form.photo_url.data or None
        else:
            volunteer.photo_url = form.photo_url.data or None

        try:
            db.session.commit()

            flash('Волонтёр успешно создан', 'success')
            return redirect(url_for('admin.volunteers_list'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Database error: {str(e)}")
            flash(f'Ошибка сохранения: {str(e)}', 'danger')
            return render_template('admin/volunteers/form.html', form=form, title='Создание волонтёра')

    return render_template('admin/volunteers/form.html', form=form, title='Создание волонтёра')


@admin.route('/avolunteers/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def volunteers_edit(id):
    volunteer = Volunteer.query.get_or_404(id)
    form = VolunteerForm(obj=volunteer)

    if form.validate_on_submit():
        # Нормализация Instagram
        instagram = normalize_instagram_url(form.instagram_url.data)

        # Обновляем основные поля
        volunteer.full_name = form.full_name.data
        volunteer.instagram_url = instagram
        volunteer.description = form.description.data
        volunteer.shifts = form.shifts.data

        # Обработка загруженного файла
        if 'photo_file' in request.files:
            file = request.files['photo_file']
            if file and file.filename:
                ext = os.path.splitext(file.filename)[1].lower()
                if ext not in ['.jpg', '.jpeg', '.png', '.gif']:
                    flash('Недопустимый формат файла. Разрешены: jpg, jpeg, png, gif', 'danger')
                    return render_template('admin/volunteers/form.html', form=form, volunteer=volunteer,
                                           title='Редактирование волонтёра')

                file.seek(0, os.SEEK_END)
                size = file.tell()
                file.seek(0)
                if size > 5 * 1024 * 1024:
                    flash('Файл слишком большой. Максимум 5 МБ', 'danger')
                    return render_template('admin/volunteers/form.html', form=form, volunteer=volunteer,
                                           title='Редактирование волонтёра')

                # Удаляем старое фото из локального хранилища (и из бывшего S3)
                if volunteer.photo_url and '/static/s3/' in volunteer.photo_url:
                    old_key = volunteer.photo_url.split('/static/s3/', 1)[1]
                    try:
                        old_path = _s3_safe_path(old_key.split('/', 1)[0],
                                                 old_key.split('/', 1)[1]
                                                 if '/' in old_key else '')
                        if os.path.isfile(old_path):
                            os.remove(old_path)
                    except Exception as e:
                        current_app.logger.warning(f"Could not delete old photo: {str(e)}")

                try:
                    key = f"/v1/{volunteer.id}{ext}"
                    url = upload_to_s3(file, key, file.content_type)
                    volunteer.photo_url = url
                except Exception as e:
                    current_app.logger.error(f"S3 upload error: {str(e)}")
                    flash(f'Ошибка загрузки фото: {str(e)}', 'danger')
                    return render_template('admin/volunteers/form.html', form=form, volunteer=volunteer,
                                           title='Редактирование волонтёра')
            else:
                # Новый файл не загружен – оставляем старое фото или обновляем из поля photo_url
                volunteer.photo_url = form.photo_url.data or volunteer.photo_url
        else:
            volunteer.photo_url = form.photo_url.data or volunteer.photo_url

        try:
            db.session.commit()

            flash('Волонтёр успешно обновлён', 'success')
            return redirect(url_for('admin.volunteers_list'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f"Database error: {str(e)}")
            flash(f'Ошибка сохранения: {str(e)}', 'danger')
            return render_template('admin/volunteers/form.html', form=form, volunteer=volunteer,
                                   title='Редактирование волонтёра')

    return render_template('admin/volunteers/form.html', form=form, volunteer=volunteer,
                           title='Редактирование волонтёра')

@admin.route('/avolunteers/<int:id>/delete', methods=['POST'])
@login_required
@admin_required
def volunteers_delete(id):
    volunteer = Volunteer.query.get_or_404(id)
    name = volunteer.full_name
    db.session.delete(volunteer)
    db.session.commit()

    flash(f'Волонтёр "{name}" удалён', 'success')
    return redirect(url_for('admin.volunteers_list'))

@admin.route('/volunteers/clear-cache', methods=['POST'])
@login_required
@admin_required
def volunteers_clear_cache():
    try:
        cache.delete('all_volunteers')
        flash('Кэш волонтёров очищен', 'success')
    except Exception as e:
        flash(f'Ошибка при очистке кэша: {str(e)}', 'danger')
    return redirect(url_for('admin.volunteers_list'))


# Административные роуты для итогового теста (Задание 5)
@admin.route('/admin/task5')
@login_required
@admin_required
def task5_results():
    """Список пользователей, которые прошли или начали тест"""
    from models import UserTestAttempt

    # Получаем все попытки с информацией о пользователях
    attempts = db.session.query(UserTestAttempt, User).join(
        User, UserTestAttempt.user_id == User.id
    ).order_by(UserTestAttempt.started_at.desc()).all()

    results = []
    for attempt, user in attempts:
        results.append({
            'attempt': attempt,
            'user': user
        })

    return render_template('admin/task5_results.html', results=results)


@admin.route('/admin/task5/<int:user_id>')
@login_required
@admin_required
def task5_user_detail(user_id):
    """Детальный просмотр результатов теста пользователя"""
    from models import UserTestAttempt, UserTestAnswer

    user = User.query.get_or_404(user_id)

    # Получаем последнюю завершенную попытку пользователя
    attempt = UserTestAttempt.query.filter_by(
        user_id=user_id,
        is_finished=True
    ).order_by(UserTestAttempt.completed_at.desc()).first()

    if not attempt:
        flash('У пользователя нет завершенных попыток теста', 'warning')
        return redirect(url_for('admin.task5_results'))

    # Получаем все ответы с вопросами
    answers = UserTestAnswer.query.filter_by(attempt_id=attempt.id).all()

    questions_data = []
    for answer in answers:
        question = answer.question
        is_correct = (answer.selected_option == question.correct_option)

        questions_data.append({
            'question': question,
            'selected_option': answer.selected_option,
            'correct_option': question.correct_option,
            'is_correct': is_correct
        })

    return render_template('admin/task5_user_detail.html',
                         user=user,
                         attempt=attempt,
                         questions_data=questions_data)
    return redirect(url_for('admin.volunteers_list'))
# ---------- Предварительный список ----------
@admin.route('/admin/shifts/<int:shift_number>/preliminary')
@login_required
@admin_required
def preliminary_shift_detail(shift_number):
    if shift_number not in range(1, 6):
        abort(404)
    return render_template('admin/preliminary_shift.html', shift_number=shift_number)

@admin.route('/api/admin/search-users')
@login_required
@admin_required
def search_users():
    """Поиск пользователей по имени/фамилии/username, только с заполненной основной анкетой."""
    q = request.args.get('q', '').strip()
    if len(q) < 2:
        return jsonify({'success': False, 'message': 'Слишком короткий запрос'}), 400

    users = User.query.filter(
        db.or_(
            User.first_name.ilike(f'%{q}%'),
            User.last_name.ilike(f'%{q}%'),
            User.username.ilike(f'%{q}%')
        ),
        User.anketa_completed == True,   # <-- только с заполненной анкетой
        User.is_deleted == False,
        User.is_banned == False
    ).limit(20).all()

    results = [{
        'id': u.id,
        'full_name': f"{u.last_name} {u.first_name}",
        'username': u.username,
        'uid': u.uid,
        'role': u.role,
        'city': u.city or '—'
    } for u in users]

    return jsonify({'success': True, 'users': results})
@admin.route('/api/admin/preliminary-shifts/<int:shift_number>/participants')
@login_required
@admin_required
def api_preliminary_participants(shift_number):
    """Список участников предварительного списка смены (с ID анкеты)"""
    try:
        participants = PreliminaryShiftParticipant.query.filter_by(shift_number=shift_number).all()
        result = []
        for p in participants:
            user = p.user
            if user:
                # Получаем ID последней основной анкеты (если есть)
                anketa = AnketaResponse.query.filter_by(user_id=user.id)\
                    .order_by(AnketaResponse.submitted_at.desc()).first()
                anketa_id = anketa.id if anketa else None

                result.append({
                    'id': user.id,
                    'full_name': f"{user.last_name} {user.first_name}",
                    'username': user.username,
                    'added_at': p.added_at.isoformat(),
                    'added_by': p.adder.username if p.adder else None,
                    'anketa_id': anketa_id,
                    'role': user.role  # ← добавить
                })
        return jsonify({'success': True, 'participants': result})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@admin.route('/api/admin/preliminary-shifts/<int:shift_number>/add-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management
@rate_limit(limit=10, window=60)
def api_preliminary_add_user(shift_number):
    """Добавить пользователя в предварительный список смены"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'Не указан пользователь'}), 400

        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': 'Пользователь не найден'}), 404

        # Проверка на дублирование в предварительном списке этой смены
        existing = PreliminaryShiftParticipant.query.filter_by(
            user_id=user_id, shift_number=shift_number
        ).first()
        if existing:
            return jsonify({'success': False, 'message': 'Пользователь уже в предварительном списке этой смены'}), 400

        # Проверка, не добавлен ли уже в основной список (предупреждаем, но не запрещаем)
        main_existing = ShiftParticipant.query.filter_by(user_id=user_id, shift_number=shift_number).first()
        if main_existing:
            # Можно просто сообщить, но всё равно добавить в предварительный
            pass

        participant = PreliminaryShiftParticipant(
            user_id=user_id,
            shift_number=shift_number,
            added_by=current_user.id
        )
        db.session.add(participant)
        db.session.commit()

        log_user_action(current_user, "ADD_PRELIMINARY_SHIFT",
                        f"Пользователь {user.username} добавлен в предварительный список смены {shift_number}")

        return jsonify({'success': True, 'message': 'Пользователь добавлен в предварительный список'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error adding user to preliminary shift: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


@admin.route('/api/admin/preliminary-shifts/<int:shift_number>/remove-user', methods=['POST'])
@login_required
@admin_required
@protect_user_management
@rate_limit(limit=10, window=60)
def api_preliminary_remove_user(shift_number):
    """Удалить пользователя из предварительного списка смены"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'Не указан пользователь'}), 400

        participant = PreliminaryShiftParticipant.query.filter_by(
            user_id=user_id, shift_number=shift_number
        ).first()
        if not participant:
            return jsonify({'success': False, 'message': 'Пользователь не найден в предварительном списке'}), 404

        db.session.delete(participant)
        db.session.commit()

        log_user_action(current_user, "REMOVE_PRELIMINARY_SHIFT",
                        f"Пользователь {user_id} удалён из предварительного списка смены {shift_number}")

        return jsonify({'success': True, 'message': 'Пользователь удалён из предварительного списка'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500


@admin.route('/api/admin/preliminary-shifts/<int:shift_number>/move-to-main', methods=['POST'])
@login_required
@admin_required
@protect_user_management
@rate_limit(limit=10, window=60)
def api_preliminary_move_to_main(shift_number):
    """Перенести пользователя из предварительного в основной список смены"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'Не указан пользователь'}), 400

        prelim = PreliminaryShiftParticipant.query.filter_by(
            user_id=user_id, shift_number=shift_number
        ).first()
        if not prelim:
            return jsonify({'success': False, 'message': 'Пользователь не найден в предварительном списке'}), 404

        # Проверяем, нет ли уже в основном списке
        main_existing = ShiftParticipant.query.filter_by(
            user_id=user_id, shift_number=shift_number
        ).first()
        if main_existing:
            db.session.delete(prelim)
            db.session.commit()
            return jsonify({'success': True, 'message': 'Пользователь уже в основном списке. Удалён из предварительного.'})

        # Создаём запись в основном списке
        main_participant = ShiftParticipant(
            user_id=user_id,
            shift_number=shift_number,
            added_by=current_user.id
        )
        db.session.add(main_participant)
        db.session.delete(prelim)
        db.session.commit()

        user = User.query.get(user_id)
        log_user_action(current_user, "MOVE_TO_MAIN_SHIFT",
                        f"Пользователь {user.username} перенесён из предварительного в основной список смены {shift_number}")

        return jsonify({'success': True, 'message': 'Пользователь перенесён в основной список'})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error moving user to main shift: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# ------- Вспомогательные функции для фильтрации анкет -------
def parse_anketa_json(response_data):
    """Безопасное извлечение JSON из анкеты."""
    if not response_data:
        return {}
    try:
        return json.loads(response_data)
    except (json.JSONDecodeError, TypeError):
        return {}

def calculate_age_from_birth(birth_date_str):
    """Вычисление возраста по строке даты (DD.MM.YYYY)."""
    if not birth_date_str:
        return None
    try:
        birth_date = datetime.strptime(birth_date_str, '%d.%m.%Y')
        today = datetime.utcnow()
        age = today.year - birth_date.year - (
            (today.month, today.day) < (birth_date.month, birth_date.day)
        )
        return age
    except (ValueError, AttributeError):
        return None

@admin.route('/api/admin/users/filter')
@login_required
@admin_required
def filter_users():
    try:
        page = request.args.get('page', 1, type=int)
        per_page_param = request.args.get('per_page', '50')
        if per_page_param == 'all':
            per_page = 10000  # лимит для безопасности
            paginate = False
        else:
            per_page = int(per_page_param)
            per_page = min(per_page, 1000)
            paginate = True

        search = request.args.get('search', '').strip()
        role = request.args.get('role', '').strip()
        is_banned = request.args.get('is_banned')
        is_deleted = request.args.get('is_deleted')
        city = request.args.get('city', '').strip()
        min_age = request.args.get('min_age', type=int)
        max_age = request.args.get('max_age', type=int)
        anketa_completed = request.args.get('anketa_completed')
        second_anketa_completed = request.args.get('second_anketa_completed')
        third_anketa_completed = request.args.get('third_anketa_completed')
        fourth_anketa_completed = request.args.get('fourth_anketa_completed')
        test_completed = request.args.get('test_completed')
        has_admin_rating = request.args.get('has_admin_rating')

        query = User.query.filter(User.is_deleted == False)  # базово не показываем удалённых? Но можно показать, если фильтр явно задан
        if is_deleted == 'true':
            query = User.query.filter(User.is_deleted == True)
        elif is_deleted == 'false':
            query = User.query.filter(User.is_deleted == False)
        else:
            query = User.query.filter(User.is_deleted == False)  # по умолчанию не показываем удалённых

        if search:
            query = query.filter(
                db.or_(
                    User.first_name.ilike(f'%{search}%'),
                    User.last_name.ilike(f'%{search}%'),
                    User.username.ilike(f'%{search}%'),
                    User.uid.ilike(f'%{search}%'),
                    User.email.ilike(f'%{search}%')
                )
            )
        if role:
            query = query.filter(User.role == role)
        if is_banned is not None:
            query = query.filter(User.is_banned == (is_banned.lower() == 'true'))
        if city:
            query = query.filter(User.city.ilike(f'%{city}%'))

        # Фильтры по возрасту требуют получения данных из анкеты (подзапрос)
        # Для простоты сначала загрузим всех пользователей, а затем отфильтруем в Python
        # (при большом количестве записей лучше денормализовать возраст в таблицу User)
        users_all = query.all()
        filtered_users = []
        for user in users_all:
            # Получаем возраст из основной анкеты
            anketa = AnketaResponse.query.filter_by(user_id=user.id).order_by(AnketaResponse.submitted_at.desc()).first()
            age = None
            if anketa:
                data = parse_anketa_json(anketa.response_data)
                birth = data.get('birth_date', '')
                age = calculate_age_from_birth(birth)
            # Применяем фильтры возраста
            if min_age is not None and (age is None or age < min_age):
                continue
            if max_age is not None and (age is None or age > max_age):
                continue
            # Фильтры по выполнению заданий
            if anketa_completed is not None and user.anketa_completed != (anketa_completed.lower() == 'true'):
                continue
            if second_anketa_completed is not None and user.second_anketa_completed != (second_anketa_completed.lower() == 'true'):
                continue
            if third_anketa_completed is not None and user.third_anketa_completed != (third_anketa_completed.lower() == 'true'):
                continue
            if fourth_anketa_completed is not None and user.fourth_anketa_completed != (fourth_anketa_completed.lower() == 'true'):
                continue
            if test_completed is not None and user.test_completed != (test_completed.lower() == 'true'):
                continue
            if has_admin_rating == 'yes' and user.admin_rating is None:
                continue
            if has_admin_rating == 'no' and user.admin_rating is not None:
                continue
            filtered_users.append(user)

        total = len(filtered_users)
        # Пагинация
        if paginate:
            start = (page - 1) * per_page
            end = start + per_page
            page_users = filtered_users[start:end]
        else:
            page_users = filtered_users
            page = 1
            per_page = total
            total_pages = 1

        total_pages = (total + per_page - 1) // per_page if per_page > 0 else 1

        users_data = []
        for user in page_users:
            users_data.append({
                'id': user.id,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'city': user.city,
                'uid': user.uid,
                'email': user.email,
                'email_verified': user.email_verified,
                'telegram_linked': user.telegram_linked,
                'telegram_username': user.telegram_username,
                'role': user.role,
                'is_banned': user.is_banned,
                'is_deleted': user.is_deleted,
                'created_at': user.created_at.isoformat() if user.created_at else None,
                'anketa_completed': user.anketa_completed,
                'second_anketa_completed': user.second_anketa_completed,
                'third_anketa_completed': user.third_anketa_completed,
                'fourth_anketa_completed': user.fourth_anketa_completed,
                'test_completed': user.test_completed,
                'admin_rating': user.admin_rating,
                'admin_comment': user.admin_comment,
                'profile_completed': user.profile_completed
            })

        return jsonify({
            'success': True,
            'users': users_data,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': total_pages
        })
    except Exception as e:
        current_app.logger.error(f"Error in filter_users: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500

# ---------- API: фильтр анкет (AJAX) ----------
@admin.route('/api/admin/anketas/filter')
@login_required
@admin_required
def filter_anketas():
    try:
        page = request.args.get('page', 1, type=int)
        per_page_param = request.args.get('per_page', '20')
        if per_page_param == 'all':
            per_page = 10000
            paginate = False
        else:
            per_page = int(per_page_param)
            per_page = min(per_page, 1000)
            paginate = True

        search = request.args.get('search', '').strip()
        shift = request.args.get('shift', '').strip()
        status = request.args.get('status', '').strip()
        min_balls = request.args.get('min_balls', type=int)
        sort_balls = request.args.get('sort_balls', '')
        admin_rating = request.args.get('admin_rating', type=int)
        anketa_type = request.args.get('anketa_type', type=int)
        sort_age = request.args.get('sort_age', '')
        telegram = request.args.get('telegram', '').strip()

        query = db.session.query(AnketaResponse, User).join(User, AnketaResponse.user_id == User.id).filter(User.is_deleted == False)
        if search:
            query = query.filter(db.or_(User.first_name.ilike(f'%{search}%'), User.last_name.ilike(f'%{search}%'), User.uid.ilike(f'%{search}%')))
        if status:
            query = query.filter(AnketaResponse.status == status)
        if admin_rating:
            query = query.filter(User.admin_rating == admin_rating)
        if anketa_type:
            if anketa_type == 1:
                query = query.filter(User.anketa_completed == True)
            elif anketa_type == 2:
                query = query.filter(User.second_anketa_completed == True)
            elif anketa_type == 3:
                query = query.filter(User.third_anketa_completed == True)
            elif anketa_type == 4:
                query = query.filter(User.fourth_anketa_completed == True)

        all_items = query.order_by(AnketaResponse.submitted_at.desc()).all()
        result = []
        for resp, user in all_items:
            data = parse_anketa_json(resp.response_data)
            def get_shift_list(raw):
                if isinstance(raw, (list, tuple)):
                    return [str(s) for s in raw]
                if isinstance(raw, str):
                    return [s.strip() for s in raw.split(',') if s.strip()]
                return []
            desired = get_shift_list(data.get('desired_shifts'))
            second = get_shift_list(data.get('second_time_shifts'))
            all_shifts = list(set(desired + second))
            if shift and shift.isdigit() and shift not in all_shifts:
                continue
            # Баллы
            main_ball = resp.ball or 0
            second_resp = SecondAnketaResponse.query.filter_by(user_id=user.id).order_by(SecondAnketaResponse.submitted_at.desc()).first()
            third_resp = ThirdAnketaResponse.query.filter_by(user_id=user.id).order_by(ThirdAnketaResponse.submitted_at.desc()).first()
            fourth_resp = FourthAnketaResponse.query.filter_by(user_id=user.id).order_by(FourthAnketaResponse.submitted_at.desc()).first()
            test_att = UserTestAttempt.query.filter_by(user_id=user.id, is_finished=True).order_by(UserTestAttempt.completed_at.desc()).first()
            second_ball = second_resp.ball if second_resp else 0
            third_ball = third_resp.ball if third_resp else 0
            fourth_ball = fourth_resp.ball if fourth_resp else 0
            test_ball = test_att.score if test_att else 0
            total_balls = main_ball + second_ball + third_ball + fourth_ball + test_ball
            if min_balls and total_balls < min_balls:
                continue
            age = calculate_age_from_birth(data.get('birth_date', ''))
            telegram_nick = data.get('telegram_nick', '')
            if telegram and telegram.lower() not in (telegram_nick or '').lower():
                continue
            result.append({
                'anketa_id': resp.id,
                'user_id': user.id,
                'full_name': f"{user.first_name} {user.last_name}",
                'username': user.username,
                'shifts': all_shifts,
                'desired_shifts': desired,
                'second_time_shifts': second,
                'total_balls': total_balls,
                'main_ball': main_ball,
                'second_ball': second_ball,
                'third_ball': third_ball,
                'fourth_ball': fourth_ball,
                'test_ball': test_ball,
                'admin_rating': user.admin_rating,
                'admin_comment': user.admin_comment or '',
                'status': resp.status,
                'anketa_completed': user.anketa_completed,
                'second_completed': user.second_anketa_completed,
                'third_completed': user.third_anketa_completed,
                'fourth_completed': user.fourth_anketa_completed,
                'age': age,
                'telegram_nick': telegram_nick,
                'submitted_at': resp.submitted_at.isoformat()
            })
        # Сортировка по возрасту и баллам
        if sort_age == 'asc':
            result.sort(key=lambda x: (x['age'] is None, x['age'] or 0))
        elif sort_age == 'desc':
            result.sort(key=lambda x: (x['age'] is None, -(x['age'] or 0)))
        if sort_balls == 'asc':
            result.sort(key=lambda x: x['total_balls'])
        elif sort_balls == 'desc':
            result.sort(key=lambda x: -x['total_balls'])
        total = len(result)
        if paginate:
            start = (page-1)*per_page
            end = start+per_page
            page_data = result[start:end]
        else:
            page_data = result
            page = 1
            per_page = total
            total_pages = 1
        total_pages = (total + per_page - 1)//per_page if per_page>0 else 1
        return jsonify({
            'success': True,
            'anketas': page_data,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': total_pages
        })
    except Exception as e:
        current_app.logger.error(f"Error in filter_anketas: {str(e)}")
        return jsonify({'success': False, 'message': 'Ошибка сервера'}), 500



@admin.route('/admin/task5/statistics')
@login_required
@admin_required
def task5_statistics():
    """Страница статистики итогового теста (Задание 5)"""
    from sqlalchemy import func
    from collections import Counter
    import math

    # --- 1. Завершённые попытки ---
    attempts = UserTestAttempt.query.filter_by(is_finished=True).all()
    total_attempts = len(attempts)
    unique_users = len(set(a.user_id for a in attempts))

    # --- 2. Распределение баллов ---
    score_counts = Counter(a.score for a in attempts)
    score_distribution = {score: score_counts.get(score, 0) for score in range(11)}
    # Для графика нужен список по порядку баллов 0..10
    score_data = [score_distribution[i] for i in range(11)]

    # --- 3. Время выполнения ---
    durations_seconds = []
    for a in attempts:
        if a.completed_at and a.started_at:
            delta = a.completed_at - a.started_at
            durations_seconds.append(delta.total_seconds())

    # Ручной расчёт среднего и медианы, чтобы не импортировать statistics
    def mean(lst):
        return sum(lst) / len(lst) if lst else 0

    def median(lst):
        if not lst:
            return 0
        s = sorted(lst)
        n = len(s)
        if n % 2 == 1:
            return s[n // 2]
        else:
            return (s[n // 2 - 1] + s[n // 2]) / 2

    avg_duration_sec = mean(durations_seconds)
    median_duration_sec = median(durations_seconds)
    min_duration_sec = min(durations_seconds) if durations_seconds else 0
    max_duration_sec = max(durations_seconds) if durations_seconds else 0

    # --- 4. Ошибки по вопросам ---
    attempt_ids = [a.id for a in attempts]
    answers = UserTestAnswer.query.filter(
        UserTestAnswer.attempt_id.in_(attempt_ids),
        UserTestAnswer.selected_option.isnot(None)
    ).all()

    question_errors = {}
    for ans in answers:
        q = ans.question
        if ans.selected_option != q.correct_option:
            question_errors[q.id] = question_errors.get(q.id, 0) + 1

    # Сортируем по убыванию
    sorted_errors = sorted(question_errors.items(), key=lambda x: x[1], reverse=True)
    top_errors = []
    for qid, err_count in sorted_errors[:5]:
        question = QuestionBank.query.get(qid)
        if question:
            total_ans = sum(1 for a in answers if a.question_id == qid)
            top_errors.append({
                'text': question.text,
                'errors': err_count,
                'total_answers': total_ans,
                'percentage': round(err_count / total_ans * 100, 1) if total_ans else 0
            })

    # --- 5. Общая статистика по баллам ---
    scores = [a.score for a in attempts]
    avg_score = mean(scores)
    median_score = median(scores)
    passed_5_or_more = sum(1 for s in scores if s >= 5)
    pass_rate = (passed_5_or_more / total_attempts * 100) if total_attempts else 0

    # --- 6. Гистограмма времени (интервалы по минутам) ---
    duration_hist = {}
    for sec in durations_seconds:
        minutes = int(sec // 60)
        if minutes > 15:
            minutes = 15
        duration_hist[minutes] = duration_hist.get(minutes, 0) + 1

    histogram_labels = [f"{m} мин" if m < 15 else ">15 мин" for m in range(16)]
    histogram_data = [duration_hist.get(m, 0) for m in range(16)]

    stats = {
        'total_attempts': total_attempts,
        'unique_users': unique_users,
        'score_distribution': score_distribution,
        'score_data': score_data,  # для графика
        'avg_score': round(avg_score, 2),
        'median_score': median_score,
        'pass_rate': round(pass_rate, 1),
        'avg_duration_min': round(avg_duration_sec / 60, 1),
        'median_duration_min': round(median_duration_sec / 60, 1),
        'min_duration_sec': round(min_duration_sec, 1),
        'max_duration_sec': round(max_duration_sec, 1),
        'top_errors': top_errors,
        'histogram_labels': histogram_labels,
        'histogram_data': histogram_data,
    }

    return render_template('admin/task5_statistics.html', stats=stats)