from models import db, UserLog
from datetime import datetime
from flask import request


def log_user_action(user=None, action_type="UNKNOWN", action_details=None):
    """
    Логирование действий пользователей
    """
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