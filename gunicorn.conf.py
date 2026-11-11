# -*- coding: utf-8 -*-
"""Конфигурация gunicorn для продакшена WNGS.

Множество воркеров = несколько процессов Flask (общие сессии/кэш/счётчики
через Redis), потоки внутри воркера — для I/O-операций (БД, внешние API).
Число соединений с БД: воркеры × (DB_POOL_SIZE + DB_MAX_OVERFLOW) из .env
не должно быть больше max_connections MariaDB.
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Приложение слушает только localhost — снаружи отдаёт nginx
bind = "127.0.0.1:8095"

# 4 vCPU: 4 воркера × 4 потока = 16 одновременных запросов на процесс
workers = int(os.environ.get("GUNICORN_WORKERS", 4))
threads = int(os.environ.get("GUNICORN_THREADS", 4))
worker_class = "gthread"

# Не превышать 5 минут на запрос (внешние API имеют таймауты ≤ 10 с)
timeout = 120
graceful_timeout = 30
keepalive = 5

# preload НЕ включаем: при импорте app.py стартуют фоновые потоки
# (батч-логирование, отправка логов), которые не переживают fork.
preload_app = False

# Временные файлы worker'ов — в tmpfs (быстрее диск, меньше износ):
# gunicorn кладёт сюда семафоры для синхронизации воркеров.
worker_tmp_dir = "/dev/shm"

# Логи → stdout/stderr (systemd/journald)
accesslog = "-"
errorlog = "-"
loglevel = "info"
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s "%(D)sµs" "%(f)s"'

# Ограничение на время жизни воркера (периодический ребут против утечек)
max_requests = 2000
max_requests_jitter = 200
