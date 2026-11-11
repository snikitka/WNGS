# -*- coding: utf-8 -*-
"""Быстрая загрузка одного файла на сервер: python upload_file.py <local> <remote>."""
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

local, remote = sys.argv[1], sys.argv[2]
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PWD, timeout=20)
try:
    sftp = c.open_sftp()
    sftp.put(local, remote)
    sftp.close()
    print(f'OK {local} -> {remote}')
finally:
    c.close()
