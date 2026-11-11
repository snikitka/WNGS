# tasks.py
import logging

# используем реальные функции из email_sender.py
from email_sender import (
    send_password_reset_email,
    send_ticket_created_notification,
    send_ticket_reply_notification,
    send_ticket_status_notification,
    send_ban_notification,
    send_status_notification,
    send_account_deletion_notification,
    send_direct_message_email,
    send_telegram_message,
    send_user_notification
)

# Импорт моделей в теле функций (чтобы избежать circular import при старте воркера)
def send_password_reset_email_task(recipient, reset_token, user_name, is_admin_initiated=False):
    try:
        return send_password_reset_email(recipient, reset_token, user_name, is_admin_initiated=is_admin_initiated)
    except Exception:
        logging.exception("send_password_reset_email_task failed")
        return False

def send_ticket_created_notification_task(ticket_id):
    from models import SupportTicket
    ticket = SupportTicket.query.get(ticket_id)
    if not ticket:
        logging.error("send_ticket_created_notification_task: ticket not found %s", ticket_id)
        return False
    try:
        return send_ticket_created_notification(ticket)
    except Exception:
        logging.exception("send_ticket_created_notification_task failed")
        return False

def send_ticket_reply_notification_task(ticket_id, message_id):
    from models import TicketMessage
    message = TicketMessage.query.get(message_id)
    if not message:
        logging.error("send_ticket_reply_notification_task: message not found %s", message_id)
        return False
    try:
        return send_ticket_reply_notification(message)
    except Exception:
        logging.exception("send_ticket_reply_notification_task failed")
        return False

def send_direct_message_email_task(user_id, subject, message):
    from models import User
    user = User.query.get(user_id)
    if not user:
        logging.error("send_direct_message_email_task: user not found %s", user_id)
        return False
    try:
        return send_direct_message_email(user, subject, message)
    except Exception:
        logging.exception("send_direct_message_email_task failed")
        return False

def send_user_notification_task(user_id, subject, message, send_email_flag, send_telegram_flag):
    from models import User
    user = User.query.get(user_id)
    if not user:
        logging.error("send_user_notification_task: user not found %s", user_id)
        return {"email_sent": False, "telegram_sent": False, "email_error": "user_not_found", "telegram_error": "user_not_found"}
    try:
        return send_user_notification(user=user, subject=subject, message=message, send_email=send_email_flag, send_telegram=send_telegram_flag)
    except Exception as e:
        logging.exception("send_user_notification_task failed")
        return {"email_sent": False, "telegram_sent": False, "email_error": str(e), "telegram_error": str(e)}
