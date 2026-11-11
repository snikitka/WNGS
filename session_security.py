import secrets
from datetime import datetime, timedelta
from flask import session, request, current_app
from flask_login import current_user
from models import db, UserLog
import hashlib


class SessionSecurity:
    """Усиленная защита сессий - баланс безопасности и удобства"""

    @staticmethod
    def init_session_security():
        """Инициализация сессии с усиленными настройками безопасности"""
        session.permanent = True

        # Усиленные настройки безопасности
        current_app.config.update(
            SESSION_COOKIE_HTTPONLY=True,
            SESSION_COOKIE_SECURE=True,  # Всегда True для production
            SESSION_COOKIE_SAMESITE='Strict',  # Изменено с Lax на Strict
            PERMANENT_SESSION_LIFETIME=timedelta(hours=24)  # Сокращено с 7 дней до 24 часов
        )

    @staticmethod
    def validate_session_security():
        """УСИЛЕННАЯ проверка безопасности сессии"""
        if not current_user.is_authenticated:
            return True

        # 1. ПРОВЕРКА ВРЕМЕНИ АКТИВНОСТИ (строгая)
        last_activity = session.get('last_activity')
        if last_activity:
            try:
                last_active = datetime.fromisoformat(last_activity)
                # Разрешаем неактивность до 24 часов (вместо 30 дней)
                if datetime.utcnow() - last_active > timedelta(hours=24):
                    SessionSecurity._log_security_event("SESSION_EXPIRED_24_HOURS", "INFO")
                    return False
            except:
                # Если ошибка парсинга - блокируем сессию
                SessionSecurity._log_security_event("SESSION_PARSE_ERROR", "WARNING")
                return False

        # 2. ОБНОВЛЯЕМ ВРЕМЯ АКТИВНОСТИ (всегда)
        session['last_activity'] = datetime.utcnow().isoformat()

        # 3. ПРОВЕРКА USER-AGENT (строгая - блокируем при изменении)
        current_ua = request.headers.get('User-Agent', '')[:100]
        stored_ua = session.get('user_agent')

        if stored_ua and stored_ua != current_ua:
            # СТРОГО: блокируем при смене User-Agent
            SessionSecurity._log_security_event(
                "USER_AGENT_CHANGED",
                f"BLOCKED: С {stored_ua} на {current_ua}",
                severity="HIGH"
            )
            return False

        elif not stored_ua:
            # Сохраняем при первом входе
            session['user_agent'] = current_ua

        return True

    @staticmethod
    def enforce_session_limits():
        """СТРОГИЕ ограничения сессий"""
        if not current_user.is_authenticated:
            return True

        # Разрешаем до 3 одновременных сессий (вместо 10)
        max_concurrent_sessions = 3
        user_sessions = session.get('user_sessions', [])

        # Строгая очистка - удаляем старые сессии при превышении лимита
        if len(user_sessions) > max_concurrent_sessions:
            # Удаляем самые старые
            user_sessions.sort(key=lambda x: x.get('created_at', ''))
            user_sessions = user_sessions[-max_concurrent_sessions:]
            session['user_sessions'] = user_sessions
            SessionSecurity._log_security_event(
                "SESSION_LIMIT_EXCEEDED",
                f"Удалены старые сессии, оставлено {max_concurrent_sessions}",
                severity="MEDIUM"
            )

        return True

    @staticmethod
    def rotate_session_after_login():
        """Безопасная смена сессии после входа"""
        # Сохраняем ВСЕ важные данные
        old_data = {
            'csrf_token': session.get('csrf_token'),
            '_permanent': session.get('_permanent'),
            'redirect_url': session.get('redirect_url'),
            'locale': session.get('locale')
        }

        # Очищаем и восстанавливаем
        session.clear()
        session.update(old_data)

        # Устанавливаем флаг свежей сессии
        session['_fresh'] = True
        session['login_time'] = datetime.utcnow().isoformat()

    @staticmethod
    def _log_security_event(event_type, details=None, severity='MEDIUM'):
        """Логирование security событий с правильной классификацией"""
        log_details = {
            'reason': event_type,
            'ip_address': request.remote_addr,
            'user_agent': request.headers.get('User-Agent', '')[:100],
            'endpoint': request.endpoint,
            'user_id': current_user.id if current_user.is_authenticated else None,
            'details': details,
            'severity': severity
        }

        try:
            # Определяем тип действия на основе severity
            action_type = "SECURITY_WARNING" if severity in ['HIGH', 'CRITICAL'] else "SECURITY_INFO"

            log_entry = UserLog(
                user_id=log_details['user_id'],
                action_type=action_type,
                action_details=f"Security event [{severity}]: {event_type} - {details}",
                ip_address=log_details['ip_address'],
                user_agent=log_details['user_agent']
            )
            db.session.add(log_entry)
            db.session.commit()
        except Exception as e:
            current_app.logger.warning(f"Failed to log security event: {str(e)}")


session_security = SessionSecurity()