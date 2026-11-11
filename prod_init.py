# -*- coding: utf-8 -*-
"""Инициализация продакшен-БД WNGS (запускать из каталога приложения).

Дамп bnteamby_wings.sql обрезан (нет таблицы users, нет PRIMARY KEY,
DDL неполный), поэтому:
  1. схема создаётся по моделям (db.create_all);
  2. из дампа импортируются только данные (prod_data.sql, INSERT-инструкции,
     FOREIGN_KEY_CHECKS=0 — часть ссылок ведёт на несуществующих
     пользователей, они создаются на шаге 3);
  3. для каждого user_id, на который ссылаются данные, создаётся
     «восстановленный» пользователь (имя берётся из анкеты, если есть);
  4. создаётся root-аккаунт — пароль печатается и сохраняется в
     /root/wngs_root_credentials.txt.

Скрипт идемпотентен: повторный запуск не дублирует данные.
"""
import io
import json
import os
import secrets
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

from app import app                      # noqa: E402  (создаёт схему через init_db)
from config import Config                # noqa: E402
from models import db, User              # noqa: E402
from sqlalchemy import text              # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

DUMP_SQL = 'prod_data.sql'

# Таблицы, в которых user_id/author_id/created_by ссылаются на users
REF_TABLES = [
    ('anketa_responses', 'user_id'),
    ('second_anketa_responses', 'user_id'),
    ('third_anketa_responses', 'user_id'),
    ('fourth_anketa_responses', 'user_id'),
    ('old_passwords', 'user_id'),
    ('one_time_tokens', 'user_id'),
    ('password_reset_tokens', 'user_id'),
    ('invitation_usages', 'user_id'),
    ('invitations', 'created_by'),
    ('news_posts', 'author_id'),
    ('user_logs', 'user_id'),
    ('ticket_messages', 'user_id'),
]


def already_imported():
    """Проверяем, импортированы ли уже данные дампа."""
    try:
        n = db.session.execute(text('SELECT COUNT(*) FROM news_posts')).scalar()
        return bool(n)
    except Exception:
        db.session.rollback()
        return False


def dump_tables():
    """Таблицы, в которые будут загружены данные из prod_data.sql."""
    if not os.path.exists(DUMP_SQL):
        return []
    with io.open(DUMP_SQL, encoding='utf-8') as fh:
        text_data = fh.read()
    import re
    return sorted(set(re.findall(r'INSERT INTO `(\w+)`', text_data)))


def import_dump():
    """Импорт данных дампа через клиент mysql (учитывает SET NAMES/FOREIGN_KEY_CHECKS)."""
    if not os.path.exists(DUMP_SQL):
        print(f'! {DUMP_SQL} не найден — пропускаем импорт данных')
        return
    if already_imported():
        print('= данные дампа уже импортированы — пропускаем')
        return

    # Очистка нужна для идемпотентности (повторный запуск) и чтобы
    # демо-данные приложения (create_default_data) не конфликтовали
    # с реальными строками дампа по первичному ключу.
    print('  - очистка таблиц под импорт...')
    try:
        db.session.execute(text('SET FOREIGN_KEY_CHECKS=0'))
        for table in dump_tables():
            try:
                n = db.session.execute(text(f'DELETE FROM {table}')).rowcount
                if n:
                    print(f'  - очищена {table} ({n} строк)')
            except Exception:
                db.session.rollback()
                # после rollback сессия теряет состояние — включаем проверку снова
                db.session.execute(text('SET FOREIGN_KEY_CHECKS=0'))
        db.session.commit()
    finally:
        try:
            db.session.execute(text('SET FOREIGN_KEY_CHECKS=1'))
            db.session.commit()
        except Exception:
            db.session.rollback()
    env = dict(os.environ)
    env['MYSQL_PWD'] = Config.MYSQL_PASSWORD
    cmd = [
        'mysql',
        '-h', Config.MYSQL_HOST,
        '-P', str(Config.MYSQL_PORT),
        '-u', Config.MYSQL_USER,
        '--default-character-set=utf8mb4',
        Config.MYSQL_DB,
    ]
    with open(DUMP_SQL, 'rb') as fh:
        res = subprocess.run(cmd, stdin=fh, env=env, capture_output=True)
    if res.returncode != 0:
        print('! Ошибка импорта данных:')
        print(res.stderr.decode('utf-8', 'replace'))
        raise SystemExit(1)
    print(f'= данные импортированы из {DUMP_SQL}')


def referenced_user_ids():
    """Все id пользователей, на которые ссылаются данные."""
    ids = set()
    for table, col in REF_TABLES:
        try:
            rows = db.session.execute(
                text(f'SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL'))
            ids.update(int(r[0]) for r in rows if r[0] is not None)
        except Exception:
            db.session.rollback()
    return ids


def anketa_names():
    """Имя/фамилия из данных анкет: user_id -> (first_name, last_name)."""
    names = {}
    try:
        rows = db.session.execute(text('SELECT user_id, response_data FROM anketa_responses'))
        for uid, data in rows:
            try:
                payload = json.loads(data)
                first = (payload.get('first_name') or '').strip()
                last = (payload.get('last_name') or '').strip()
                if first or last:
                    names[int(uid)] = (first or 'Неизвестный', last or '')
            except Exception:
                continue
    except Exception:
        db.session.rollback()
    return names


def ensure_users():
    """Создаёт недостающих пользователей, на которые ссылаются данные дампа."""
    existing = {int(r[0]) for r in db.session.execute(text('SELECT id FROM users'))}
    missing = sorted(referenced_user_ids() - existing)
    if not missing:
        print('= недостающих пользователей нет')
        return
    names = anketa_names()
    for uid in missing:
        first, last = names.get(uid, ('Удалённый', 'пользователь'))
        user = User(
            id=uid,
            username=f'user{uid}',
            password_hash=generate_password_hash(secrets.token_urlsafe(24)),
            first_name=first,
            last_name=last,
            city='—',
            uid=f'u{uid:07d}',                       # 8 символов, уникален
            email=f'user{uid}@wngs.local',
            role='user',
        )
        db.session.add(user)
        print(f'  + восстановленный пользователь id={uid}: {first} {last} (username=user{uid})')
    db.session.commit()


def ensure_root():
    """Создаёт root-аккаунт, если его нет; возвращает (login, password) или None."""
    if User.query.filter_by(username='root').first():
        print('= root-аккаунт уже существует')
        return None
    password = 'Wngs-' + secrets.token_urlsafe(14)
    root = User(
        username='root',
        password_hash=generate_password_hash(password),
        first_name='Администратор',
        last_name='WNGS',
        city='Минск',
        uid='root0001',
        email='root@wngs.by',
        role='root',
        email_verified=True,
    )
    db.session.add(root)
    db.session.commit()

    creds = f'Логин: root\nПароль: {password}\n'
    banner = '\n' + '=' * 60 + f'\nROOT-АККАУНТ — логин: root, пароль: {password}\n' + '=' * 60
    print(banner)
    for path in ('/root/wngs_root_credentials.txt',):
        try:
            with io.open(path, 'w', encoding='utf-8') as fh:
                fh.write(creds)
            print(f'= данные сохранены в {path}')
        except Exception as exc:
            print(f'! не удалось записать {path}: {exc}')
    return password


def summary():
    for table in ('users', 'news_posts', 'anketa_responses', 'audio_messages',
                  'invitations', 'server_status', 'songs'):
        try:
            n = db.session.execute(text(f'SELECT COUNT(*) FROM {table}')).scalar()
            print(f'  {table}: {n} строк')
        except Exception:
            db.session.rollback()
            print(f'  {table}: <нет таблицы>')


def main():
    with app.app_context():
        print('1) Схема БД создана по моделям (db.create_all)')
        import_dump()
        print('2) Проверка/создание пользователей по ссылкам данных')
        ensure_users()
        print('3) Root-аккаунт')
        ensure_root()
        print('4) Итог:')
        summary()
        print('Готово.')


if __name__ == '__main__':
    main()
