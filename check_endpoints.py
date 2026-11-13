# -*- coding: utf-8 -*-
"""Проверка: имена endpoint-функций (@app.route -> def name) уникальны в сумме app.py + services."""
import io
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

FILES = ['app.py', 'services/profile/routes.py', 'services/anketas/routes.py',
         'services/auth/routes.py']

pairs = []  # (path, route, funcname)
pat = re.compile(r"""@app\.route\(\s*(['"])(.+?)\1[^)]*\)\s*(?:@[^\n]*\s*)*def\s+(\w+)\s*\(""", re.S)

for f in FILES:
    with io.open(f, encoding='utf-8') as fh:
        text = fh.read()
    for m in pat.finditer(text):
        pairs.append((f, m.group(2), m.group(3)))

# дубли по (route, func) — ок; дубли по route с разными func — проблема (двухзначный URL)
from collections import defaultdict
by_route = defaultdict(set)
by_func = defaultdict(set)
for f, r, fn in pairs:
    by_route[r].add(fn)
    by_func[fn].add((f, r))

bad = False
for r, fns in sorted(by_route.items()):
    if len(fns) > 1:
        print(f'DUP ROUTE {r}: {sorted(fns)}')
        bad = True
for fn, loc in sorted(by_func.items()):
    if len(loc) > 1:
        print(f'DUP FUNC {fn}: {sorted(loc)}')
        bad = True
print(f'total: {len(pairs)} route-def pairs')
print('FAIL' if bad else 'OK: endpoint-имена уникальны')
