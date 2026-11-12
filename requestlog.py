# -*- coding: utf-8 -*-
"""Трекинг запросов: request_id на каждый запрос, логи в Redis.

Назначение:
  * X-Request-ID в каждом ответе — по нему запрос ищется в журнале gunicorn
    и в Redis-логе (корреляция жалоб пользователя с конкретным запросом).
  * Лог запросов (IP, пользователь, путь, статус, длительность) — для
    «брандмауэра»: выявления нескольких аккаунтов с одного IP, аномальной
    частоты запросов. Админка показывает связки, блокировка — вручную.

Хранение в Redis (срок жизни — 7 дней):
  reqlog:recent      list  — последние N записей (JSON), для общей таблицы
  reqlog:entry:{rid} string — полная запись по request_id
  reqlog:ip:{ip}     list  — записи по IP (для фильтра в админке)
  reqlog:user:{id}   list  — записи по пользователю
"""
import json
import time
import uuid

from flask import g, request

RECENT_KEY = 'reqlog:recent'
MAX_RECENT = 5000        # размер общего списка
MAX_PER_INDEX = 200      # размер списков по IP/пользователю
ENTRY_TTL = 7 * 24 * 3600  # 7 дней

# Пути, которые не логируем (шум: статика, health-check, иконки)
_SKIP_PREFIXES = ('/static/', '/favicon', '/_ft/')


def start_request():
    """Генерирует request_id для запроса (вызывается в before_request)."""
    g.request_id = uuid.uuid4().hex
    g.request_started = time.time()


def client_ip():
    """Клиентский IP: X-Forwarded-For от nginx, иначе remote_addr."""
    xff = request.headers.get('X-Forwarded-For', '')
    ip = xff.split(',')[0].strip() if xff else (request.remote_addr or '')
    return ip or '-'


def _current_user_id():
    try:
        from flask_login import current_user
        if current_user.is_authenticated:
            return current_user.id
    except Exception:
        pass
    return None


def finish_request(response=None):
    """Ставит X-Request-ID и пишет запись о запросе в Redis.

    Никогда не должен уронить запрос: все ошибки логируются и проглатываются.
    """
    rid = getattr(g, 'request_id', None)
    if not rid:
        return
    if response is not None:
        response.headers['X-Request-ID'] = rid

    if request.path.startswith(_SKIP_PREFIXES):
        return

    started = getattr(g, 'request_started', None)
    duration_ms = int((time.time() - started) * 1000) if started else -1

    entry = {
        'rid': rid,
        'ts': int(time.time()),
        'method': request.method,
        'path': request.path[:200],
        'status': response.status_code if response is not None else 0,
        'ms': duration_ms,
        'ip': client_ip(),
        'uid': _current_user_id(),
        'ua': (request.headers.get('User-Agent', '') or '')[:180],
    }
    record_entry(entry)


def record_entry(entry):
    """Пишет запись в Redis-индексы. Тихо переносит недоступность Redis."""
    try:
        from redis_client import redis_client
        payload = json.dumps(entry, ensure_ascii=False)
        pipe = redis_client.pipeline()
        pipe.lpush(RECENT_KEY, payload)
        pipe.ltrim(RECENT_KEY, 0, MAX_RECENT - 1)
        pipe.setex(f"reqlog:entry:{entry['rid']}", ENTRY_TTL, payload)

        ip_key = f"reqlog:ip:{entry['ip']}"
        pipe.lpush(ip_key, payload)
        pipe.ltrim(ip_key, 0, MAX_PER_INDEX - 1)
        pipe.expire(ip_key, ENTRY_TTL)

        if entry['uid']:
            user_key = f"reqlog:user:{entry['uid']}"
            pipe.lpush(user_key, payload)
            pipe.ltrim(user_key, 0, MAX_PER_INDEX - 1)
            pipe.expire(user_key, ENTRY_TTL)
        pipe.execute()
    except Exception:
        # Логирование запросов не должно ломать сам запрос
        pass


def _decode(raw_list):
    out = []
    for raw in raw_list or []:
        try:
            out.append(json.loads(raw))
        except (ValueError, TypeError):
            continue
    return out


def recent_entries(limit=200):
    """Последние запросы (новые первыми)."""
    try:
        from redis_client import redis_client
        return _decode(redis_client.lrange(RECENT_KEY, 0, max(1, int(limit)) - 1))
    except Exception:
        return []


def entries_by_ip(ip, limit=200):
    try:
        from redis_client import redis_client
        return _decode(redis_client.lrange(f'reqlog:ip:{ip}', 0, max(1, int(limit)) - 1))
    except Exception:
        return []


def entries_by_user(user_id, limit=200):
    try:
        from redis_client import redis_client
        return _decode(redis_client.lrange(f'reqlog:user:{int(user_id)}',
                                           0, max(1, int(limit)) - 1))
    except Exception:
        return []


def entry_by_id(request_id):
    try:
        from redis_client import redis_client
        raw = redis_client.get(f'reqlog:entry:{request_id}')
        return json.loads(raw) if raw else None
    except Exception:
        return None


def ip_account_links(limit=5000, min_accounts=2):
    """Связки: один IP — несколько авторизованных аккаунтов.

    Это «подсветка» для админки: несколько аккаунтов с одного IP — повод
    проверить, не создавает ли пользователь мультиаккаунты для
    досрочного выполнения заданий.
    """
    entries = recent_entries(limit)
    ip_users = {}
    for e in entries:
        if not e.get('uid'):
            continue
        ip_users.setdefault(e.get('ip') or '-', set()).add(e['uid'])

    links = [
        {'ip': ip, 'user_ids': sorted(uids), 'accounts': len(uids)}
        for ip, uids in ip_users.items()
        if len(uids) >= min_accounts
    ]
    links.sort(key=lambda x: -x['accounts'])
    return links
