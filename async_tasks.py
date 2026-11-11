"""
Асинхронные задачи для отправки email через threading
Не требует воркеров и Redis Queue
"""
import logging
import threading
from functools import wraps


def async_task(f):
    """Декоратор для выполнения функции в отдельном потоке"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        thread = threading.Thread(target=f, args=args, kwargs=kwargs)
        thread.daemon = True
        thread.start()
        return thread
    return wrapper


@async_task
def send_verification_email_task(app, recipient, verification_code, user_name):
    """Асинхронная отправка email с кодом подтверждения"""
    with app.app_context():
        from email_sender import send_verification_email
        try:
            return send_verification_email(recipient, verification_code, user_name)
        except Exception as e:
            logging.error(f"send_verification_email_task failed: {str(e)}")
            return False


@async_task
def send_password_reset_email_task(app, recipient, reset_token, user_name, is_admin_initiated=False):
    """Асинхронная отправка email для восстановления пароля"""
    with app.app_context():
        from email_sender import send_password_reset_email
        try:
            return send_password_reset_email(recipient, reset_token, user_name, is_admin_initiated)
        except Exception as e:
            logging.error(f"send_password_reset_email_task failed: {str(e)}")
            return False


@async_task
def send_ticket_created_notification_task(app, ticket_id):
    """Асинхронное уведомление о создании тикета"""
    with app.app_context():
        from email_sender import send_ticket_created_notification
        from models import SupportTicket
        try:
            ticket = SupportTicket.query.get(ticket_id)
            if not ticket:
                logging.error(f"Ticket {ticket_id} not found")
                return False
            return send_ticket_created_notification(ticket)
        except Exception as e:
            logging.error(f"send_ticket_created_notification_task failed: {str(e)}")
            return False


@async_task
def send_new_ticket_admin_notification_task(app, ticket_id):
    """Асинхронное уведомление администратору о новом тикете"""
    with app.app_context():
        from email_sender import send_new_ticket_admin_notification
        from models import SupportTicket
        try:
            ticket = SupportTicket.query.get(ticket_id)
            if not ticket:
                logging.error(f"Ticket {ticket_id} not found")
                return False
            return send_new_ticket_admin_notification(ticket)
        except Exception as e:
            logging.error(f"send_new_ticket_admin_notification_task failed: {str(e)}")
            return False


@async_task
def send_ticket_reply_notification_task(app, ticket_id, message_id, is_admin=True):
    """Асинхронное уведомление о новом ответе в тикете"""
    with app.app_context():
        from email_sender import send_ticket_reply_notification
        from models import SupportTicket, TicketMessage
        try:
            ticket = SupportTicket.query.get(ticket_id)
            message = TicketMessage.query.get(message_id)
            if not ticket or not message:
                logging.error(f"Ticket {ticket_id} or message {message_id} not found")
                return False
            return send_ticket_reply_notification(ticket, message, is_admin)
        except Exception as e:
            logging.error(f"send_ticket_reply_notification_task failed: {str(e)}")
            return False


@async_task
def send_ticket_status_notification_task(app, ticket_id, old_status):
    """Асинхронное уведомление об изменении статуса тикета"""
    with app.app_context():
        from email_sender import send_ticket_status_notification
        from models import SupportTicket
        try:
            ticket = SupportTicket.query.get(ticket_id)
            if not ticket:
                logging.error(f"Ticket {ticket_id} not found")
                return False
            return send_ticket_status_notification(ticket, old_status)
        except Exception as e:
            logging.error(f"send_ticket_status_notification_task failed: {str(e)}")
            return False


@async_task
def send_status_notification_task(app, user_id, old_status, new_status):
    """Асинхронное уведомление об изменении статуса заявки"""
    with app.app_context():
        from email_sender import send_status_notification
        from models import User
        try:
            user = User.query.get(user_id)
            if not user:
                logging.error(f"User {user_id} not found")
                return False
            return send_status_notification(user, old_status, new_status)
        except Exception as e:
            logging.error(f"send_status_notification_task failed: {str(e)}")
            return False


@async_task
def send_ban_notification_task(app, user_id):
    """Асинхронное уведомление о блокировке аккаунта"""
    with app.app_context():
        from email_sender import send_ban_notification
        from models import User
        try:
            user = User.query.get(user_id)
            if not user:
                logging.error(f"User {user_id} not found")
                return False
            return send_ban_notification(user)
        except Exception as e:
            logging.error(f"send_ban_notification_task failed: {str(e)}")
            return False


@async_task
def send_account_deletion_notification_task(app, user_email, user_first_name, user_last_name, deletion_reason):
    """Асинхронное уведомление об удалении аккаунта"""
    with app.app_context():
        from email_sender import Message, mail
        from flask import current_app
        try:
            subject = "Ваш аккаунт удален - Волонтёрский отряд Крылья"

            html_body = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <style>
                    body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                    .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                    .header {{ background: linear-gradient(135deg, #e74c3c, #c0392b); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                    .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                    .warning {{ background: #ffeaa7; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #e74c3c; }}
                    .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1>Волонтёрский отряд "Крылья"</h1>
                    </div>
                    <div class="content">
                        <h2>Уведомление об удалении аккаунта</h2>
                        <p>Здравствуйте, {user_first_name} {user_last_name}!</p>

                        <div class="warning">
                            <p><strong>Ваш аккаунт был удален администратором.</strong></p>
                            <p><strong>Причина:</strong> {deletion_reason}</p>
                        </div>

                        <p>Вы больше не можете входить в систему с этим аккаунтом.</p>
                        <p>Если вы считаете, что это произошло по ошибке, пожалуйста, свяжитесь с поддержкой.</p>

                        <div style="text-align: center; margin: 20px 0;">
                            <a href="https://help.wngs.by/" style="display: inline-block; padding: 10px 20px; background: #3498db; color: white; text-decoration: none; border-radius: 5px;">
                            Связаться с поддержкой
                            </a>
                        </div>
                    </div>
                    <div class="footer">
                        <p>© 2026 Волонтёрский отряд "Крылья". Все права защищены.</p>
                    </div>
                </div>
            </body>
            </html>
            """

            msg = Message(
                subject=subject,
                recipients=[user_email],
                html=html_body,
                sender=current_app.config['MAIL_DEFAULT_SENDER']
            )

            mail.send(msg)
            logging.info(f"Account deletion notification sent to {user_email}")
            return True

        except Exception as e:
            logging.error(f"send_account_deletion_notification_task failed: {str(e)}")
            return False


@async_task
def send_direct_message_email_task(app, user_id, subject, message):
    """Асинхронная отправка прямого сообщения на email"""
    with app.app_context():
        from email_sender import send_direct_message_email
        from models import User
        try:
            user = User.query.get(user_id)
            if not user:
                logging.error(f"User {user_id} not found")
                return False
            return send_direct_message_email(user, subject, message)
        except Exception as e:
            logging.error(f"send_direct_message_email_task failed: {str(e)}")
            return False


@async_task
def send_user_notification_task(app, user_id, subject, message, send_email=True, send_telegram=True):
    """Асинхронная отправка уведомления пользователю"""
    with app.app_context():
        from email_sender import send_user_notification
        from models import User
        try:
            user = User.query.get(user_id)
            if not user:
                logging.error(f"User {user_id} not found")
                return {
                    'email_sent': False,
                    'telegram_sent': False,
                    'email_error': 'User not found',
                    'telegram_error': 'User not found'
                }
            return send_user_notification(user, subject, message, send_email, send_telegram)
        except Exception as e:
            logging.error(f"send_user_notification_task failed: {str(e)}")
            return {
                'email_sent': False,
                'telegram_sent': False,
                'email_error': str(e),
                'telegram_error': str(e)
            }
