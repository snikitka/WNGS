# -*- coding: utf-8 -*-
"""Запуск временного инстанса wngs-smoke как systemd-юнита (порт 8096)
и прогон смоук-теста. Использование: python run_smoke.py [start|stop|test|all]"""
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

UNIT = '''[Unit]
Description=WNGS smoke test instance (8096)
After=network.target redis-server.service mariadb.service

[Service]
Type=simple
User=wngs
Group=wngs
WorkingDirectory=/var/www/wngs-app
Environment=SESSION_COOKIE_SECURE=False
ExecStart=/var/www/wngs-app/.venv/bin/gunicorn --bind 127.0.0.1:8096 --workers 1 --threads 4 --timeout 60 app:app
Restart=on-failure

[Install]
WantedBy=multi-user.target
'''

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


def sh(cmd, timeout=600, quiet=False):
    c = connect()
    try:
        _, out, err = c.exec_command(cmd, timeout=timeout)
        o = out.read().decode('utf-8', 'replace')
        e = err.read().decode('utf-8', 'replace')
        rc = out.channel.recv_exit_status()
    finally:
        c.close()
    if not quiet:
        if o.strip():
            print(o.rstrip())
        if e.strip():
            print('STDERR:', e.rstrip()[:3000])
    return rc, o, e


def upload(local, remote):
    c = connect()
    try:
        sftp = c.open_sftp()
        sftp.put(f'{LOCAL}/{local}', remote)
        sftp.close()
    finally:
        c.close()


def write_remote(path, content):
    c = connect()
    try:
        sftp = c.open_sftp()
        with sftp.open(path, 'wb') as f:
            f.write(content.encode('utf-8'))
        sftp.close()
    finally:
        c.close()


def start():
    print('== стоп старого временного инстанса (если был) ==')
    sh('systemctl stop wngs-smoke 2>/dev/null || true; '
       'pkill -f "[g]unicorn.*8096" || true; '
       'for i in $(seq 1 30); do ss -tln | grep -q ":8096 " || break; sleep 1; done; '
       'rm -f /tmp/wngs_smoke.pid; '
       'ss -tln | grep ":8096 " || echo "8096 свободен"', quiet=True)

    print('== установка юнита wngs-smoke ==')
    write_remote('/etc/systemd/system/wngs-smoke.service', UNIT)
    sh('systemctl daemon-reload && systemctl enable --now wngs-smoke', quiet=True)

    print('== ожидание готовности :8096 ==')
    for i in range(30):
        rc, out, _ = sh('curl -s -m 3 http://127.0.0.1:8096/health || true', quiet=True)
        if 'ok' in out:
            print(f'готов через {i + 1} попыток:', out.strip())
            return True
        time.sleep(2)
    print('! инстанс не поднялся — лог:')
    sh('journalctl -u wngs-smoke -n 30 --no-pager')
    return False


def stop():
    sh('systemctl disable --now wngs-smoke 2>/dev/null || true; '
       'pkill -f "[g]unicorn.*8096" || true; sleep 1; '
       'ss -tln | grep ":8096 " || echo "8096 остановлен"')


def test():
    print('== SMOKE ==')
    rc, _, _ = sh(f'cd {APP} && .venv/bin/python smoke_prod.py http://127.0.0.1:8096',
                  timeout=300, quiet=True)
    # печатаем результат (sh вернул rc без печати при quiet) — повторяем с выводом
    return rc


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if mode in ('start', 'all'):
        upload('smoke_prod.py', f'{APP}/smoke_prod.py')
        if not start():
            raise SystemExit(1)
    if mode in ('test', 'all'):
        rc, out, err = sh(f'cd {APP} && .venv/bin/python smoke_prod.py '
                          f'http://127.0.0.1:8096', timeout=300)
        smoke_rc = rc
    else:
        smoke_rc = 0
    if mode in ('stop', 'all'):
        stop()
    if smoke_rc:
        raise SystemExit(smoke_rc)


if __name__ == '__main__':
    main()
