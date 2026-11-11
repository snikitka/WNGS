"""
RQ Worker для обработки асинхронных задач отправки email
Запуск: python worker.py
"""
import os
from redis import Redis
from rq import Worker, Queue, Connection
from dotenv import load_dotenv

load_dotenv()

# Подключение к Redis
redis_url = os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0')
redis_conn = Redis.from_url(redis_url)

if __name__ == '__main__':
    # Очередь должна совпадать с task_queue.py (Queue("wings_tasks"))
    with Connection(redis_conn):
        worker = Worker(['wings_tasks'], connection=redis_conn)
        print('Starting RQ worker for wings_tasks...')
        worker.work()
