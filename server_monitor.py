import time
import json
from flask import request, current_app
from models import db, ServerLog
from datetime import datetime
import re


class ServerMonitor:
    """Монитор сервера для логирования запросов и управления статусами"""

    @staticmethod
    def should_log_request():
        """Определяем, нужно ли логировать этот запрос"""
        try:
            if not request:
                return False

            excluded_paths = [
                '/static/', '/health', '/metrics',
                '/favicon.ico', '/server-status', '/health-detailed'
            ]

            path = request.path
            return not any(excluded in path for excluded in excluded_paths)
        except:
            return False

    @staticmethod
    def get_user_info():
        """Безопасное получение информации о пользователе"""
        try:
            from flask import g
            user_id = getattr(g, 'user_id', None)
            user_role = getattr(g, 'user_role', None)
            return user_id, user_role
        except:
            return None, None

    @staticmethod
    def get_request_start_time():
        """Безопасное получение времени начала запроса"""
        try:
            from flask import g
            return getattr(g, 'request_start_time', None)
        except:
            return None

    @staticmethod
    def log_request(response=None, error=None):
        """Логируем HTTP запрос"""
        if not ServerMonitor.should_log_request():
            return

        try:
            # Безопасное получение времени обработки
            start_time = ServerMonitor.get_request_start_time()
            response_time = 0.0

            if start_time:
                # ИСПРАВЛЕНО: правильный расчет времени выполнения
                response_time = time.time() - start_time

            # Безопасное получение информации о пользователе
            user_id, user_role = ServerMonitor.get_user_info()

            # Получаем тело запроса (только для некритичных endpoints)
            request_body = None
            if request.method in ['POST', 'PUT', 'PATCH'] and request.get_data():
                content_type = request.content_type or ''
                if 'application/json' in content_type:
                    try:
                        request_body = ServerMonitor.sanitize_data(request.get_json(silent=True))
                    except:
                        request_body = "Unable to parse JSON"
                elif 'form-data' in content_type or 'x-www-form-urlencoded' in content_type:
                    request_body = "Form data"

            # Преобразуем заголовки в словарь
            request_headers = dict(request.headers) if request.headers else {}

            # Очищаем чувствительные заголовки
            sensitive_headers = ['authorization', 'cookie', 'x-csrf-token']
            for header in sensitive_headers:
                if header in request_headers:
                    request_headers[header] = '***MASKED***'

            # Превью тела ответа
            response_body_preview = None
            if response and hasattr(response, 'get_data'):
                try:
                    data = response.get_data(as_text=True)
                    if data and len(data) > 500:
                        response_body_preview = data[:500] + '...'
                    else:
                        response_body_preview = data
                except:
                    pass

            # Статус ответа
            response_status = response.status_code if response else 500

            # Создаем запись лога
            log_entry = ServerLog(
                method=request.method,
                endpoint=request.path,
                ip_address=request.remote_addr or 'unknown',
                user_agent=request.user_agent.string if request.user_agent else None,
                user_id=user_id,
                user_role=user_role,
                response_status=response_status,
                response_time=response_time,
                request_headers=json.dumps(request_headers) if request_headers else None,
                request_body=json.dumps(request_body) if request_body else None,
                request_params=json.dumps(dict(request.args)) if request.args else None,
                response_headers=json.dumps(dict(response.headers)) if response and hasattr(response,
                                                                                            'headers') else None,
                response_body_preview=response_body_preview,
                error_message=str(error) if error else None,
                content_type=request.content_type,
                content_length=request.content_length
            )

            db.session.add(log_entry)
            db.session.commit()

            current_app.logger.debug(
                f"Logged request: {request.method} {request.path} - {response_status} - {response_time:.3f}s")

        except Exception as e:
            current_app.logger.error(f"Error logging request: {str(e)}")
            db.session.rollback()

    @staticmethod
    def sanitize_data(data):
        """Очищаем чувствительные данные перед логированием"""
        if not data:
            return data

        sensitive_fields = [
            'password', 'token', 'secret', 'authorization',
            'csrf_token', 'verification_code', 'access_token'
        ]

        if isinstance(data, dict):
            sanitized = data.copy()
            for key in sanitized:
                if any(sensitive in key.lower() for sensitive in sensitive_fields):
                    sanitized[key] = '***MASKED***'
            return sanitized
        elif isinstance(data, str):
            try:
                json_data = json.loads(data)
                return ServerMonitor.sanitize_data(json_data)
            except:
                patterns = [
                    (r'"password"\s*:\s*"[^"]*"', '"password": "***MASKED***"'),
                    (r'"token"\s*:\s*"[^"]*"', '"token": "***MASKED***"'),
                ]

                sanitized = data
                for pattern, replacement in patterns:
                    sanitized = re.sub(pattern, replacement, sanitized)
                return sanitized
        return data