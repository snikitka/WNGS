# -*- coding: utf-8 -*-
"""Общие хелперы сервисов (выделены из app.py).

Сюда вынесено то, что нужно и самому app.py, и сервисам profile/anketas:
время в Минске, доступность анкет по датам, сохранение файлов, кэш страниц.

Никогда не импортирует app.py — только flask.current_app, поэтому модуль
безопасен для импорта из любого сервиса без циклических зависимостей.
"""
import os
from datetime import datetime
from functools import wraps

import pytz
from flask import request, make_response, current_app
from flask_login import current_user

from extensions import cache

# Каталог файлового хранилища (бывший self-hosted S3; бакет wngs)
S3_BUCKET = 'wngs'


def get_minsk_time():
    """Текущее время в Минске (учёт DST не нужен — Europe/Minsk без перехода)."""
    minsk_tz = pytz.timezone('Europe/Minsk')
    return datetime.now(minsk_tz)


def is_anketa_available(anketa_number):
    """Проверяет доступность анкеты по датам с поддержкой большего количества анкет"""
    try:
        config = current_app.config
        if anketa_number == 1:
            start_str = config['ANKETA_ONE_START']
            stop_str = config['ANKETA_ONE_STOP']
        elif anketa_number == 2:
            start_str = config['ANKETA_TWO_START']
            stop_str = config['ANKETA_TWO_STOP']
        elif anketa_number == 3:
            start_str = config['ANKETA_THREE_START']
            stop_str = config['ANKETA_THREE_STOP']
        elif anketa_number == 4:
            start_str = config['ANKETA_FOUR_START']
            stop_str = config['ANKETA_FOUR_STOP']
        elif anketa_number == 5:
            start_str = config['ANKETA_FIVE_START']
            stop_str = config['ANKETA_FIVE_STOP']
        elif anketa_number == 6:
            start_str = config['ANKETA_SIX_START']
            stop_str = config['ANKETA_SIX_STOP']
        else:
            return False

        # Парсим даты
        start_date = datetime.strptime(start_str, '%d.%m.%Y').date()
        stop_date = datetime.strptime(stop_str, '%d.%m.%Y').date()

        # Текущая дата в Минске
        minsk_tz = pytz.timezone('Europe/Minsk')
        current_date = datetime.now(minsk_tz).date()

        return start_date <= current_date <= stop_date

    except Exception as e:
        current_app.logger.error(f"Error checking anketa availability: {str(e)}")
        return False


def save_to_storage(file_obj, filename):
    """Сохраняет файл в локальное хранилище, возвращает публичный URL."""
    storage_dir = os.path.join(current_app.static_folder, 's3', S3_BUCKET)
    os.makedirs(storage_dir, exist_ok=True)
    path = os.path.join(storage_dir, filename)
    file_obj.save(path)
    return f"/static/s3/{S3_BUCKET}/{filename}"


def contains_unsupported_chars(text):
    """
    Возвращает True, если в строке есть символы, не помещающиеся в 3 байта UTF-8
    (например, эмодзи). MySQL с charset utf8 (utf8mb3) их не примет.
    """
    if not text:
        return False
    for ch in text:
        if ord(ch) > 0xFFFF:  # всё, что выше Basic Multilingual Plane
            return True
    return False


def cache_page(timeout=100, key_prefix='page'):
    """Простой декоратор для кэширования страниц (ответ кэшируется целиком)."""

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Создаем ключ кэша на основе URL и пользователя
            cache_key = f"{key_prefix}_{request.path}"

            # Если пользователь авторизован, добавляем его ID
            if current_user.is_authenticated:
                cache_key += f"_user_{current_user.id}"

            # Для GET запросов с параметрами добавляем их в ключ
            if request.args:
                cache_key += f"_args_{hash(frozenset(request.args.items()))}"

            # Пытаемся получить из кэша
            cached_response = cache.get(cache_key)
            if cached_response is not None and not current_app.debug:
                return cached_response

            # Выполняем функцию
            response = make_response(f(*args, **kwargs))

            # Кэшируем только успешные GET ответы
            if request.method == 'GET' and response.status_code == 200:
                cache.set(cache_key, response, timeout=timeout)

            return response

        return decorated_function

    return decorator
