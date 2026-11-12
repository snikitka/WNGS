# -*- coding: utf-8 -*-
"""Сверяет восстановленный profile_new.html с эталоном из git (1808cfb)."""
import io
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

a_path = os.path.join('templates', 'profile_new.html')
b_path = os.path.join(os.environ.get('TEMP', '.'), 'profile_ref.html')

a = io.open(a_path, encoding='utf-8', newline='').read()
b = io.open(b_path, encoding='utf-8', newline='').read()

print('len a =', len(a), ' len b =', len(b))
print('CRLF a =', a.count('\r\n'), ' CRLF b =', b.count('\r\n'))
print('совпадает (без учёта переводов строк):',
      a.replace('\r\n', '\n').replace('\r', '\n') == b.replace('\r\n', '\n').replace('\r', '\n'))
