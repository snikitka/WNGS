"""
LogCollector - Клиент для отправки логов на удаленный сервер

Использование:
    from log_collector import remote_logger, log_user_action_remote

    # Логирование действия пользователя
    log_user_action_remote(
        user=current_user,
        action_type='LOGIN',
        action_details='User logged in successfully'
    )
"""

import os
import requests
import queue
import threading
from datetime import datetime
from flask import request
import logging

logger = logging.getLogger(__name__)


class RemoteLogCollector:
    """
    Асинхронный сборщик логов с отправкой на удаленный сервер
    """
    def __init__(self, remote_url, api_key, batch_size=50, flush_interval=10):
        self.remote_url = remote_url
        self.api_key = api_key
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.queue = queue.Queue()
        self.running = True

        # Запускаем фоновый поток для отправки
        self.worker = threading.Thread(target=self._worker, daemon=True)
        self.worker.start()

        logger.info(f"RemoteLogCollector initialized: {remote_url}")

    def log(self, log_data):
        """Добавить лог в очередь"""
        try:
            self.queue.put(log_data, block=False)
        except queue.Full:
            logger.warning("Log queue is full, dropping log entry")

    def _worker(self):
        """Фоновый процесс отправки логов"""
        batch = []
        last_flush = datetime.now()

        while self.running:
            try:
                # Собираем батч
                while len(batch) < self.batch_size:
                    try:
                        log = self.queue.get(timeout=1)
                        batch.append(log)
                    except queue.Empty:
                        break

                # Отправляем если батч полный или прошло время
                if batch and (len(batch) >= self.batch_size or
                             (datetime.now() - last_flush).seconds >= self.flush_interval):
                    self._send_batch(batch)
                    batch = []
                    last_flush = datetime.now()

            except Exception as e:
                logger.error(f"Log worker error: {e}")

    def _send_batch(self, batch):
        """Отправить батч логов на сервер"""
        try:
            response = requests.post(
                f"{self.remote_url}/api/logs/batch",
                json={
                    'logs': batch,
                    'source': os.environ.get('HOSTNAME', 'wings-adp'),
                    'batch_timestamp': datetime.utcnow().isoformat() + 'Z',
                    'count': len(batch)
                },
                headers={
                    'X-API-Key': self.api_key,
                    'Content-Type': 'application/json'
                },
                timeout=5
            )

            if response.status_code == 201:  # 201 Created
                logger.info(f"Successfully sent {len(batch)} logs to remote server")
            else:
                logger.error(f"Failed to send logs: {response.status_code} - {response.text}")
                self._fallback_to_local(batch)

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to send logs to remote server: {e}")
            self._fallback_to_local(batch)
        except Exception as e:
            logger.error(f"Unexpected error sending logs: {e}")
            self._fallback_to_local(batch)

    def _fallback_to_local(self, batch):
        """Сохранить в локальную БД если удаленный сервер недоступен"""
        # Только для критичных событий сохраняем в локальную БД
        critical_actions = [
            'LOGIN', 'LOGOUT', 'REGISTRATION',
            'SECURITY_VIOLATION', 'ADMIN_ACTION',
            'PASSWORD_CHANGE', 'EMAIL_VERIFIED',
            'ANKETA_COMPLETED', 'ANKETA_APPROVED',
            'ANKETA_REJECTED', 'FILE_UPLOAD'
        ]

        from flask import current_app

        # Получаем app из current_app или из глобальной переменной
        try:
            app = current_app._get_current_object()
        except RuntimeError:
            # Если нет контекста, пытаемся получить app из глобальной переменной
            try:
                from app import app
            except ImportError:
                logger.error("Cannot import app for fallback logging")
                return

        with app.app_context():
            from models import UserLog, db

            for log_data in batch:
                # Пропускаем некритичные события
                if log_data.get('action_type') not in critical_actions:
                    continue

                try:
                    # Сохраняем в локальную таблицу UserLog
                    log_entry = UserLog(
                        user_id=log_data.get('user_id'),
                        uid=log_data.get('uid'),
                        action_type=log_data.get('action_type'),
                        action_details=log_data.get('action_details'),
                        ip_address=log_data.get('ip_address'),
                        user_agent=log_data.get('user_agent')
                    )
                    db.session.add(log_entry)
                    db.session.commit()
                except Exception as e:
                    logger.error(f"Failed to save log to local database: {e}")
                    db.session.rollback()

    def shutdown(self):
        """Остановить worker и отправить оставшиеся логи"""
        self.running = False
        self.worker.join(timeout=5)


# Инициализация глобального логгера
remote_logger = None

def init_remote_logger(app):
    """
    Инициализировать удаленный логгер
    Вызывать в app.py после создания Flask приложения
    """
    global remote_logger

    log_server_url = app.config.get('LOG_SERVER_URL')
    log_server_api_key = app.config.get('LOG_SERVER_API_KEY')

    if log_server_url and log_server_api_key:
        remote_logger = RemoteLogCollector(
            remote_url=log_server_url,
            api_key=log_server_api_key,
            batch_size=app.config.get('LOG_BATCH_SIZE', 50),
            flush_interval=app.config.get('LOG_FLUSH_INTERVAL', 10)
        )
        logger.info("Remote logging enabled")
    else:
        logger.warning("Remote logging disabled: LOG_SERVER_URL or LOG_SERVER_API_KEY not configured")


def log_user_action_remote(user, action_type, action_details=None, severity='INFO'):
    """
    Логирование действия пользователя с отправкой на удаленный сервер

    Args:
        user: Объект пользователя (или None для анонимных действий)
        action_type: Тип действия (LOGIN, LOGOUT, REGISTRATION, etc.)
        action_details: Дополнительные детали (опционально)
        severity: Уровень важности (INFO, WARNING, ERROR, CRITICAL)
    """
    if not remote_logger:
        # Если удаленный логгер не настроен, используем локальное логирование
        # (модуль называется logger, не utils)
        try:
            from logger import log_user_action
            log_user_action(user, action_type, action_details)
        except Exception as e:
            logger.error(f"Failed to write local log fallback: {e}")
        return

    # Получаем реальный IP (за прокси Nginx)
    real_ip = None
    if request:
        real_ip = request.headers.get('X-Forwarded-For', request.headers.get('X-Real-IP', request.remote_addr))
        if real_ip and ',' in real_ip:
            real_ip = real_ip.split(',')[0].strip()

    log_data = {
        'user_id': user.id if user else None,
        'uid': user.uid if user else None,
        'action_type': action_type,
        'action_details': action_details,
        'ip_address': real_ip,
        'user_agent': request.headers.get('User-Agent') if request else None,
        'timestamp': datetime.utcnow().isoformat(),
        'severity': severity,
        'application': 'wings-adp',
        'environment': os.environ.get('ENV', 'production')
    }

    # Отправляем на удаленный сервер
    remote_logger.log(log_data)

    # Дублируем в локальную БД для критичных событий
    critical_actions = [
        'LOGIN', 'LOGOUT', 'REGISTRATION',
        'SECURITY_VIOLATION', 'ADMIN_ACTION',
        'PASSWORD_CHANGE', 'EMAIL_VERIFIED',
        'ANKETA_COMPLETED', 'ANKETA_APPROVED',
        'ANKETA_REJECTED', 'FILE_UPLOAD'
    ]

    # Критические события сохраняем в локальную БД как fallback
    if action_type in critical_actions or severity in ['ERROR', 'CRITICAL']:
        try:
            from flask import current_app
            app = current_app._get_current_object()
        except RuntimeError:
            try:
                from app import app
            except ImportError:
                logger.error("Cannot import app for fallback logging")
                return

        with app.app_context():
            try:
                from models import UserLog, db
                log_entry = UserLog(
                    user_id=user.id if user else None,
                    action_type=action_type,
                    action_details=action_details,
                    ip_address=None,
                    user_agent=None
                )
                db.session.add(log_entry)
                db.session.commit()
            except Exception as e:
                logger.error(f"Failed to save critical log to local DB: {e}")
