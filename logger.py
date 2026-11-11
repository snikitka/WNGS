from config import Config
from models import db, UserLog
from datetime import datetime
from flask import request
import queue
import threading

# ===== Фоновое батч-логирование просмотров страниц =====
# Раньше каждый запрос синхронно делал commit в БД — это главный тормоз.
# Записи складываются в очередь, поток пишет их пачками.
_view_queue = queue.Queue(maxsize=1000)
_VIEW_FLUSH_INTERVAL = 5.0  # секунд между сбросами пачек
_view_worker_started = False
_view_lock = threading.Lock()


def _view_worker():
    """Фоновый поток: собирает просмотры страниц и пишет пачками в БД."""
    while True:
        batch = []
        try:
            item = _view_queue.get(timeout=_VIEW_FLUSH_INTERVAL)
            if item is None:
                return
            batch.append(item)
        except queue.Empty:
            continue

        # Забираем всё, что накопилось, не дожидаясь таймаута
        while True:
            try:
                item = _view_queue.get_nowait()
            except queue.Empty:
                break
            if item is None:
                return
            batch.append(item)

        try:
            with _app_context():
                for data in batch:
                    db.session.add(UserLog(**data))
                db.session.commit()
        except Exception as e:
            print(f"Error flushing page view log batch: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass


def _app_context():
    """Контекст приложения для фонового потока (берём из app-модуля)."""
    from app import app
    return app.app_context()


def _ensure_view_worker():
    global _view_worker_started
    with _view_lock:
        if not _view_worker_started:
            t = threading.Thread(target=_view_worker, daemon=True)
            t.start()
            _view_worker_started = True


def log_page_view_async(user=None, action_type="PAGE_VIEW", action_details=None):
    """Поставить просмотр страницы в очередь фоновой записи (не блокирует запрос)."""
    if not Config.LOGS:
        return
    try:
        data = dict(
            user_id=user.id if user else None,
            action_type=action_type,
            uid=user.uid if user else None,
            action_details=action_details,
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            created_at=datetime.utcnow(),
        )
        _ensure_view_worker()
        _view_queue.put_nowait(data)
    except Exception:
        # Переполненная очередь или иная ошибка — не прерываем запрос
        pass


def log_user_action(user=None, action_type="UNKNOWN", action_details=None):
    if not Config.LOGS:
        return  # Логи отключены полностью
    try:

        log_entry = UserLog(
            user_id=user.id if user else None,
            action_type=action_type,
            uid=user.uid if user else None,
            action_details=action_details,
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            created_at=datetime.utcnow()
        )

        db.session.add(log_entry)
        db.session.commit()

        return True
    except Exception as e:
        print(f"Error logging user action: {str(e)}")
        db.session.rollback()
        return False


def log_anonymous_action(action_type="UNKNOWN", action_details=None):
    """
    Логирование анонимных действий (до входа в систему)
    """
    if not Config.LOGS:
        return  # Логи отключены полностью
    try:
        log_entry = UserLog(
            user_id=None,
            action_type=action_type,
            uid=None,
            action_details=action_details,
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
            created_at=datetime.utcnow()
        )

        db.session.add(log_entry)
        db.session.commit()

        return True
    except Exception as e:
        print(f"Error logging anonymous action: {str(e)}")
        db.session.rollback()
        return False

def log_security_violation(user, action, target_user=None):
    """Логирование попыток нарушения безопасности"""
    if not Config.LOGS:
        return  # Логи отключены полностью
    log_user_action(user, "SECURITY_VIOLATION_ATTEMPT",
                   f"Попытка {action} " + (f"на пользователя {target_user.username}" if target_user else ""))