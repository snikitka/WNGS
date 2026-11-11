"""Отладка фонового логирования просмотров: очередь, поток, запись в БД."""
import os
import time

os.environ.setdefault('SQLALCHEMY_DATABASE_URI', 'sqlite:///local_dev.db')
os.environ.setdefault('SESSION_TYPE', 'filesystem')
os.environ.setdefault('CACHE_TYPE', 'simple')
os.environ.setdefault('LOG_SERVER_URL', '')
os.environ.setdefault('LOG_SERVER_API_KEY', '')
# .env содержит LOGS=False — для проверки механизма принудительно включаем
os.environ['LOGS'] = 'True'

from app import app
import logger

print('LOGS =', logger.Config.LOGS)
print('worker started =', logger._view_worker_started)

with app.test_request_context('/test-page', base_url='http://127.0.0.1'):
    try:
        logger.log_page_view_async(None, 'PAGE_VIEW_ANONYMOUS', 'debug test')
        print('put ok, queue size =', logger._view_queue.qsize())
    except Exception as e:
        print('PUT FAILED:', type(e).__name__, e)

print('worker started after put =', logger._view_worker_started)
time.sleep(7)

import sqlite3
con = sqlite3.connect('instance/local_dev.db')
n = con.execute(
    "SELECT COUNT(*) FROM user_logs WHERE action_type LIKE 'PAGE_VIEW%'"
).fetchone()[0]
print('PAGE_VIEW rows in DB =', n)
print('last 5 rows:', con.execute(
    "SELECT action_type, action_details, created_at FROM user_logs ORDER BY id DESC LIMIT 5"
).fetchall())
con.close()
