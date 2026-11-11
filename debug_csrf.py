# -*- coding: utf-8 -*-
"""Точные тексты ошибок CSRF для /register при разных сценариях."""
import re
import sys
import time

import requests

BASE = 'https://control.wngs.by'

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

stamp = str(int(time.time()))
payload = {
    'first_name': 'Тест', 'last_name': 'Тестов',
    'username': f'csrf{stamp}', 'email': f'csrf{stamp}@test.by',
    'city': 'Минск', 'password': 'Testpass123', 'confirm_password': 'Testpass123',
    'privacy_policy': 'y', 'submit': 'Зарегистрироваться',
}


def show(label, resp):
    print(f'{label}: {resp.status_code} len={len(resp.content)}')
    if resp.status_code == 400:
        # достаём текст ошибки из HTML
        txt = re.sub(r'<[^>]+>', ' ', resp.text)
        txt = re.sub(r'\s+', ' ', txt).strip()
        print('   текст:', txt[:300])


# 1) токен есть, но куки csrf_token нет (кука потеряна/удалена)
s = requests.Session()
r = s.get(BASE + '/register', timeout=30)
csrf = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text).group(1)
data = dict(payload, csrf_token=csrf)

r1 = requests.post(BASE + '/register', data=data, timeout=30, allow_redirects=False)
show('POST без куки csrf_token', r1)

# 2) кука есть, но токен в форме устаревший (другой сессии)
s2 = requests.Session()
s2.get(BASE + '/register', timeout=30)          # кука от сессии 2
r2 = s2.post(BASE + '/register', data=data, timeout=30, allow_redirects=False)
show('POST: токен из чужой сессии', r2)

# 3) токен из формы, куки вообще не отправляем (отдельные запросы)
r3 = requests.post(BASE + '/register', data=data, timeout=30, allow_redirects=False)
show('POST: токен+кука из s, но это 2-й запрос', r3)

# 4) нормальный сценарий
s3 = requests.Session()
r = s3.get(BASE + '/register', timeout=30)
csrf = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text).group(1)
r4 = s3.post(BASE + '/register', data=dict(payload, csrf_token=csrf),
             timeout=30, allow_redirects=False)
show('POST нормальный (та же сессия)', r4)

if r4.status_code in (302, 303):
    loc = r4.headers.get('Location', '')
    print('  ->', loc)
    # удаляем тестового юзера из БД
    if '/verify-email/' in loc:
        uid = loc.rsplit('/', 1)[-1]
        print('  (юзер id=%s — чищу позже)' % uid)
