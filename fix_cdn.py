"""Замена CDN-ссылок на локальные копии в используемых шаблонах."""
import io

REPLACEMENTS = {
    'templates/status_board.html': [
        ('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css',
         "{{ url_for('static', filename='css/all.min.css') }}"),
        ('fa-telegram', 'fa-paper-plane'),
    ],
    'templates/ip_blocked.html': [
        ('https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css',
         "{{ url_for('static', filename='css/bootstrap.min.css') }}"),
        ('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css',
         "{{ url_for('static', filename='css/all.min.css') }}"),
        ('https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/js/bootstrap.bundle.min.js',
         "{{ url_for('static', filename='js/bootstrap.bundle.min.js') }}"),
    ],
    'templates/errors/account_deleted.html': [
        ('https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css',
         "{{ url_for('static', filename='css/bootstrap.min.css') }}"),
        ('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css',
         "{{ url_for('static', filename='css/all.min.css') }}"),
    ],
    'templates/errors/region_blocked.html': [
        ('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css',
         "{{ url_for('static', filename='css/all.min.css') }}"),
    ],
}

for path, pairs in REPLACEMENTS.items():
    s = io.open(path, encoding='utf-8').read()
    for old, new in pairs:
        if old in s:
            s = s.replace(old, new)
            print(f'OK   {path}: {old[:60]}')
        else:
            print(f'SKIP {path}: {old[:60]}')
    io.open(path, 'w', encoding='utf-8').write(s)
