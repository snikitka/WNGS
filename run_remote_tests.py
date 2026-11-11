# -*- coding: utf-8 -*-
"""Загружает тесты на сервер, гоняет смоук (временный инстанс :8096)
и нагрузочный тест на боевом :8095."""
import sys
import time

import paramiko

# SSH-секреты — в deploy_secrets.py (не коммитится) или env-переменных
try:
    from deploy_secrets import HOST, USER, PWD
except ImportError:
    import os
    HOST = os.environ.get('WNGS_DEPLOY_HOST', '')
    USER = os.environ.get('WNGS_DEPLOY_USER', 'root')
    PWD = os.environ.get('WNGS_DEPLOY_PWD', '')
APP = '/var/www/wngs-app'
LOCAL = __file__.rsplit('\\', 1)[0].rsplit('/', 1)[0]

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass


def connect():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PWD, timeout=20)
    return c


def sh(cmd, timeout=600):
    c = connect()
    try:
        _, out, err = c.exec_command(cmd, timeout=timeout)
        o = out.read().decode('utf-8', 'replace')
        e = err.read().decode('utf-8', 'replace')
        rc = out.channel.recv_exit_status()
    finally:
        c.close()
    if o.strip():
        print(o.rstrip())
    if e.strip():
        print('STDERR:', e.rstrip()[:3000])
    return rc


def upload(local, remote):
    c = connect()
    try:
        sftp = c.open_sftp()
        sftp.put(f'{LOCAL}/{local}', remote)
        sftp.close()
        print(f'uploaded {local}')
    finally:
        c.close()


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'

    upload('smoke_prod.py', f'{APP}/smoke_prod.py')
    upload('loadtest.py', f'{APP}/loadtest.py')

    if mode in ('all', 'smoke'):
        print('\n=== запуск временного инстанса :8096 (SESSION_COOKIE_SECURE=False) ===')
        sh(f'pkill -f "gunicorn.*8096" || true; '
           f'for i in $(seq 1 30); do ss -tln | grep -q ":8096 " || break; sleep 1; done; '
           f'rm -f /tmp/wngs_smoke.pid; ss -tln | grep ":8096 " || echo "8096 свободен"')
        sh(f'cd {APP} && SESSION_COOKIE_SECURE=False nohup .venv/bin/gunicorn '
           f'--bind 127.0.0.1:8096 --workers 1 --threads 4 --timeout 60 '
           f'--pid /tmp/wngs_smoke.pid app:app < /dev/null > /tmp/wngs_smoke.log 2>&1 & '
           f'sleep 8; curl -s -m 5 http://127.0.0.1:8096/health; echo')

        print('\n=== SMOKE ===')
        rc_smoke = sh(f'cd {APP} && .venv/bin/python smoke_prod.py http://127.0.0.1:8096',
                      timeout=300)

        print('\n=== остановка временного инстанса ===')
        sh(f'if [ -f /tmp/wngs_smoke.pid ]; then kill $(cat /tmp/wngs_smoke.pid) 2>/dev/null; '
           f'rm -f /tmp/wngs_smoke.pid; fi; pkill -f "gunicorn.*8096" || true; '
           f'for i in $(seq 1 30); do ss -tln | grep -q ":8096 " || break; sleep 1; done; '
           f'curl -s -m 3 http://127.0.0.1:8096/health || echo "8096 остановлен"')
    else:
        rc_smoke = 0

    if mode in ('all', 'load'):
        print('\n=== LOAD TEST на боевом :8095 (40×25=1000 запросов) ===')
        sh('uptime; free -m | head -2', timeout=60)
        rc_load = sh(f'cd {APP} && .venv/bin/python loadtest.py http://127.0.0.1:8095 40 25',
                     timeout=900)
        sh('uptime; free -m | head -2; redis-cli dbsize; '
           'systemctl is-active wngs-app wngs-worker', timeout=60)
    else:
        rc_load = 0

    print(f'\nКоды: smoke={rc_smoke}, load={rc_load}')
    if rc_smoke or rc_load:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
