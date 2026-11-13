# -*- coding: utf-8 -*-
"""Массовая загрузка изменённых файлов правок (CSRF + редизайн + остатки S3)."""
import os
import sys

import paramiko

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

REMOTE_ROOT = '/var/www/wngs-app'

FILES = [
    'app.py',
    'auth.py',
    # модульный монолит: выделенные сервисы
    'services/__init__.py',
    'services/common.py',
    'services/auth/__init__.py',
    'services/auth/routes.py',
    'services/profile/__init__.py',
    'services/profile/routes.py',
    'services/anketas/__init__.py',
    'services/anketas/routes.py',
    'config.py',
    'admin.py',
    'models.py',
    'notifications.py',
    'requestlog.py',
    'DOCUMENTATION.md',
    'templates/base.html',
    'templates/profile_new.html',
    'templates/second_anketa.html',
    'templates/third_anketa.html',
    'templates/fourth_anketa.html',
    'templates/custom_anketa.html',
    'templates/volunteer_school.html',
    'templates/task1_description.html',
    'templates/task2_description.html',
    'templates/task3_description.html',
    'templates/task4_description.html',
    'templates/admin/user_detail.html',
    'templates/admin/base_admin.html',
    'templates/admin/requests.html',
    'templates/admin/request_detail.html',
    'templates/errors/400.html',
    'templates/errors/500.html',
    'templates/admin/s3_manager.html',
    'static/css/fonts.css',
    'static/css/neuromorphic.css',
    'static/css/tailwind.build.css',
    'static/js/sw-gallery.js',
]

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PWD, timeout=20)
try:
    sftp = c.open_sftp()
    ok = fail = 0
    for rel in FILES:
        if not os.path.exists(rel):
            print('SKIP (нет локально):', rel)
            continue
        remote = f'{REMOTE_ROOT}/{rel}'
        try:
            # гарантируем существование каталога
            dirpart = os.path.dirname(remote)
            parts = dirpart.split('/')
            cur = ''
            for p in parts:
                cur += '/' + p if p else '/'
                try:
                    sftp.mkdir(cur)
                except IOError:
                    pass
            sftp.put(rel, remote)
            print('OK ', rel)
            ok += 1
        except Exception as e:
            print('FAIL', rel, e)
            fail += 1
    sftp.close()
    print(f'Итого: {ok} загружено, {fail} ошибок')
finally:
    c.close()
