# -*- coding: utf-8 -*-
"""Удаляет тестовых пользователей csrf*/тестовых из БД прод-сервера."""
import sys

import paramiko

try:
    from deploy_secrets import HOST, USER, PWD
except ImportError:
    import os
    HOST = os.environ.get('WNGS_DEPLOY_HOST', '')
    USER = os.environ.get('WNGS_DEPLOY_USER', 'root')
    PWD = os.environ.get('WNGS_DEPLOY_PWD', '')

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

SQL = ("SELECT id, username, email FROM users WHERE username LIKE 'csrf%' "
       "OR email LIKE 'csrf%@test.by';")

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PWD, timeout=20)
try:
    _, out, err = c.exec_command(
        "cd /var/www/wngs-app && .venv/bin/python - <<'PY'\n"
        "from app import app\n"
        "from models import db, User\n"
        "with app.app_context():\n"
        "    users = User.query.filter((User.username.like('csrf%')) | "
        "(User.email.like('csrf%@test.by'))).all()\n"
        "    print('найдено:', len(users))\n"
        "    for u in users:\n"
        "        print(' удаление', u.id, u.username)\n"
        "        db.session.delete(u)\n"
        "    db.session.commit()\n"
        "PY", timeout=60)
    print(out.read().decode('utf-8', 'replace'))
    e = err.read().decode('utf-8', 'replace')
    if e.strip():
        print('stderr:', e[-2000:])
finally:
    c.close()
