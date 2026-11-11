"""
Роуты для работы с итоговым тестом (Задание 5)
"""
import random
from datetime import datetime, timedelta
from flask import jsonify, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from models import db, QuestionBank, UserTestAttempt, UserTestAnswer
from decorators import check_account_active
from logger import log_user_action


def can_access_test(user):
    """Проверяет, может ли пользователь получить доступ к тесту"""
    from app import is_anketa_available

    # Проверяем дату открытия ПЕРВЫМ делом
    if not is_anketa_available(5):
        return False, "Тест еще не открыт или уже закрыт"

    # Проверяем выполнение всех предыдущих заданий
    if not (user.anketa_completed and
            user.second_anketa_completed and
            user.third_anketa_completed and
            user.fourth_anketa_completed):
        return False, "Необходимо выполнить все задания 1-4"

    # Проверяем, не пройден ли уже тест
    if user.test_completed:
        return False, "Тест уже пройден"

    return True, None


def register_test_routes(app):
    """Регистрирует роуты для работы с тестом"""

    @app.route('/task5')
    @login_required
    @check_account_active
    def task5():
        """Страница прохождения теста"""
        from app import is_anketa_available

        # СТРОГАЯ проверка доступа к тесту по датам
        if not is_anketa_available(5):
            flash('Срок выполнения теста истек', 'danger')
            return redirect(url_for('profile'))

        # Проверяем доступ
        can_access, error_message = can_access_test(current_user)
        if not can_access:
            flash(error_message, 'warning')
            return redirect(url_for('profile'))

        # Проверяем наличие незавершенной попытки
        attempt = UserTestAttempt.query.filter_by(
            user_id=current_user.id,
            is_finished=False
        ).first()

        if not attempt:
            flash('Сначала необходимо начать тест', 'warning')
            return redirect(url_for('profile'))

        # Проверяем, не истекло ли время (15 минут на тест)
        time_limit = timedelta(minutes=15)
        elapsed_time = datetime.utcnow() - attempt.started_at

        if elapsed_time > time_limit:
            # Время истекло, завершаем попытку автоматически
            attempt.is_finished = True
            attempt.completed_at = datetime.utcnow()
            attempt.score = 0
            current_user.test_completed = True
            db.session.commit()

            log_user_action(current_user, 'TEST_EXPIRED', 'Время на прохождение теста истекло (15 минут)')

            flash('Время на прохождение теста истекло', 'danger')
            return redirect(url_for('profile'))

        # Получаем вопросы для этой попытки
        answers = UserTestAnswer.query.filter_by(attempt_id=attempt.id).all()
        questions_data = []

        for answer in answers:
            question = answer.question
            questions_data.append({
                'id': question.id,
                'text': question.text,
                'option_a': question.option_a,
                'option_b': question.option_b,
                'option_c': question.option_c,
                'option_d': question.option_d,
                'option_e': question.option_e,
                'option_f': question.option_f,
                'option_g': question.option_g,
                'answer_id': answer.id
            })

        # Вычисляем оставшееся время в секундах
        remaining_seconds = int((time_limit - elapsed_time).total_seconds())

        return render_template('task5_test.html',
                               questions=questions_data,
                               attempt_id=attempt.id,
                               remaining_seconds=remaining_seconds,
                               started_at=attempt.started_at.isoformat())

    @app.route('/api/task5/start', methods=['POST'])
    @login_required
    @check_account_active
    def start_test():
        """API для начала теста"""
        try:
            # Проверяем доступ
            can_access, error_message = can_access_test(current_user)
            if not can_access:
                app.logger.warning(f"User {current_user.id} cannot access test: {error_message}")
                return jsonify({'success': False, 'message': error_message}), 403

            # Проверяем, нет ли уже незавершенной попытки
            existing_attempt = UserTestAttempt.query.filter_by(
                user_id=current_user.id,
                is_finished=False
            ).first()

            if existing_attempt:
                # Проверяем, не истекло ли время у этой попытки
                time_limit = timedelta(minutes=15)
                elapsed_time = datetime.utcnow() - existing_attempt.started_at

                if elapsed_time > time_limit:
                    # Время истекло, завершаем попытку автоматически
                    existing_attempt.is_finished = True
                    existing_attempt.completed_at = datetime.utcnow()
                    existing_attempt.score = 0
                    current_user.test_completed = True
                    db.session.commit()

                    app.logger.info(f"User {current_user.id} attempt expired, marked as completed")
                    return jsonify({
                        'success': False,
                        'message': 'Время на прохождение теста истекло. Тест завершен автоматически.'
                    }), 403
                else:
                    # Попытка еще активна
                    app.logger.info(f"User {current_user.id} already has an active attempt")
                    return jsonify({
                        'success': True,
                        'message': 'У вас уже есть начатая попытка',
                        'redirect_url': url_for('task5')
                    })

            # Получаем все вопросы из банка (должно быть ровно 10)
            all_questions = QuestionBank.query.all()
            if len(all_questions) < 10:
                app.logger.error(f"Not enough questions in database: {len(all_questions)}")
                return jsonify({
                    'success': False,
                    'message': 'Недостаточно вопросов в базе'
                }), 500

            # Выбираем ВСЕ вопросы (10 штук) в случайном порядке
            selected_questions = random.sample(all_questions, 10)
            # Дополнительно перемешиваем для надёжности
            random.shuffle(selected_questions)

            # Создаем новую попытку
            attempt = UserTestAttempt(
                user_id=current_user.id,
                started_at=datetime.utcnow()
            )
            db.session.add(attempt)
            db.session.flush()  # Получаем ID попытки

            # Создаем записи ответов для каждого вопроса
            for question in selected_questions:
                answer = UserTestAnswer(
                    attempt_id=attempt.id,
                    question_id=question.id,
                    selected_option=None
                )
                db.session.add(answer)

            db.session.commit()

            log_user_action(current_user, 'TEST_STARTED', f'Начал прохождение итогового теста')
            app.logger.info(f"User {current_user.id} started test, attempt_id={attempt.id}")

            return jsonify({
                'success': True,
                'message': 'Тест начат',
                'redirect_url': url_for('task5')
            })

        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error starting test for user {current_user.id}: {str(e)}")
            return jsonify({
                'success': False,
                'message': 'Ошибка при начале теста'
            }), 500

    @app.route('/api/task5/submit', methods=['POST'])
    @login_required
    @check_account_active
    def submit_test():
        """API для отправки ответов теста"""
        try:
            from app import is_anketa_available

            # СТРОГАЯ проверка доступа к тесту по датам
            if not is_anketa_available(5):
                return jsonify({
                    'success': False,
                    'message': 'Срок выполнения теста истек'
                }), 403

            data = request.get_json()
            answers = data.get('answers', {})

            # Получаем незавершенную попытку пользователя
            attempt = UserTestAttempt.query.filter_by(
                user_id=current_user.id,
                is_finished=False
            ).first()

            if not attempt:
                return jsonify({
                    'success': False,
                    'message': 'Активная попытка не найдена'
                }), 404

            # Проверяем, не истекло ли время
            time_limit = timedelta(minutes=15)
            elapsed_time = datetime.utcnow() - attempt.started_at

            if elapsed_time > time_limit:
                attempt.is_finished = True
                attempt.completed_at = datetime.utcnow()
                db.session.commit()

                return jsonify({
                    'success': False,
                    'message': 'Время на прохождение теста истекло'
                }), 400

            # Проверяем, что попытка еще не завершена
            if attempt.is_finished:
                return jsonify({
                    'success': False,
                    'message': 'Тест уже завершен'
                }), 400

            # Сохраняем ответы и подсчитываем баллы
            score = 0
            user_answers = UserTestAnswer.query.filter_by(attempt_id=attempt.id).all()

            for user_answer in user_answers:
                answer_id = str(user_answer.id)
                if answer_id in answers:
                    selected_option = answers[answer_id].upper()

                    # Валидация опции (A-G)
                    if selected_option not in ['A', 'B', 'C', 'D', 'E', 'F', 'G']:
                        continue

                    user_answer.selected_option = selected_option

                    # Проверяем правильность ответа
                    if user_answer.question.correct_option == selected_option:
                        score += 1

            # Завершаем попытку
            attempt.score = score
            attempt.completed_at = datetime.utcnow()
            attempt.is_finished = True

            # Отмечаем тест как пройденный
            current_user.test_completed = True

            db.session.commit()

            log_user_action(current_user, 'TEST_COMPLETED',
                            f'Завершил итоговый тест с результатом {score}/10')

            return jsonify({
                'success': True,
                'message': 'Тест успешно завершён. Спасибо!',
                'redirect_url': url_for('profile')
            })

        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error submitting test: {str(e)}")
            return jsonify({
                'success': False,
                'message': 'Ошибка при отправке теста'
            }), 500

    @app.route('/api/task5/expire', methods=['POST'])
    @login_required
    @check_account_active
    def expire_test():
        """API для завершения теста по истечении времени"""
        try:
            from app import is_anketa_available

            # СТРОГАЯ проверка доступа к тесту по датам
            if not is_anketa_available(5):
                return jsonify({
                    'success': False,
                    'message': 'Срок выполнения теста истек'
                }), 403

            # Получаем незавершенную попытку пользователя
            attempt = UserTestAttempt.query.filter_by(
                user_id=current_user.id,
                is_finished=False
            ).first()

            if not attempt:
                return jsonify({
                    'success': False,
                    'message': 'Активная попытка не найдена'
                }), 404

            # Завершаем попытку без сохранения баллов
            attempt.is_finished = True
            attempt.completed_at = datetime.utcnow()
            attempt.score = 0

            # ВАЖНО: Отмечаем тест как пройденный, чтобы нельзя было начать заново
            current_user.test_completed = True

            db.session.commit()

            log_user_action(current_user, 'TEST_EXPIRED',
                            'Время на прохождение теста истекло')

            return jsonify({
                'success': True,
                'message': 'Время истекло'
            })

        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error expiring test: {str(e)}")
            return jsonify({
                'success': False,
                'message': 'Ошибка при завершении теста'
            }), 500