# -*- coding: utf-8 -*-
"""Уведомления пользователям: на сайте (колокольчик) + в Telegram.

Сайт-уведомления хранятся в таблице `notifications` и показываются в шапке.
Telegram-сообщения уходят асинхронно (очередь rq) через существующую
функцию email_sender.send_user_notification — только при привязанном боте
(user.telegram_linked + user.telegram_id), чтобы не спамить всем.

Важно: email-канал здесь по умолчанию выключен (SMTP хостера отдаёт
535 Authentication failed — до решения вопроса с SMTP пишем только на сайт
и в Telegram).
"""
import logging

from models import Notification, db


def create_notification(user_id, title, body='', link=''):
    """Создаёт уведомление на сайте. Возвращает Notification или None."""
    try:
        note = Notification(user_id=user_id,
                            title=(title or '')[:200],
                            body=body or '',
                            link=link or '')
        db.session.add(note)
        db.session.commit()
        return note
    except Exception as e:
        db.session.rollback()
        logging.error(f'create_notification failed for user {user_id}: {e}')
        return None


def notify_user(user, title, body='', link='', telegram=True):
    """Уведомление пользователю: на сайте сразу + в Telegram (очередь).

    user — объект User (нужен user.id и привязка Telegram).
    """
    if user is None:
        return None
    create_notification(user.id, title, body, link)

    if telegram and getattr(user, 'telegram_linked', False) and getattr(user, 'telegram_id', None):
        try:
            from async_tasks import send_user_notification_task
            from flask import current_app
            send_user_notification_task(current_app._get_current_object(),
                                        user.id, title, body or title,
                                        send_email=False, send_telegram=True)
        except Exception as e:
            logging.error(f'notify_user telegram enqueue failed for {user.id}: {e}')
    return True
