# -*- coding: utf-8 -*-
"""Заменяет мёртвый внешний S3 (storage-623.s3hoster.by) на локальную статику.

Префиксы бэкапа:
    index/  -> /static/s3/index/
    ludi/   -> /static/s3/ludi/
    music/  -> /static/s3/music/   (симлинк на ludi/music)
    wngs/   -> /static/s3/wngs/    (симлинк на ludi)
"""
import io
import os
import sys

OLD = '/static/s3/'
NEW = '/static/s3/'

ROOTS = [
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates'),
    os.path.dirname(os.path.abspath(__file__)),
]
EXTS = ('.html', '.py')

changed = 0
scanned = 0
for root in ROOTS:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in
                       ('.venv', 'node_modules', '.git', '__pycache__', 'NOTPROJECT')]
        for name in filenames:
            if not name.endswith(EXTS):
                continue
            path = os.path.join(dirpath, name)
            # во втором корне берём только *.py верхнего уровня
            if dirpath == ROOTS[1] and not name.endswith('.py'):
                continue
            try:
                with io.open(path, encoding='utf-8') as fh:
                    text = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            scanned += 1
            if OLD not in text:
                continue
            new_text = text.replace(OLD, NEW)
            with io.open(path, 'w', encoding='utf-8', newline='') as fh:
                fh.write(new_text)
            changed += 1
            print(f'  changed: {os.path.relpath(path, ROOTS[1])}')

print(f'Просмотрено файлов: {scanned}, изменено: {changed}')
if changed == 0:
    print('! ничего не найдено — возможно, уже заменено')
    sys.exit(0)
