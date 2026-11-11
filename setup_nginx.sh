#!/bin/bash
# Переносит оптимизацию статики в server block порта 443 (панельный vhost)
set -e
python3 - <<'PY'
path = '/etc/nginx/beadmin/conf.d/control.wngs.by.conf'
with open(path, encoding='utf-8') as fh:
    text = fh.read()

# 1) убрать ранее вставленный блок (попал в server-80)
inserted = '''
    # Локальное хранилище файлов (бывший S3) — отдаёт nginx напрямую с диска
    location /static/ {
        alias /var/www/wngs-app/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
        access_log off;
        gzip_static on;
    }

    # Загрузка файлов (аватары, анкеты) до 50 МБ
    client_max_body_size 50m;

    location / {
'''
if inserted in text:
    text = text.replace(inserted, '    location / {\n', 1)
    print('старый блок убран из server-80')

# 2) вставить в server block с listen 443 (в конфиге отступ 4 пробела)
block443 = '''    # Локальное хранилище файлов (бывший S3) — отдаёт nginx напрямую
    location /static/ {
        alias /var/www/wngs-app/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
        access_log off;
        gzip_static on;
    }

    # Загрузка файлов (аватары, анкеты) до 50 МБ
    client_max_body_size 50m;

    location / {
'''
idx443 = text.find('listen 443')
if idx443 == -1:
    raise SystemExit('server-443 не найден')
if 'location /static/' in text[idx443:]:
    print('в 443 уже есть location /static/ — пропускаем')
else:
    tail = text[idx443:]
    needle = '    location / {\n'
    pos = tail.find(needle)
    if pos == -1:
        raise SystemExit('location / в 443 не найден')
    text = text[:idx443] + tail[:pos] + block443 + tail[pos + len(needle):]
    print('блок вставлен в server-443')

with open(path, 'w', encoding='utf-8') as fh:
    fh.write(text)
PY
bash /root/show_vhost.sh
nginx -t && systemctl reload nginx && echo "nginx перезагружен"
