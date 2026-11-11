#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WNGS CLI — управление сайтом «Крылья» с командной строки сервера.

Команды:
    wngs stat      — статистика нагрузки и данных сайта
    wngs status    — краткий статус сервисов и health
    wngs restart   — полный перезапуск сайта (app + worker + nginx)
    wngs start     — запуск сайта
    wngs stop      — остановка сайта
    wngs logs [N]  — последние N строк лога (по умолчанию 50)
    wngs errors    — последние ошибки из лога
    wngs nginx     — перезагрузка nginx (после правки конфигов)
    wngs smoke     — быстрая проверка страниц (health, /, /login, статика)
    wngs help      — эта справка
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

APP_DIR = '/var/www/wngs-app'
BASE_URL = 'http://127.0.0.1:8095'
SERVICES = ('wngs-app', 'wngs-worker', 'redis-server', 'mariadb', 'nginx')


def sh(cmd, timeout=30):
    """Выполняет shell-команду, возвращает stdout."""
    try:
        out = subprocess.run(['bash', '-c', cmd], capture_output=True,
                             text=True, timeout=timeout)
        return (out.stdout or '') + (out.stderr or '')
    except Exception as exc:  # noqa: BLE001
        return f'! {exc}'


def service_state(name):
    return sh(f'systemctl is-active {name} 2>/dev/null').strip()


def env_value(key, default=''):
    """Достаёт значение из .env приложения."""
    try:
        with open(os.path.join(APP_DIR, '.env'), encoding='utf-8') as fh:
            for line in fh:
                if line.startswith(key + '='):
                    return line.split('=', 1)[1].strip()
    except OSError:
        pass
    return default


def mysql_counts():
    """Счётчики основных таблиц приложения (только существующих)."""
    url = env_value('DATABASE_URL')
    m = re.search(r'mysql\+pymysql://([^:]+):([^@]+)@([^:/]+):?(\d*)/(\w+)', url)
    if not m:
        return None
    user, password, host, port, dbname = m.groups()
    port = port or '3306'
    auth = f'-h{host} -P{port} -u{user} -p{password} {dbname}'

    want = ('users', 'anketa_responses', 'second_anketa_responses',
            'third_anketa_responses', 'fourth_anketa_responses',
            'news_posts', 'songs', 'audio_messages', 'invitations',
            'server_status', 'user_test_attempts', 'volunteers')

    # сначала узнаем, какие таблицы вообще есть
    existing = set(sh(f'mysql {auth} -N -e "SHOW TABLES" 2>/dev/null').split())
    tables = [t for t in want if t in existing]
    if not tables:
        return []

    # имена таблиц белые (из want) — кавычки не нужны: обратные кавычки
    # внутри bash -c были бы выполнены как command substitution
    query = ' UNION ALL '.join(
        f"SELECT '{t}', COUNT(*) FROM {t}" for t in tables)
    out = sh(f'mysql {auth} -N -e "{query}" 2>/dev/null')
    rows = []
    for line in out.splitlines():
        parts = line.split('\t')
        if len(parts) == 2 and parts[1].isdigit():
            rows.append((parts[0], parts[1]))
    return rows


def cmd_status():
    print('== сервисы ==')
    for name in SERVICES:
        print(f'  {name:14s} {service_state(name)}')
    try:
        with urllib.request.urlopen(BASE_URL + '/health', timeout=5) as resp:
            print('  health:', resp.read().decode()[:120])
    except Exception as exc:  # noqa: BLE001
        print(f'  health: НЕДОСТУПЕН ({exc})')


def cmd_stat():
    print('== НАГРУЗКА ==')
    print(sh("uptime | sed 's/^ *//'").strip())
    print(sh("free -m | awk 'NR==1||/Mem:|Swap:/'").strip())
    print(sh("df -h / | tail -1 | awk '{print \"диск /: \" $3 \" занято из \" $2 \" (\" $5 \")\"}'").strip())

    print('\n== СЕРВИСЫ ==')
    for name in SERVICES:
        print(f'  {name:14s} {service_state(name)}')

    print('\n== ЗАПРОСЫ (последние 5 минут, журнал wngs-app) ==')
    out = sh("journalctl -u wngs-app --since '5 min ago' --no-pager 2>/dev/null | "
             "grep -c 'HTTP/1.1\"' || true")
    total = out.strip().splitlines()[-1] if out.strip() else '?'
    print(f'  запросов: {total} за 5 мин')
    out = sh("journalctl -u wngs-app --since '5 min ago' --no-pager 2>/dev/null | "
             "grep -oE '\" [45][0-9]{2} ' | sort | uniq -c | sort -rn || true")
    if out.strip():
        print('  не-2xx ответы:')
        for line in out.strip().splitlines():
            print('   ', line.strip())

    print('\n== REDIS ==')
    print('  ' + sh("redis-cli info memory | grep -E 'used_memory_human|maxmemory_human' | tr '\\r\\n' ' '").strip())
    print('  ключей всего:', sh('redis-cli dbsize').strip())
    print('  сессий:', sh("redis-cli --scan --pattern 'session:*' 2>/dev/null | wc -l").strip())

    print('\n== ДАННЫЕ САЙТА (MySQL) ==')
    rows = mysql_counts()
    if rows is None:
        print('  ! не удалось разобрать DATABASE_URL')
    else:
        width = max(len(name) for name, _ in rows)
        for name, count in rows:
            print(f'  {name:{width}s}: {count}')

    print('\n== ПОСЛЕДНИЕ ОШИБКИ ==')
    out = sh("journalctl -u wngs-app -p err --since '1 hour ago' --no-pager 2>/dev/null | tail -6")
    print(out.strip() or '  ошибок за последний час нет')


def cmd_logs(n=50):
    print(sh(f'journalctl -u wngs-app -n {n} --no-pager'))


def cmd_errors():
    print(sh("journalctl -u wngs-app -p err -n 30 --no-pager"))


def wait_health(tries=20):
    for _ in range(tries):
        try:
            with urllib.request.urlopen(BASE_URL + '/health', timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            pass
        import time
        time.sleep(1)
    return False


def cmd_start():
    print(sh('systemctl start wngs-app wngs-worker'))
    ok = wait_health()
    print('сайт запущен, health:', 'OK' if ok else 'НЕ ОТВЕЧАЕТ')
    cmd_status()


def cmd_stop():
    print(sh('systemctl stop wngs-app wngs-worker'))
    print('сайт остановлен')


def cmd_restart():
    print('== перезапуск wngs-app и wngs-worker ==')
    print(sh('systemctl restart wngs-app wngs-worker'))
    ok = wait_health()
    print('health:', 'OK' if ok else 'НЕ ОТВЕЧАЕТ')
    print('== перезагрузка nginx ==')
    print(sh('nginx -t 2>&1 && systemctl reload nginx && echo nginx перезагружен'))
    cmd_status()


def cmd_nginx():
    out = sh('nginx -t 2>&1')
    print(out)
    if 'successful' in out:
        print(sh('systemctl reload nginx && echo nginx перезагружен'))


def cmd_smoke():
    pages = ('/health', '/', '/login', '/register', '/news', '/help',
             '/static/css/tailwind.build.css',
             '/static/s3/index/logo.png')
    failed = 0
    for page in pages:
        try:
            with urllib.request.urlopen(BASE_URL + page, timeout=15) as resp:
                size = len(resp.read())
                print(f'  [OK ] {page} -> {resp.status} ({size} б)')
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f'  [FAIL] {page} -> {exc}')
    print('smoke:', 'все страницы отвечают' if not failed else f'провалов: {failed}')
    return 1 if failed else 0


def cmd_help():
    print(__doc__)


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else 'help'
    if cmd == 'stat':
        cmd_stat()
    elif cmd == 'status':
        cmd_status()
    elif cmd == 'restart':
        cmd_restart()
    elif cmd == 'start':
        cmd_start()
    elif cmd == 'stop':
        cmd_stop()
    elif cmd == 'logs':
        cmd_logs(int(args[1]) if len(args) > 1 else 50)
    elif cmd == 'errors':
        cmd_errors()
    elif cmd == 'nginx':
        cmd_nginx()
    elif cmd == 'smoke':
        sys.exit(cmd_smoke())
    else:
        cmd_help()


if __name__ == '__main__':
    main()
