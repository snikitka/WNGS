from flask_mail import Mail, Message
from flask import current_app, url_for, render_template
from models import db, User
import logging
import requests

mail = Mail()


def init_mail(app):
    mail.init_app(app)


def absolute_url(endpoint, **values):
    """Абсолютный URL для писем.

    Фоновые задачи (thread) работают без request context, поэтому
    url_for(_external=True) падает с «Unable to build URLs outside an active
    request». В этом случае строим путь через url_map (без request) и
    склеиваем с настроенным базовым адресом (SITE_BASE_URL).
    """
    try:
        return url_for(endpoint, _external=True, **values)
    except Exception:
        app = current_app._get_current_object()
        try:
            # Возвращает относительный путь вида /support/ticket/5
            path = app.url_map.build(endpoint, dict(values))
        except Exception:
            path = '/'
        base = (current_app.config.get('SITE_BASE_URL') or 'https://wngs.by').rstrip('/')
        return base + path


def send_ticket_created_notification(ticket):
    """Уведомление пользователю о создании тикета"""
    try:
        subject = "Ваш вопрос принят - Волонтёрский отряд Крылья"

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #3498db, #2c3e50); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                .ticket-info {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #3498db; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Волонтёрский отряд "Крылья"</h1>
                </div>
                <div class="content">
                    <h2>Ваш вопрос принят</h2>
                    <p>Здравствуйте, {ticket.user.first_name}!</p>

                    <div class="ticket-info">
                        <p><strong>Номер заявки:</strong> #{ticket.id}</p>
                        <p><strong>Тема:</strong> {ticket.subject}</p>
                        <p><strong>Статус:</strong> <span style="color: #3498db;">Новый</span></p>
                    </div>

                    <p>Мы получили ваш вопрос и обработаем его в ближайшее время. Обычно мы отвечаем в течение 24 часов.</p>
                    <p>Вы можете отслеживать статус обращения в личном кабинете в разделе "Мои вопросы".</p>

                    <p>С уважением,<br>Команда поддержки волонтёрского отряда "Крылья"</p>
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
            recipients=[ticket.user.email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Ticket creation notification sent to {ticket.user.email}")
        return True

    except Exception as e:
        logging.error(f"Failed to send ticket creation notification: {str(e)}")
        return False


def send_new_ticket_admin_notification(ticket):
    """Уведомление администратору о новом тикете"""
    try:
        admin_email = current_app.config.get('ADMIN_EMAIL', 's.nikitko@internet.ru')

        subject = f"📩 Новый вопрос поддержки #{ticket.id}"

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
                .ticket-info {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #e74c3c; }}
                .btn {{ display: inline-block; padding: 10px 20px; background: #e74c3c; color: white; text-decoration: none; border-radius: 5px; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Новый вопрос в поддержку</h1>
                </div>
                <div class="content">
                    <div class="ticket-info">
                        <p><strong>Тикет:</strong> #{ticket.id}</p>
                        <p><strong>Пользователь:</strong> {ticket.user.first_name} {ticket.user.last_name}</p>
                        <p><strong>Email:</strong> {ticket.user.email}</p>
                        <p><strong>Тема:</strong> {ticket.subject}</p>
                        <p><strong>Время:</strong> {ticket.created_at.strftime('%d.%m.%Y %H:%M')}</p>
                    </div>

                    <p>Первый сообщение пользователя:</p>
                    <div style="background: #f8f9fa; padding: 15px; border-radius: 5px; border-left: 3px solid #3498db;">
                        {ticket.messages[0].message}
                    </div>

                    <div style="text-align: center; margin: 20px 0;">
                        <a href="{absolute_url('admin_support_ticket_detail', ticket_id=ticket.id)}" class="btn">
                            Ответить на вопрос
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
            recipients=[admin_email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"New ticket notification sent to admin")
        return True

    except Exception as e:
        logging.error(f"Failed to send new ticket notification: {str(e)}")
        return False


def send_ticket_reply_notification(ticket, message, is_admin=True):
    """Уведомление о новом ответе в тикете"""
    try:
        if is_admin:
            # Уведомление пользователю об ответе администратора
            subject = f"Новый ответ по вашему вопросу #{ticket.id}"
            recipient = ticket.user.email
        else:
            # Уведомление администратору о новом сообщении пользователя
            subject = f"Новое сообщение в тикете #{ticket.id}"
            recipient = current_app.config.get('ADMIN_EMAIL', 'admin@example.com')

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #3498db, #2c3e50); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                .message {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #3498db; }}
                .btn {{ display: inline-block; padding: 10px 20px; background: #3498db; color: white; text-decoration: none; border-radius: 5px; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Волонтёрский отряд "Крылья"</h1>
                </div>
                <div class="content">
                    <h2>{subject}</h2>

                    <div class="message">
                        <p><strong>Сообщение:</strong></p>
                        <p>{message.message}</p>
                    </div>

                    <div style="text-align: center; margin: 20px 0;">
                        <a href="{absolute_url('support_ticket_detail' if not is_admin else 'admin_support_ticket_detail', ticket_id=ticket.id)}" class="btn">
                            Перейти к вопросу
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
            recipients=[recipient],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Ticket reply notification sent to {recipient}")
        return True

    except Exception as e:
        logging.error(f"Failed to send ticket reply notification: {str(e)}")
        return False


def send_ticket_status_notification(ticket, old_status):
    """Уведомление об изменении статуса тикета"""
    try:
        status_names = {
            'new': 'Новый',
            'in_progress': 'В работе',
            'closed': 'Закрыт',
            'rejected': 'Отклонен'
        }

        subject = f"Статус вашего вопроса #{ticket.id} изменен"

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #3498db, #2c3e50); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                .status-change {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #3498db; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Волонтёрский отряд "Крылья"</h1>
                </div>
                <div class="content">
                    <h2>Изменение статуса вопроса</h2>
                    <p>Здравствуйте, {ticket.user.first_name}!</p>

                    <div class="status-change">
                        <p><strong>Статус вашего вопроса #{ticket.id} был изменен:</strong></p>
                        <p>Было: {status_names.get(old_status, old_status)}</p>
                        <p>Стало: <strong>{status_names.get(ticket.status, ticket.status)}</strong></p>
                    </div>

                    <p>Вы можете просмотреть детали в личном кабинете.</p>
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
            recipients=[ticket.user.email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Ticket status notification sent to {ticket.user.email}")
        return True

    except Exception as e:
        logging.error(f"Failed to send ticket status notification: {str(e)}")
        return False


def send_verification_email(recipient, verification_code, user_name):
    """Отправка email с кодом подтверждения"""
    try:
        subject = "Подтверждение email - Волонтёрский отряд Крылья"

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #3498db, #2c3e50); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                .verification-code {{ font-size: 32px; font-weight: bold; text-align: center; color: #3498db; margin: 20px 0; padding: 15px; background: white; border-radius: 8px; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Волонтёрский отряд "Крылья"</h1>
                </div>
                <div class="content">
                    <h2>Подтверждение email</h2>
                    <p>Здравствуйте, {user_name}!</p>
                    <p>Благодарим вас за регистрацию в системе волонтёрского отряда "Крылья". Для завершения регистрации и активации вашего аккаунта, пожалуйста, введите следующий код подтверждения:</p>

                    <div class="verification-code">
                        {verification_code}
                    </div>

                    <p>Этот код действителен в течение 24 часов.</p>
                    <p>Если вы не регистрировались в нашей системе, пожалуйста, проигнорируйте это письмо.</p>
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
            recipients=[recipient],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Verification email sent to {recipient}")
        return True

    except Exception as e:
        logging.error(f"Failed to send verification email to {recipient}: {str(e)}")
        return False


def send_status_notification(user, old_status, new_status):
    """Отправка уведомления об изменении статуса заявки"""
    try:
        if not user.email_verified:
            return False

        status_names = {
            'sent': 'Отправлена',
            'under_review': 'На рассмотрении',
            'stage1_passed': 'Пройден 1 этап',
            'stage2_passed': 'Пройден 2 этап',
            'stage3_passed': 'Пройден 3 этап',
            'stage4_passed': 'Пройден 4 этап',
            'approved': 'Одобрена',
            'rejected': 'Отказано'
        }

        old_status_name = status_names.get(old_status, old_status)
        new_status_name = status_names.get(new_status, new_status)

        subject = f"Изменение статуса заявки - Волонтёрский отряд Крылья"

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #3498db, #2c3e50); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                .status-change {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #3498db; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Волонтёрский отряд "Крылья"</h1>
                </div>
                <div class="content">
                    <h2>Изменение статуса вашей заявки</h2>
                    <p>Здравствуйте, {user.first_name} {user.last_name}!</p>

                    <div class="status-change">
                        <p><strong>Статус вашей заявки был изменен:</strong></p>
                        <p>Было: {old_status_name}</p>
                        <p>Стало: <strong>{new_status_name}</strong></p>
                    </div>

                    <p>Вы можете проверить текущий статус вашей заявки в личном кабинете на нашем сайте.</p>
                    <p>С уважением,<br>Команда волонтёрского отряда "Крылья"</p>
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
            recipients=[user.email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Status notification sent to {user.email}")
        return True

    except Exception as e:
        logging.error(f"Failed to send status notification to {user.email}: {str(e)}")
        return False


def send_ban_notification(user):
    """Отправка уведомления о блокировке аккаунта"""
    try:
        if not user.email_verified:
            return False

        subject = "Блокировка аккаунта - Волонтёрский отряд Крылья"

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
                    <h2>Уведомление о блокировке аккаунта</h2>
                        <p>Здравствуйте, {user.first_name} {user.last_name}!</p>

                        <div class="warning">
                            <p><strong>Ваш аккаунт был заблокирован администрацией.</strong></p>
                            <p>При возникновении вопросов, пожалуйста, свяжитесь с администрацией через форму на сайте поддержки.</p>
                        </div>
                        <div style="text-align: center; margin: 20px 0;">
                            <a href="https://help.wngs.by/" style="display: inline-block; padding: 10px 20px; background: #3498db; color: white; text-decoration: none; border-radius: 5px;">
                            Связаться с поддержкой
                            </a>
                        </div>
                    <p>С уважением,<br>Команда волонтёрского отряда "Крылья"</p>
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
            recipients=[user.email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Ban notification sent to {user.email}")
        return True

    except Exception as e:
        logging.error(f"Failed to send ban notification to {user.email}: {str(e)}")
        return False


def send_password_reset_email(recipient, reset_token, user_name, is_admin_initiated=False):
    try:
        reset_link = absolute_url('auth.reset_password', token=reset_token)
        subject = 'Восстановление пароля – Волонтёрский отряд "Крылья"'
        html_body = render_template('emails/password_reset.html',
                                    first_name=user_name,
                                    reset_link=reset_link,
                                    is_admin_initiated=is_admin_initiated)
        msg = Message(subject, recipients=[recipient], html=html_body)
        current_app.logger.info(f"Attempting to send password reset email to {recipient}")
        mail.send(msg)
        current_app.logger.info(f"Password reset email sent to {recipient}")
        return True
    except Exception as e:
        current_app.logger.error(f"Failed to send password reset email to {recipient}: {str(e)}", exc_info=True)
        return False


def send_account_deletion_notification(user, deletion_reason):
    """Уведомление об удалении аккаунта"""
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
                    <p>Здравствуйте, {user.first_name} {user.last_name}!</p>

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
            recipients=[user.email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Account deletion notification sent to {user.email}")
        return True

    except Exception as e:
        logging.error(f"Failed to send account deletion notification: {str(e)}")
        return False


def send_telegram_message(chat_id, subject, message):
    """Отправка сообщения в Telegram"""
    try:
        bot_token = current_app.config.get('TELEGRAM_BOT_TOKEN')
        if not bot_token:
            logging.warning("Telegram bot token not configured")
            return False

        # Проверяем, что chat_id валидный
        if not chat_id or not str(chat_id).strip():
            logging.warning(f"Invalid chat_id: {chat_id}")
            return False

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

        # Форматируем сообщение для Telegram (экранируем специальные символы Markdown)
        telegram_message = f"*{escape_markdown(subject)}*\n\n{escape_markdown(message)}"

        payload = {
            'chat_id': chat_id,
            'text': telegram_message,
            'parse_mode': 'MarkdownV2'
        }

        response = requests.post(url, json=payload, timeout=30)

        if response.status_code == 200:
            result = response.json()
            if result.get('ok'):
                logging.info(f"Telegram message sent successfully to {chat_id}")
                return True
            else:
                logging.error(f"Telegram API error: {result.get('description', 'Unknown error')}")
                return False
        else:
            logging.error(f"Telegram API HTTP error: {response.status_code} - {response.text}")
            return False

    except requests.exceptions.Timeout:
        logging.error("Telegram API request timeout")
        return False
    except requests.exceptions.ConnectionError:
        logging.error("Telegram API connection error")
        return False
    except Exception as e:
        logging.error(f"Error sending Telegram message: {str(e)}")
        return False


def escape_markdown(text):
    """Экранирует специальные символы MarkdownV2"""
    if not text:
        return ""

    escape_chars = r'_*[]()~`>#+-=|{}.!'
    return ''.join(['\\' + char if char in escape_chars else char for char in str(text)])


def send_direct_message_email(user, subject, message):
    """Отправка прямого сообщения на email"""
    try:
        # Заменяем переносы строк на <br> ДО вставки в HTML
        formatted_message = message.replace('\n', '<br>')

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #3498db, #2c3e50); color: white; padding: 20px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: #f9f9f9; padding: 20px; border-radius: 0 0 10px 10px; }}
                .message {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; border-left: 4px solid #3498db; }}
                .footer {{ text-align: center; margin-top: 20px; font-size: 12px; color: #666; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Волонтёрский отряд "Крылья"</h1>
                </div>
                <div class="content">
                    <h2>{subject}</h2>
                    <p>Здравствуйте, {user.first_name} {user.last_name}!</p>

                    <div class="message">
                        {formatted_message}
                    </div>

                    <p>С уважением,<br>Команда волонтёрского отряда "Крылья"</p>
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
            recipients=[user.email],
            html=html_body,
            sender=current_app.config['MAIL_DEFAULT_SENDER']
        )

        mail.send(msg)
        logging.info(f"Direct message email sent to {user.email}")
        return True

    except Exception as e:
        logging.error(f"Failed to send direct message email: {str(e)}")
        return False


def send_user_notification(user, subject, message, send_email=True, send_telegram=True):
    """
    Универсальная функция отправки уведомлений пользователю
    Возвращает словарь с результатами отправки
    """
    results = {
        'email_sent': False,
        'telegram_sent': False,
        'email_error': None,
        'telegram_error': None
    }

    try:
        # Отправка на email
        if send_email and user.email_verified and user.email:
            try:
                email_success = send_direct_message_email(user, subject, message)
                results['email_sent'] = email_success
                if not email_success:
                    results['email_error'] = 'Failed to send email'
            except Exception as e:
                results['email_error'] = str(e)
                logging.error(f"Error sending email to {user.email}: {str(e)}")

        # Отправка в Telegram
        if send_telegram and user.telegram_linked and user.telegram_id:
            try:
                telegram_success = send_telegram_message(user.telegram_id, subject, message)
                results['telegram_sent'] = telegram_success
                if not telegram_success:
                    results['telegram_error'] = 'Failed to send Telegram message'
            except Exception as e:
                results['telegram_error'] = str(e)
                logging.error(f"Error sending Telegram to {user.telegram_id}: {str(e)}")

        return results

    except Exception as e:
        logging.error(f"Error in send_user_notification for user {user.id}: {str(e)}")
        return results