import requests
import logging
from flask import request, redirect, url_for, render_template, session
from functools import wraps


class GeoBlocker:
    """Блокировка пользователей не из России и Беларуси"""

    ALLOWED_COUNTRIES = ['RU', 'BY']  # Россия и Беларусь

    @staticmethod
    def get_country_by_ip(ip):
        """Определение страны по IP"""
        try:

            response = requests.get(f'http://ip-api.com/json/{ip}', timeout=5)
            if response.status_code == 200:
                data = response.json()
                return data.get('countryCode')
        except Exception as e:
            logging.error(f"Error getting country for IP {ip}: {str(e)}")
        return None

    @staticmethod
    def should_block_request():
        """Проверяет, нужно ли блокировать запрос"""
        # Пропускаем некоторые endpoints
        excluded_paths = [
            '/static/', '/health/', '/status-board',
            '/error/region-blocked', '/api/status/'
        ]
        current_path = request.path
        if any(current_path.startswith(path) for path in excluded_paths):
            return False

        # Проверяем кэш в сессии
        if 'country_check' in session:
            return session['country_check'] == 'blocked'

        # Получаем IP
        ip = request.remote_addr
        if request.headers.get('X-Forwarded-For'):
            ip = request.headers.get('X-Forwarded-For').split(',')[0].strip()

        # Определяем страну
        country = GeoBlocker.get_country_by_ip(ip)

        if country and country not in GeoBlocker.ALLOWED_COUNTRIES:
            session['country_check'] = 'blocked'
            return True
        else:
            session['country_check'] = 'allowed'
            return False


geo_blocker = GeoBlocker()


def check_region(f):
    """Декоратор для проверки региона"""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if geo_blocker.should_block_request():
            return redirect(url_for('region_blocked'))
        return f(*args, **kwargs)

    return decorated_function