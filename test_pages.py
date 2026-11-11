"""Обход ключевых страниц: статус, время отклика, ошибки рендера (500)."""
import time
import urllib.request
import urllib.error

BASE = 'http://127.0.0.1:6060'

PAGES = [
    '/', '/login', '/register', '/gallery', '/about', '/volunteer-school',
    '/volunteers', '/profile', '/docs', '/help', '/news',
    '/admin', '/admin/users', '/admin/anketas', '/admin/shifts',
    '/admin/support', '/approved-users', '/admin/logs',
    '/api/status', '/api/auth/me',
]

def check(path):
    t = time.time()
    try:
        req = urllib.request.Request(BASE + path, headers={'User-Agent': 'smoke'})
        resp = urllib.request.urlopen(req, timeout=20)
        body = resp.read()
        ms = int((time.time() - t) * 1000)
        return resp.status, ms, len(body), ''
    except urllib.error.HTTPError as e:
        ms = int((time.time() - t) * 1000)
        return e.code, ms, 0, (e.read()[:120].decode('utf-8', 'replace') if e.fp else '')
    except Exception as e:
        return 'ERR', int((time.time() - t) * 1000), 0, str(e)[:150]

print(f"{'PATH':32} {'CODE':>6} {'MS':>6} {'BYTES':>7}  NOTE")
for p in PAGES:
    code, ms, size, note = check(p)
    mark = '' if code in (200, 302, 401, 403, 404, 405) else '  <== ПРОБЛЕМА'
    print(f"{p:32} {str(code):>6} {ms:>6} {size:>7}  {note}{mark}")
