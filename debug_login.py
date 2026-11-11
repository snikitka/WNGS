# -*- coding: utf-8 -*-
"""Отладка CSRF на логине: печатает куки, токен и тело ответа POST."""
import re
import sys
import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8096'

s = requests.Session()
r = s.get(BASE + '/login', timeout=30)
print('GET /login:', r.status_code)
print('Set-Cookie:', r.headers.get('Set-Cookie', '<нет>')[:300])
print('Куки в джарнике:', dict(s.cookies))
m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text)
if not m:
    m = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', r.text)
print('csrf в форме:', (m.group(1)[:60] + '...') if m else 'НЕ НАЙДЕН')
print('input csrf строка:', re.search(r'<input[^>]*csrf_token[^>]*>', r.text))

if m:
    # пароль берём из файла, который создал prod_init
    root_pass = None
    try:
        with open('/root/wngs_root_credentials.txt', encoding='utf-8') as f:
            for line in f:
                if line.startswith('Пароль:'):
                    root_pass = line.split(':', 1)[1].strip()
    except Exception:
        pass
    r2 = s.post(BASE + '/login', data={
        'csrf_token': m.group(1),
        'username': 'root',
        'password': root_pass,
        'submit': 'Войти',
    }, timeout=30, allow_redirects=False)
    print('POST /login:', r2.status_code, r2.headers.get('Location', ''))
    print('тело:', r2.text[:600].replace('\n', ' '))
    print('Set-Cookie:', r2.headers.get('Set-Cookie', '<нет>')[:300])
