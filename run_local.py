"""Локальный запуск приложения для проверки правок без Redis/MySQL.

Использует sqlite и встроенные хранилища Flask (filesystem-сессии,
in-memory кэш). НЕ для прода.

Запуск:  .venv\\Scripts\\python.exe run_local.py
"""
import os

# До импорта app: подменяем внешние зависимости на локальные
os.environ.setdefault('SQLALCHEMY_DATABASE_URI', 'sqlite:///local_dev.db')
os.environ.setdefault('SESSION_TYPE', 'filesystem')
os.environ.setdefault('CACHE_TYPE', 'simple')
os.environ.setdefault('LOG_SERVER_URL', '')
os.environ.setdefault('LOG_SERVER_API_KEY', '')

import app as app_module

flask_app = app_module.app

# Flask-Session / Flask-Caching инициализируются в app.py по Config,
# поэтому переопределяем конфиг после импорта
flask_app.config['SESSION_TYPE'] = 'filesystem'
flask_app.config['CACHE_TYPE'] = 'simple'

if __name__ == '__main__':
    flask_app.run(debug=True, host='127.0.0.1', port=6060)
