# -*- coding: utf-8 -*-
"""Генерирует one-time токены анкет под root и печатает ссылки для просмотра."""
import re
import sys

import requests

BASE = 'https://control.wngs.by'

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

root_pass = 'Wngs-DkFkbnke_0k2znwCnQE'

s = requests.Session()
r = s.get(BASE + '/login', timeout=30)
csrf = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text).group(1)
s.post(BASE + '/login', data={'csrf_token': csrf, 'username': 'root',
                              'password': root_pass, 'remember': 'y'},
       timeout=30, allow_redirects=False)

# свежий токен CSRF для JSON-запросов (meta csrf-token на любой странице)
r = s.get(BASE + '/profile', timeout=30)
page_csrf = re.search(r'name="csrf-token" content="([^"]+)"', r.text).group(1)
H = {'X-CSRFToken': page_csrf, 'Content-Type': 'application/json'}

endpoints = [
    ('anketa1', '/api/generate-anketa-token'),
    ('anketa2', '/api/generate-second-anketa-token'),
    ('anketa3', '/api/generate-third-anketa-token'),
    ('anketa4', '/api/generate-fourth-anketa-token'),
]
for name, ep in endpoints:
    resp = s.post(BASE + ep, json={}, headers=H, timeout=30)
    try:
        data = resp.json()
    except Exception:
        print(f'{name}: {resp.status_code} {resp.text[:200]}')
        continue
    print(f'{name}: {resp.status_code} {data.get("anketa_url") or data}')
