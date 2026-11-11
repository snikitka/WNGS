# task_queue.py
from redis_client import redis_client
from rq import Queue

# одна очередь для всех задач приложения
queue = Queue("wings_tasks", connection=redis_client)
