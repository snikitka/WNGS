# -*- coding: utf-8 -*-
"""Отладка регистрации: печатает ошибки формы из ответа POST /register."""
import re
import sys
import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8096'

s = requests.Session()
r = s.get(BASE + '/register', timeout=30)
m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text)
if 'session' in [c.name for c in s.cookies]:
    found = [(c.domain, c.path, c.value) for c in list(s.cookies) if c.name == 'session']
    for domain, path, _ in found:
        try:
            s.cookies.clear(domain, path, 'session')
        except KeyError:
            pass
    s.cookies.set('session', found[-1][2])

# первое значение <option> в select города
mcity = re.search(r'<select[^>]*name="city"[^>]*>.*?<option value="([^"]+)"',
                  r.text, re.S)
city = mcity.group(1) if mcity else 'МИНСК'
print('city =', repr(city))

r2 = s.post(BASE + '/register', data={
    'csrf_token': m.group(1),
    'username': 'smoketest_prod',
    'email': 'smoketest_prod@wngs.local',
    'password': 'Smoketest123',
    'confirm_password': 'Smoketest123',
    'first_name': 'Смоук',
    'last_name': 'Тест',
    'city': city,
    'privacy_policy': 'y',
    'submit': 'Зарегистрироваться',
}, timeout=30, allow_redirects=False)
print('POST /register:', r2.status_code, r2.headers.get('Location', ''))

# ошибки формы
errs = re.findall(r'class="[^"]*text-red[^"]*"[^>]*>([^<]{3,200})<', r2.text)
if not errs:
    errs = re.findall(r'<p[^>]*class="[^"]*text-red[^"]*"[^>]*>(.*?)</p>', r2.text, re.S)
print('ошибки:', errs[:10] if errs else 'нет (возможно, редирект или успех)')
if r2.status_code == 200:
    # покажем блоки с alert
    alerts = re.findall(r'<div[^>]*class="[^"]*(?:alert|error)[^"]*"[^>]*>(.*?)</div>',
                        r2.text, re.S | re.I)
    print('alerts:', [a.strip()[:200] for a in alerts[:5]])
    # и просто проверим, есть ли слово «уже»
    if 'уже' in r2.text:
        print('нахождение «уже» в теле есть — дубликат пользователя')
