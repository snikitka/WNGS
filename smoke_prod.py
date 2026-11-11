# -*- coding: utf-8 -*-
"""Смоук-тест прода WNGS: логин root, админка, MySQL-страницы, регистрация, Redis.

Запускать на сервере:
    .venv/bin/python smoke_prod.py [base_url]
по умолчанию http://127.0.0.1:8096 (временный инстанс с
SESSION_COOKIE_SECURE=False — тестовые куки работают по http).
"""
import json
import re
import sys
import time

import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8096'
ROOT_PASSWORD_FILE = '/root/wngs_root_credentials.txt'
RESULTS = []


def check(name, ok, extra=''):
    RESULTS.append((name, ok, extra))
    print(f"[{'OK ' if ok else 'FAIL'}] {name}{(' — ' + str(extra)) if extra else ''}")


def force_session_cookie(session):
    """Пересохраняет сессионную куку без флага Secure (см. get_csrf)."""
    found = [(c.domain, c.path, c.value) for c in list(session.cookies)
             if c.name == 'session']
    if not found:
        return
    for domain, path, _ in found:
        try:
            session.cookies.clear(domain, path, 'session')
        except KeyError:
            pass
    session.cookies.set('session', found[-1][2])


def get_csrf(session, path):
    """GET страницы: возвращает (status, csrf_token).

    Сессионная кука ставится с флагом Secure (session_security всегда
    включает SESSION_COOKIE_SECURE=True), поэтому по http её нужно
    пересохранить в джарнике без флага — иначе CSRF-валидация падает.
    """
    r = session.get(BASE + path, timeout=30)
    m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text)
    force_session_cookie(session)
    return r.status_code, (m.group(1) if m else None)


def main():
    # пароль root из файла, который создал prod_init
    root_pass = None
    try:
        with open(ROOT_PASSWORD_FILE, encoding='utf-8') as f:
            for line in f:
                if line.startswith('Пароль:'):
                    root_pass = line.split(':', 1)[1].strip()
    except Exception:
        pass
    if not root_pass:
        print('Не найден пароль root — запустите prod_init.py сначала')
        raise SystemExit(2)

    s = requests.Session()

    # 1. публичные страницы
    for path in ('/', '/login', '/register', '/news', '/help'):
        try:
            code = s.get(BASE + path, timeout=30).status_code
        except Exception as e:
            code = f'ERR {e}'
        check(f'GET {path}', code == 200, code)

    # 2. health
    r = s.get(BASE + '/health', timeout=30)
    check('GET /health', r.status_code == 200 and r.json().get('status') == 'ok',
          r.text[:80])

    # 3. логин root
    code, csrf = get_csrf(s, '/login')
    check('GET /login (csrf)', code == 200 and csrf, f'csrf={bool(csrf)}')
    r = s.post(BASE + '/login', data={
        'csrf_token': csrf,
        'username': 'root',
        'password': root_pass,
        'submit': 'Войти',
    }, timeout=30, allow_redirects=False)
    ok = r.status_code in (302, 303)
    check('POST /login root', ok, f'{r.status_code} -> {r.headers.get("Location", "")}')
    # после логина сервер может выдать новую сессионную куку — пробрасываем снова
    force_session_cookie(s)

    # 4. профиль и админка (MySQL + Redis-сессия)
    r = s.get(BASE + '/profile', timeout=30, allow_redirects=False)
    check('GET /profile (сессия)', r.status_code == 200,
          f'{r.status_code} {r.headers.get("Location", "")}')
    for path in ('/admin', '/admin/anketas', '/admin/anketa/4', '/admin/users'):
        try:
            code = s.get(BASE + path, timeout=30, allow_redirects=False).status_code
        except Exception as e:
            code = f'ERR {e}'
        check(f'GET {path} (root)', code == 200, code)

    # 5. данные дампа видны
    r = s.get(BASE + '/news', timeout=30)
    check('GET /news содержит новости', r.status_code == 200 and 'news' in r.text.lower(),
          r.status_code)

    # 6. публичный API
    r = s.get(BASE + '/api/status/system-info', timeout=30)
    ok = r.status_code == 200
    try:
        ok = ok and isinstance(r.json(), (dict, list))
    except Exception:
        ok = False
    check('GET /api/status/system-info', ok, r.status_code)

    # 7. регистрация тестового пользователя (проверка INSERT в MySQL).
    #    Отдельная анонимная сессия: под авторизованным root /register
    #    редиректит в профиль и CSRF-токена в форме нет.
    #    Email — с обычным доменом (.local отвергает валидатор flask-wtf).
    #    Имя уникальное, чтобы повторные прогоны не упирались в дубликат.
    anon = requests.Session()
    suffix = str(int(time.time()))[-7:]
    uname = f'smoketest{suffix}'
    email = f'smoketest{suffix}@example.com'
    code, csrf = get_csrf(anon, '/register')
    # первое значение <option> в select города
    m = re.search(r'<select[^>]*name="city"[^>]*>.*?<option value="([^"]+)"',
                  anon.get(BASE + '/register', timeout=30).text, re.S)
    city = m.group(1) if m else 'Минск'
    r = anon.post(BASE + '/register', data={
        'csrf_token': csrf,
        'username': uname,
        'email': email,
        'password': 'Smoketest123',
        'confirm_password': 'Smoketest123',
        'first_name': 'Смоук',
        'last_name': 'Тест',
        'city': city,
        'privacy_policy': 'y',
        'submit': 'Зарегистрироваться',
    }, timeout=30, allow_redirects=False)
    check('POST /register (INSERT users)', r.status_code in (302, 303),
          f'{r.status_code} {uname} -> {r.headers.get("Location", "")}')

    # очистка тестового пользователя из БД
    try:
        import pymysql
        from config import Config
        conn = pymysql.connect(host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
                               user=Config.MYSQL_USER, password=Config.MYSQL_PASSWORD,
                               database=Config.MYSQL_DB, charset='utf8mb4')
        with conn.cursor() as cur:
            cur.execute('DELETE FROM users WHERE username=%s', (uname,))
            conn.commit()
            deleted = cur.rowcount
        conn.close()
        check('очистка smoketest_prod из БД', deleted == 1, f'удалено: {deleted}')
    except Exception as e:
        check('очистка smoketest_prod из БД', False, e)

    # 8. проверка Redis: сессии/кэш
    try:
        import redis
        rc = redis.from_url('redis://127.0.0.1:6379/0', decode_responses=True)
        info = rc.info('keyspace')
        dbsize = rc.dbsize()
        sample = [k for k in (rc.scan_iter(match='*', count=200))][:8]
        check('Redis: есть ключи', dbsize > 0, f'dbsize={dbsize}, db0={info.get("db0")}, примеры: {sample}')
    except Exception as e:
        check('Redis: есть ключи', False, e)

    # итог
    fails = [r for r in RESULTS if not r[1]]
    print('\n' + '=' * 50)
    print(f'ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} проверок OK')
    if fails:
        print('Провалены:')
        for name, _, extra in fails:
            print(f'  - {name}: {extra}')
        raise SystemExit(1)
    print('Все проверки пройдены.')


if __name__ == '__main__':
    main()
