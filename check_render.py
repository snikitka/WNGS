# -*- coding: utf-8 -*-
"""Временный скрипт: проверка рендера ключевых шаблонов в контексте приложения.

Запускается на сервере: .venv/bin/python check_render.py (потом удаляется).
"""
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from app import app  # noqa: E402

DATES = {
    'one_start': '01.01.2026', 'one_stop': '31.01.2026',
    'two_start': '01.02.2026', 'two_stop': '28.02.2026',
    'three_start': '01.03.2026', 'three_stop': '31.03.2026',
    'four_start': '01.04.2026', 'four_stop': '30.04.2026',
    'five_start': '01.05.2026', 'five_stop': '31.05.2026',
}
BLOCKS = {f'block{i}': True for i in range(1, 6)}


class _AnonUser:
    """Заглушка анонимного пользователя (flask_login не инжектит current_user
    в test_request_context без обработки запроса)."""
    is_authenticated = False
    is_anonymous = True
    role = None

    def __getattr__(self, name):
        return None


CASES = [
    ('task1_description.html', {'anketa_dates': DATES}),
    ('task2_description.html', {'anketa_dates': DATES, 'is_completed': False}),
    ('task3_description.html', {'anketa_dates': DATES, 'is_completed': False}),
    ('task4_description.html', {'anketa_dates': DATES, 'is_completed': False}),
    ('volunteer_school.html', {'block_status': BLOCKS, 'anketa_dates': DATES,
                               'first_stage_passed': False}),
    ('second_anketa.html', {'token': 'rendercheck'}),
    ('third_anketa.html', {'token': 'rendercheck'}),
    ('fourth_anketa.html', {'token': 'rendercheck'}),
]

failed = 0
with app.test_request_context('/'):
    for name, ctx in CASES:
        try:
            html = app.jinja_env.get_template(name).render(
                current_user=_AnonUser(), **ctx)
            print(f'[OK ] {name} — {len(html)} символов')
        except Exception as e:
            failed += 1
            print(f'[ERR] {name}: {type(e).__name__}: {e}')

print(f'Итого: {len(CASES) - failed}/{len(CASES)} OK')
sys.exit(1 if failed else 0)
