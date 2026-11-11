# -*- coding: utf-8 -*-
"""Универсальный выполнитель команд на сервере: python remote_sh.py <команда>"""
import sys
import paramiko

# SSH-секреты — в deploy_secrets.py (не коммитится) или env-переменных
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

cmd = ' '.join(sys.argv[1:])
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PWD, timeout=20)
try:
    _, out, err = c.exec_command(cmd, timeout=300)
    o = out.read().decode('utf-8', 'replace')
    e = err.read().decode('utf-8', 'replace')
    rc = out.channel.recv_exit_status()
finally:
    c.close()
if o.strip():
    print(o.rstrip())
if e.strip():
    print('STDERR:', e.rstrip()[:4000])
print(f'[exit {rc}]')
