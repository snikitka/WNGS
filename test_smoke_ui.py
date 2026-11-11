"""Smoke-проверка главной: CDN убран, мобильное меню переработано."""
import urllib.request

html = urllib.request.urlopen('http://127.0.0.1:6060/', timeout=15).read().decode('utf-8', 'replace')

checks = [
    ('CDN tailwind убран', 'cdn.tailwindcss.com' not in html),
    ('CDN iconify убран', 'code.iconify.design' not in html),
    ('локальный CSS подключён', 'tailwind.build.css' in html),
    ('локальный iconify подключён', '/static/js/iconify.min.js' in html),
    ('id=mobile-menu присутствует', 'id="mobile-menu"' in html),
    ('details-развороты в меню', '<details class="group">' in html),
    ('старые слои удалены', 'mobile-menu-main' not in html),
    ('абсолютные ссылки админки заменены', 'https://wngs.by/admin/shifts' not in html),
    ('кнопка закрытия', 'close-mobile-menu' in html),
    ('анти-мигание темы в head', "localStorage.getItem('wings-theme')" in html),
    ('body.menu-open поддерживается', 'menu-open' in html),
    ('нет проверки техработ сразу', 'checkStatus();\n        setInterval' not in html),
]

fails = 0
for name, ok in checks:
    print(('OK  ' if ok else 'FAIL'), name)
    if not ok:
        fails += 1
print('---')
print('Провалено:', fails)
