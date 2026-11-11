"""Фоновый rq-воркер очереди wings_tasks (продакшен).

Важно: задачи очереди используют current_app и Model.query, поэтому воркер
работает внутри контекста Flask-приложения (AppContextWorker). Без контекста
задачи падали бы с "Working outside of application context".
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
os.chdir(BASE_DIR)

from rq import Worker, Queue
from redis_client import redis_client

# Очередь должна совпадать с task_queue.py (Queue("wings_tasks"))
listen = ["wings_tasks"]


def main():
    # Импорт приложения создаёт Flask-app, поднимает пул БД и т.д.
    from app import app

    class AppContextWorker(Worker):
        """Выполняет каждую задачу внутри контекста приложения Flask."""

        def perform_job(self, job, *args, **kwargs):
            with app.app_context():
                return super().perform_job(job, *args, **kwargs)

    queues = [Queue(name, connection=redis_client) for name in listen]
    worker = AppContextWorker(queues, connection=redis_client)
    worker.work()


if __name__ == "__main__":
    main()
