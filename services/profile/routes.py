# -*- coding: utf-8 -*-
"""Сервис профиля: страницы профиля, API пользователя, документы и уведомления

Роуты выделены из app.py (модульный монолит → последующее выделение в
отдельный процесс). Endpoint-имена сохранены: register(app) регистрирует те же
@app.route, что и раньше, поэтому url_for('...') в шаблонах работают как прежде.
"""
import json
import os

from flask import render_template, request, jsonify, redirect, url_for, flash, \
    current_app, make_response, abort, session, g, send_file
from flask_login import login_required, current_user
from itsdangerous import URLSafeSerializer, BadSignature
from werkzeug.utils import safe_join

from models import db, User, AnketaResponse, SecondAnketaResponse, \
    ThirdAnketaResponse, FourthAnketaResponse, OneTimeToken, Notification, \
    ShiftParticipant, UserTestAttempt
from forms import CustomAnketaForm, SecondAnketaForm, ThirdAnketaForm, FourthAnketaForm
from decorators import check_account_active, rate_limit
from admin import admin_required
from logger import log_user_action
from log_client import get_user_login_history
from services.common import is_anketa_available


def register_profile_routes(app):
    """Регистрирует роуты сервиса на приложении."""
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

    def _doc_signer():
        """Подписчик URL файлов документов (salt — отдельный от сессий).

        Прямые ссылки на /static/... в интерфейс не отдаём: клиент получает
        подписанный токен, который нельзя подделать и который действует только
        в сочетании с авторизацией (роут с @login_required).
        """
        return URLSafeSerializer(current_app.secret_key, salt='user-doc-file')

    @app.route('/api/user/documents/file')
    @login_required
    @check_account_active
    def user_document_file():
        """Прокси-выдача файлов документов раздела «Мои документы».

        Вместо прямых ссылок на статику клиент получает подписанный URL:
        путь к файлу нельзя подделать, доступ требует авторизации, а сами
        файлы не светятся в HTML/JS.

        * локальные файлы (/static/...) отдаются через send_file с защитой
          от path traversal (safe_join);
        * внешние http(s)-ссылки — редирект (сервер сам не ходит по ним,
          чтобы не создавать SSRF-вектор).
        """
        token = request.args.get('t', '')
        try:
            src = _doc_signer().loads(token)
        except BadSignature:
            abort(404)
        if not isinstance(src, str) or not src:
            abort(404)

        if src.startswith('/static/'):
            rel = src[len('/static/'):]
            path = safe_join(current_app.static_folder, rel)
            if not path or not os.path.isfile(path):
                abort(404)
            as_attachment = request.args.get('dl') == '1'
            return send_file(
                path,
                as_attachment=as_attachment,
                download_name=os.path.basename(path),
                conditional=True,
            )

        if src.startswith(('http://', 'https://')):
            return redirect(src)

        abort(404)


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
                        # Прокси-URL вместо прямой ссылки: путь к файлу подписан,
                        # в интерфейсе не светится реальное хранилище.
                        'url': url_for('user_document_file',
                                       t=_doc_signer().dumps(url)),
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
