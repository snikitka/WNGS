# -*- coding: utf-8 -*-
"""Проверка синтаксиса Jinja2 у изменённых шаблонов (без выполнения)."""
import sys

from jinja2 import Environment, FileSystemLoader

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

env = Environment(loader=FileSystemLoader('templates'))
files = [
    'task1_description.html',
    'task2_description.html',
    'task3_description.html',
    'task4_description.html',
    'second_anketa.html',
    'third_anketa.html',
    'fourth_anketa.html',
    'volunteer_school.html',
    'index.html',
    'profile_new.html',
    'base.html',
    'admin/user_detail.html',
    'admin/base_admin.html',
    'admin/requests.html',
    'admin/request_detail.html',
    'errors/500.html',
]

failed = 0
for f in files:
    try:
        env.get_template(f)
        print(f'[OK ] {f}')
    except Exception as e:
        failed += 1
        print(f'[ERR] {f}: {e}')

print(f'Итого: {len(files) - failed}/{len(files)} OK')
sys.exit(1 if failed else 0)
