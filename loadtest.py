# -*- coding: utf-8 -*-
"""Нагрузочный тест WNGS: имитация многих одновременных пользователей.

Запускать на сервере:
    .venv/bin/python loadtest.py [base_url] [threads] [requests_per_thread]

По умолчанию: http://127.0.0.1:8095, 40 потоков × 25 запросов = 1000 запросов
через три «пользовательских» сценария (главная, новости, логин).
"""
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8095'
THREADS = int(sys.argv[2]) if len(sys.argv) > 2 else 40
PER_THREAD = int(sys.argv[3]) if len(sys.argv) > 3 else 25

PATHS = ['/', '/news', '/login']
_lock = threading.Lock()
_results = []          # (path, status, seconds)
_errors = []


def worker(n):
    s = requests.Session()
    for i in range(PER_THREAD):
        path = PATHS[i % len(PATHS)]
        t0 = time.perf_counter()
        try:
            r = s.get(BASE + path, timeout=60)
            dt = time.perf_counter() - t0
            with _lock:
                _results.append((path, r.status_code, dt))
        except Exception as e:
            with _lock:
                _errors.append(f'{path}: {e}')


def main():
    print(f'База: {BASE}, потоков: {THREADS}, запросов на поток: {PER_THREAD}, '
          f'всего: {THREADS * PER_THREAD}')
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=THREADS) as ex:
        list(ex.map(worker, range(THREADS)))
    total = time.time() - t0

    ok = [r for r in _results if r[1] == 200]
    bad = [r for r in _results if r[1] != 200]
    times = [r[2] * 1000 for r in ok]
    print(f'\nВремя прогона: {total:.1f} с')
    print(f'Успешно: {len(ok)}, не-200: {len(bad)}, ошибки сети: {len(_errors)}')
    if times:
        times.sort()
        print(f'RPS: {len(_results) / total:.1f}')
        print(f'Латентность, мс: avg={statistics.mean(times):.0f}, '
              f'p50={times[len(times) // 2]:.0f}, '
              f'p95={times[int(len(times) * 0.95)]:.0f}, '
              f'max={times[-1]:.0f}')
    if bad:
        from collections import Counter
        print('Статусы:', Counter(r[1] for r in bad))
    for e in _errors[:5]:
        print('ERR:', e)

    # разбивка по страницам
    for path in PATHS:
        pt = [r[2] * 1000 for r in ok if r[0] == path]
        if pt:
            pt.sort()
            print(f'  {path:10s} n={len(pt):4d} avg={statistics.mean(pt):6.0f} мс '
                  f'p95={pt[int(len(pt) * 0.95)]:6.0f} мс')

    if len(ok) < len(_results) * 0.99:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
