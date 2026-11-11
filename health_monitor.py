import time
import logging
import psutil
from flask import jsonify, current_app
from models import db, User
from email_sender import mail
import requests
from sqlalchemy import text  

class HealthMonitor:
    """Мониторинг здоровья системы"""

    @staticmethod
    def check_database():
        """Проверка соединения с БД"""
        try:
            start_time = time.time()
            db.session.execute(text('SELECT 1'))
            response_time = time.time() - start_time

            return {
                'status': 'healthy',
                'response_time': round(response_time, 3),
                'database_size': HealthMonitor._get_database_size()
            }
        except Exception as e:
            logging.error(f"Database health check failed: {str(e)}")
            return {
                'status': 'unhealthy',
                'error': str(e)
            }

    @staticmethod
    def check_email():
        """Проверка почтового сервиса"""
        try:
            with mail.connect() as conn:
                return {
                    'status': 'healthy',
                    'server': current_app.config.get('MAIL_SERVER')
                }
        except Exception as e:
            logging.error(f"Email health check failed: {str(e)}")
            return {
                'status': 'unhealthy',
                'error': str(e)
            }

    @staticmethod
    def check_telegram():
        """Проверка Telegram бота"""
        try:
            bot_token = current_app.config.get('TELEGRAM_BOT_TOKEN')
            if not bot_token:
                return {'status': 'disabled'}

            url = f"https://api.telegram.org/bot{bot_token}/getMe"
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                data = response.json()
                return {
                    'status': 'healthy' if data.get('ok') else 'unhealthy',
                    'bot_username': data.get('result', {}).get('username') if data.get('ok') else None
                }
            else:
                return {
                    'status': 'unhealthy',
                    'error': f"HTTP {response.status_code}"
                }

        except Exception as e:
            logging.error(f"Telegram health check failed: {str(e)}")
            return {
                'status': 'unhealthy',
                'error': str(e)
            }

    @staticmethod
    def check_system():
        """Проверка системных ресурсов - ВОЗВРАЩАЕТ СТАТУС"""
        try:
            system_info = {
                'cpu_percent': psutil.cpu_percent(interval=1),
                'memory_percent': psutil.virtual_memory().percent,
                'disk_usage': psutil.disk_usage('/').percent,
                'active_connections': HealthMonitor._get_db_connections_count()
            }

            # Определяем статус системы на основе метрик
            status = 'healthy'
            if (system_info['cpu_percent'] > 90 or
                    system_info['memory_percent'] > 90 or
                    system_info['disk_usage'] > 90):
                status = 'warning'

            return {
                'status': status,
                'metrics': system_info
            }
        except Exception as e:
            logging.error(f"System health check failed: {str(e)}")
            return {
                'status': 'unhealthy',
                'error': str(e)
            }

    @staticmethod
    def _get_database_size():
        """Получает размер базы данных"""
        try:
            if db.engine.url.drivername == 'mysql':
                result = db.session.execute(
                    text("SELECT ROUND(SUM(data_length + index_length) / 1024 / 1024, 2) "
                         "FROM information_schema.tables "
                         "WHERE table_schema = DATABASE()")
                ).scalar()
                return f"{result} MB" if result else "Unknown"
            return "Not supported for this database"
        except Exception as e:
            logging.error(f"Failed to get database size: {str(e)}")
            return "Error"

    @staticmethod
    def _get_db_connections_count():
        """Получает количество активных соединений с БД"""
        try:
            result = db.session.execute(text("SHOW STATUS LIKE 'Threads_connected'")).fetchone()
            return result[1] if result else "Unknown"
        except Exception as e:
            logging.error(f"Failed to get DB connections: {str(e)}")
            return "Error"


health_monitor = HealthMonitor()