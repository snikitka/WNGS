# -*- coding: utf-8 -*-
"""Деплой WNGS (Flask) на продакшен-сервер 201.58.181.127.

Использование:
    .venv\\Scripts\\python.exe deploy_wngs.py          # все этапы по порядку
    .venv\\Scripts\\python.exe deploy_wngs.py infra    # только один этап
    .venv\\Scripts\\python.exe deploy_wngs.py files
    .venv\\Scripts\\python.exe deploy_wngs.py venv
    .venv\\Scripts\\python.exe deploy_wngs.py db
    .venv\\Scripts\\python.exe deploy_wngs.py services
    .venv\\Scripts\\python.exe deploy_wngs.py status   # проверка без изменений

Этапы:
  infra   — Redis, MariaDB (БД/пользователь), системный пользователь wngs
  files   — раскладка кода в /var/www/wngs-app (+ .env)
  venv    — виртуальное окружение и зависимости
  db      — prod_init.py: схема, импорт данных дампа, root-аккаунт
  services— systemd-юниты wngs-app (gunicorn 127.0.0.1:8095) и wngs-worker

Чужой Django-проект на 8090 (/home/www/wngs.by) НЕ трогаем.
"""
import os
import sys
import tarfile
import time

import paramiko

# SSH/БД-секреты — в deploy_secrets.py (не коммитится) или env-переменных
try:
    from deploy_secrets import HOST, USER, PWD, DB_PASSWORD
except ImportError:
    import os
    HOST = os.environ.get('WNGS_DEPLOY_HOST', '')
    USER = os.environ.get('WNGS_DEPLOY_USER', 'root')
    PWD = os.environ.get('WNGS_DEPLOY_PWD', '')
    DB_PASSWORD = os.environ.get('WNGS_DEPLOY_DB_PWD', PWD)
APP_DIR = '/var/www/wngs-app'
LOCAL_DIR = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.join(LOCAL_DIR, 'deploy_pack.tar.gz')

# Windows-консоль: не падаем на кириллице/эмодзи в выводе
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

EXCLUDE_DIRS = {
    '.venv', 'node_modules', '.git', 'instance', '__pycache__',
    'NOTPROJECT', '.idea', '.vscode', 'flask_session', '.pytest_cache',
}
EXCLUDE_FILES = {'.env', 'deploy_pack.tar.gz'}
EXCLUDE_PREFIX = (
    'ssh_recon', 'check_', 'debug_', 'count_', 'deploy_',
    'make_', 'upload_', 'remote_', 'bnteamby_wings',
    # тестовые скрипты — гоняются на сервере отдельно, не в архиве
    'smoke_', 'run_smoke', 'run_remote', 'loadtest', 'fix_',
)
EXCLUDE_SUFFIX = ('.pyc', '.pyo', '.log')


def connect(timeout=20):
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PWD, timeout=timeout)
    return c


def sh(cmd, timeout=300, quiet=False):
    """Выполняет команду на сервере, возвращает (stdout, stderr, exit_code)."""
    c = connect()
    try:
        stdin, stdout, stderr = c.exec_command(cmd, timeout=timeout)
        out = stdout.read().decode('utf-8', 'replace')
        err = stderr.read().decode('utf-8', 'replace')
        rc = stdout.channel.recv_exit_status()
    finally:
        c.close()
    if not quiet:
        if out.strip():
            print(out.rstrip())
        if err.strip():
            print('STDERR:', err.rstrip()[:2000])
    return out, err, rc


def sh_ok(cmd, timeout=300):
    """Команда должна завершиться с кодом 0, иначе — печать ошибки."""
    out, err, rc = sh(cmd, timeout=timeout, quiet=True)
    if out.strip():
        print(out.rstrip())
    if err.strip():
        print('STDERR:', err.rstrip()[:3000])
    if rc != 0:
        raise RuntimeError(f'Команда завершилась с кодом {rc}: {cmd[:160]}')
    return out, err


# --------------------------------------------------------------------------- #
#  Этап 1: инфраструктура
# --------------------------------------------------------------------------- #
def stage_infra():
    print('== ЭТАП infra: Redis, MariaDB, пользователь wngs ==')

    # Redis (сессии, кэш, rate-limit, очередь rq)
    out, _, _ = sh('command -v redis-server || true', quiet=True)
    if 'redis-server' in out:
        print('= Redis уже установлен')
    else:
        print('= установка Redis...')
        sh_ok('export DEBIAN_FRONTEND=noninteractive; '
              'apt-get update -qq && apt-get install -y -qq redis-server', timeout=900)

    # AOF-персистентность: сессии и задачи rq переживают перезагрузку
    sh_ok("grep -q '^appendonly yes' /etc/redis/redis.conf || "
          "echo 'appendonly yes' >> /etc/redis/redis.conf")
    sh_ok('systemctl enable --now redis-server && systemctl restart redis-server')
    out, _, _ = sh('systemctl is-active redis-server', quiet=True)
    print('= redis-server:', out.strip())

    # MariaDB: база и пользователь приложения
    print('= создание БД bnteamby_wings и пользователя...')
    sh_ok(
        "mysql -uroot -e \""
        "CREATE DATABASE IF NOT EXISTS bnteamby_wings "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci; "
        f"CREATE USER IF NOT EXISTS 'bnteamby_wings_host'@'%' IDENTIFIED BY '{DB_PASSWORD}'; "
        f"CREATE USER IF NOT EXISTS 'bnteamby_wings_host'@'localhost' IDENTIFIED BY '{DB_PASSWORD}'; "
        "GRANT ALL PRIVILEGES ON bnteamby_wings.* TO 'bnteamby_wings_host'@'%'; "
        "GRANT ALL PRIVILEGES ON bnteamby_wings.* TO 'bnteamby_wings_host'@'localhost'; "
        "FLUSH PRIVILEGES;\""
    )

    # Лимит соединений: several gunicorn-воркеры × пулы + rq-воркер
    sh_ok("mysql -uroot -e \"SET GLOBAL max_connections=300;\"")
    sh_ok("printf '[mysqld]\\nmax_connections=300\\n' > /etc/mysql/mariadb.conf.d/99-wngs.cnf")

    # Системный пользователь приложения
    sh_ok(f"id -u wngs >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin wngs")
    print('= пользователь wngs готов')

    # Сертификаты для примера nginx
    out, _, _ = sh('ls -1 /etc/ssl/beadmin/wngs.by/ 2>/dev/null || true', quiet=True)
    print('= сертификаты:', out.strip() or 'не найдены')


# --------------------------------------------------------------------------- #
#  Этап 2: файлы
# --------------------------------------------------------------------------- #
def _tar_filter(tarinfo):
    name = tarinfo.name
    parts = name.split('/')
    if any(p in EXCLUDE_DIRS for p in parts):
        return None
    base = parts[-1]
    if base in EXCLUDE_FILES or base.startswith(EXCLUDE_PREFIX) or base.endswith(EXCLUDE_SUFFIX):
        return None
    return tarinfo


def build_pack():
    """Собирает архив кода (без .venv/node_modules/.git/instance и т.п.)."""
    if os.path.exists(PACK):
        os.remove(PACK)
    count = 0
    with tarfile.open(PACK, 'w:gz') as tar:
        for entry in sorted(os.listdir(LOCAL_DIR)):
            if entry in ('.', '..'):
                continue
            tar.add(os.path.join(LOCAL_DIR, entry), arcname=entry, filter=_tar_filter)
            count += 1
    size = os.path.getsize(PACK)
    print(f'= архив: {PACK} ({size / 1024 / 1024:.1f} МБ, элементов: {count})')


def prod_env():
    """Генерирует .env для прода на основе локального."""
    with open(os.path.join(LOCAL_DIR, '.env'), encoding='utf-8') as f:
        lines = f.read().splitlines()
    mysql_uri = (f'mysql+pymysql://bnteamby_wings_host:{DB_PASSWORD}'
                 '@localhost:3306/bnteamby_wings')
    out_lines = []
    for line in lines:
        if line.startswith('DATABASE_URL='):
            out_lines.append('DATABASE_URL=' + mysql_uri)
        else:
            out_lines.append(line)
    # Дополнительные настройки прода (дубли в конце файла имеют приоритет
    # в python-dotenv)
    out_lines += [
        'SQLALCHEMY_DATABASE_URI=' + mysql_uri,
        'REDIS_URL=redis://127.0.0.1:6379/0',
        'SESSION_TYPE=redis',
        'CACHE_TYPE=redis',
        # пул БД на воркер: 4 gunicorn + 1 rq = 5 × (5+10) = 75 < max_connections
        'DB_POOL_SIZE=5',
        'DB_MAX_OVERFLOW=10',
    ]
    return ('\n'.join(out_lines) + '\n').encode('utf-8')


def stage_files():
    print('== ЭТАП files: раскладка кода ==')
    build_pack()

    print('= загрузка архива на сервер...')
    c = connect(timeout=30)
    try:
        sftp = c.open_sftp()
        t0 = time.time()
        last = [0]

        def cb(done, total):
            if done - last[0] > 20 * 1024 * 1024:
                last[0] = done
                print(f'   ... {done / 1024 / 1024:.0f}/{total / 1024 / 1024:.0f} МБ')

        sftp.put(PACK, '/tmp/wngs_deploy.tar.gz', callback=cb)
        sftp.close()
        print(f'= загружено за {time.time() - t0:.0f} с')
    finally:
        c.close()

    print('= распаковка...')
    sh_ok(f'mkdir -p {APP_DIR} && tar -xzf /tmp/wngs_deploy.tar.gz -C {APP_DIR} && '
          f'rm -f /tmp/wngs_deploy.tar.gz')
    sh_ok(f'mkdir -p {APP_DIR}/instance {APP_DIR}/static/avatars {APP_DIR}/logs')

    # .env (секреты) — отдельно, режим 600
    env_bytes = prod_env()
    c = connect()
    try:
        sftp = c.open_sftp()
        with sftp.open(f'{APP_DIR}/.env', 'wb') as f:
            f.write(env_bytes)
        sftp.chmod(f'{APP_DIR}/.env', 0o600)
        sftp.close()
    finally:
        c.close()
    print(f'= .env записан ({len(env_bytes)} байт, mode 600)')

    sh_ok(f'chown -R wngs:wngs {APP_DIR}')
    out, _, _ = sh(f'du -sh {APP_DIR}; find {APP_DIR} -type f | wc -l', quiet=True)
    print('= каталог приложения:', out.strip().replace('\n', ' | '))


# --------------------------------------------------------------------------- #
#  Этап 3: venv
# --------------------------------------------------------------------------- #
def stage_venv():
    print('== ЭТАП venv: Python 3.12 + зависимости ==')
    sh_ok(f'test -x {APP_DIR}/.venv/bin/python || python3.12 -m venv {APP_DIR}/.venv',
          timeout=300)
    print('= установка зависимостей (может занять 1-2 минуты)...')
    out, err, _ = sh(f'cd {APP_DIR} && .venv/bin/pip install -q --upgrade pip && '
                  f'.venv/bin/pip install -r requirements.txt 2>&1 | tail -30',
                  timeout=1200, quiet=True)
    if out.strip():
        print(out.rstrip())
    if err.strip():
        print('STDERR:', err.rstrip()[:3000])
    out, _, _ = sh(f'{APP_DIR}/.venv/bin/python -c "'
                "import flask, flask_session, rq, gunicorn, pymysql, redis; "
                "print('deps ok:', flask.__version__)\"", quiet=True)
    print(out.strip() or '! зависимости не проверены')


# --------------------------------------------------------------------------- #
#  Этап 4: БД
# --------------------------------------------------------------------------- #
def stage_db():
    print('== ЭТАП db: схема + импорт данных + root ==')
    out, err, _ = sh(f'cd {APP_DIR} && .venv/bin/python prod_init.py 2>&1', timeout=600,
                  quiet=True)
    print(out.rstrip())
    if err.strip():
        print('STDERR:', err.rstrip()[:3000])


# --------------------------------------------------------------------------- #
#  Этап 5: сервисы
# --------------------------------------------------------------------------- #
UNITS = {
    '/etc/systemd/system/wngs-app.service': f'''[Unit]
Description=WNGS Flask (gunicorn, 127.0.0.1:8095)
After=network.target redis-server.service mariadb.service mysql.service
Wants=redis-server.service

[Service]
Type=simple
User=wngs
Group=wngs
WorkingDirectory={APP_DIR}
ExecStart={APP_DIR}/.venv/bin/gunicorn --config gunicorn.conf.py app:app
Restart=always
RestartSec=5
TimeoutStopSec=30
MemoryMax=3G

[Install]
WantedBy=multi-user.target
''',
    '/etc/systemd/system/wngs-worker.service': f'''[Unit]
Description=WNGS rq-воркер очереди wings_tasks
After=network.target redis-server.service
Wants=redis-server.service

[Service]
Type=simple
User=wngs
Group=wngs
WorkingDirectory={APP_DIR}
ExecStart={APP_DIR}/.venv/bin/python run_worker.py
Restart=always
RestartSec=5
TimeoutStopSec=30
MemoryMax=1G

[Install]
WantedBy=multi-user.target
''',
}


def stage_services():
    print('== ЭТАП services: systemd ==')
    c = connect()
    try:
        sftp = c.open_sftp()
        for path, content in UNITS.items():
            with sftp.open(path, 'wb') as f:
                f.write(content.encode('utf-8'))
            print(f'= записан {path}')
        sftp.close()
    finally:
        c.close()

    sh_ok('systemctl daemon-reload')
    sh_ok('systemctl enable --now wngs-app wngs-worker', timeout=180)
    time.sleep(4)
    sh_ok('systemctl is-active wngs-app wngs-worker redis-server mariadb')


def check():
    print('== ПРОВЕРКА ==')
    sh('systemctl is-active wngs-app wngs-worker redis-server mariadb nginx')
    print('--- health ---')
    sh('curl -s -m 10 http://127.0.0.1:8095/health; echo')
    for path in ('/', '/login', '/register', '/news', '/health/detailed',
                 '/static/css/tailwind.build.css'):
        out, _, _ = sh(f"curl -s -o /dev/null -w '%{{http_code}} %{{time_total}}s' "
                    f"-m 20 http://127.0.0.1:8095{path}; echo", quiet=True)
        print(f'  {path:36s} -> {out.strip()}')
    print('--- последние логи wngs-app ---')
    sh('journalctl -u wngs-app -n 25 --no-pager | tail -25')
    print('--- последние логи wngs-worker ---')
    sh('journalctl -u wngs-worker -n 15 --no-pager | tail -15')


STAGES = {
    'infra': stage_infra,
    'files': stage_files,
    'venv': stage_venv,
    'db': stage_db,
    'services': stage_services,
    'status': check,
}


def main():
    args = sys.argv[1:]
    if not args:
        args = ['infra', 'files', 'venv', 'db', 'services', 'status']
    for name in args:
        if name not in STAGES:
            print(f'Неизвестный этап: {name}. Доступны: {", ".join(STAGES)}')
            raise SystemExit(2)
        t0 = time.time()
        STAGES[name]()
        print(f'--- этап {name} завершён за {time.time() - t0:.0f} с ---\n')


if __name__ == '__main__':
    main()
