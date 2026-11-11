import time
import logging
from functools import wraps
from flask import request, render_template, jsonify, g
from sqlalchemy.exc import SQLAlchemyError, OperationalError
from models import db
# from app import cache
from models import User


class SessionManager:
    """Управление сессиями БД с автоматическим retry"""

    MAX_RETRIES = 3
    RETRY_DELAY = 1  # секунды

    @classmethod
    def handle_db_operation(cls, func, *args, **kwargs):
        """Выполняет операцию с БД с автоматическими повторами"""
        for attempt in range(cls.MAX_RETRIES):
            try:
                result = func(*args, **kwargs)
                db.session.commit()
                return result

            except OperationalError as e:
                db.session.rollback()

                if attempt == cls.MAX_RETRIES - 1:
                    logging.error(f"Database operational error after {cls.MAX_RETRIES} attempts: {str(e)}")
                    raise

                logging.warning(f"Database operational error (attempt {attempt + 1}): {str(e)}")
                time.sleep(cls.RETRY_DELAY * (attempt + 1))

            except SQLAlchemyError as e:
                db.session.rollback()
                logging.error(f"Database error: {str(e)}")
                raise

            except Exception as e:
                db.session.rollback()
                logging.error(f"Unexpected error in DB operation: {str(e)}")
                raise

    @classmethod
    def retry_on_error(cls, template_name=None, is_api=False):
        """Декоратор для автоматического retry при ошибках БД"""

        def decorator(f):
            @wraps(f)
            def decorated_function(*args, **kwargs):
                for attempt in range(cls.MAX_RETRIES):
                    try:
                        return f(*args, **kwargs)

                    except (OperationalError, SQLAlchemyError) as e:
                        db.session.rollback()

                        if attempt == cls.MAX_RETRIES - 1:
                            logging.error(f"Final attempt failed for {f.__name__}: {str(e)}")

                            # Показываем страницу повтора для пользователя
                            if is_api:
                                return jsonify({
                                    'success': False,
                                    'message': 'Временная ошибка сервера. Попробуйте позже.',
                                    'retry_available': True,
                                    'retry_after': 3
                                }), 503
                            else:
                                remaining_time = 3
                                return render_template('errors/retry_page.html',
                                                       remaining_time=remaining_time,
                                                       function_name=f.__name__,
                                                       max_retries=cls.MAX_RETRIES,
                                                       current_attempt=attempt + 1), 503

                        # Ждем перед повторной попыткой
                        wait_time = cls.RETRY_DELAY * (attempt + 1)
                        logging.warning(f"Retry {attempt + 1} for {f.__name__} after {wait_time}s: {str(e)}")
                        time.sleep(wait_time)

                    except Exception as e:
                        db.session.rollback()
                        logging.error(f"Non-database error in {f.__name__}: {str(e)}")
                        raise

                # Если все попытки исчерпаны
                raise Exception(f"All {cls.MAX_RETRIES} retry attempts failed for {f.__name__}")

            return decorated_function

        return decorator

    # @cache.memoize(timeout=60)
    # def get_user_cached(user_id):
    #     return User.query.get(user_id)

# Глобальный менеджер сессий
session_manager = SessionManager()