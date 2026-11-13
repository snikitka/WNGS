# -*- coding: utf-8 -*-
"""Сервис анкет и заданий: страницы анкет, отправка ответов, токены, оценка

Роуты выделены из app.py (модульный монолит → последующее выделение в
отдельный процесс). Endpoint-имена сохранены: register(app) регистрирует те же
@app.route, что и раньше, поэтому url_for('...') в шаблонах работают как прежде.
"""
import json
import os
import uuid
from datetime import datetime, timedelta

from werkzeug.utils import secure_filename

from flask import render_template, request, jsonify, redirect, url_for, flash, \
    current_app, make_response, abort, session, g
from flask_login import login_required, current_user

from models import db, User, AnketaResponse, SecondAnketaResponse, \
    ThirdAnketaResponse, FourthAnketaResponse, OneTimeToken, Notification, \
    ShiftParticipant, UserTestAttempt
from forms import CustomAnketaForm, SecondAnketaForm, ThirdAnketaForm, FourthAnketaForm
from decorators import check_account_active, rate_limit
from admin import admin_required
from logger import log_user_action
from file_validator import validate_file_upload, sanitize_filename
from services.common import is_anketa_available, get_minsk_time, save_to_storage, \
    cache_page, contains_unsupported_chars


def register_anketa_routes(app):
    """Регистрирует роуты сервиса на приложении."""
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
