# -*- coding: utf-8 -*-
"""Проверка доступности заданий/анкет на проде через https (логин root)."""
import re
import sys

import requests

BASE = 'https://control.wngs.by'

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# пароль root из файла на сервере
root_pass = None
with open('/root/wngs_root_credentials.txt', encoding='utf-8') as fh:
    for line in fh:
        if line.startswith('Пароль:'):
            root_pass = line.split(':', 1)[1].strip()

s = requests.Session()
r = s.get(BASE + '/login', timeout=30, allow_redirects=True)
m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text)
if not m:
    print(f'GET /login: {r.status_code} url={r.url} len={len(r.text)}')
    print('title:', re.search(r'<title>(.*?)</title>', r.text, re.S))
    print(r.text[:500])
    raise SystemExit(1)
r = s.post(BASE + '/login', data={
    'csrf_token': m.group(1), 'username': 'root',
    'password': root_pass, 'submit': 'Войти',
}, timeout=30, allow_redirects=False)
print(f'login: {r.status_code} -> {r.headers.get("Location", "")}')

for path in ('/profile', '/task/1', '/task/2', '/task/3', '/task/4', '/task5',
             '/anketa', '/volunteer-school', '/songs', '/gallery', '/about'):
    try:
        resp = s.get(BASE + path, timeout=30, allow_redirects=False)
        loc = resp.headers.get('Location', '')
        note = ''
        if resp.status_code == 200 and 'flash' not in path:
            # ищем предупреждения из flash в HTML
            for marker in ('необходимо выполнить', 'истек', 'не открыт',
                           'уже пройден', 'недоступно'):
                if marker in resp.text.lower():
                    note = f' [flash: {marker}]'
                    break
        print(f'{path:20s} -> {resp.status_code}{(" " + loc) if loc else ""}{note}')
    except Exception as exc:  # noqa: BLE001
        print(f'{path:20s} -> ERR {exc}')

# флаги выполнения анкет у root
import pymysql
from config import Config
conn = pymysql.connect(host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
                       user=Config.MYSQL_USER, password=Config.MYSQL_PASSWORD,
                       database=Config.MYSQL_DB, charset='utf8mb4')
with conn.cursor() as cur:
    cur.execute(
        "SELECT id, username, anketa_completed, second_anketa_completed, "
        "third_anketa_completed, fourth_anketa_completed, test_completed, "
        "is_email_verified, is_active FROM users ORDER BY id")
    print('\nid  user            ank1 ank2 ank3 ank4 test verified active')
    for row in cur.fetchall():
        print('  '.join(str(x) for x in row))
conn.close()
