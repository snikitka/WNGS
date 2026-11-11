# -*- coding: utf-8 -*-
"""Просмотр содержимого локальной sqlite БД instance/local_dev.db."""
import sqlite3
import os

p = 'instance/local_dev.db'
print('exists:', os.path.exists(p))
if os.path.exists(p):
    con = sqlite3.connect(p)
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
    print('tables:', tables)
    if 'users' in tables:
        print('users count:', con.execute('select count(*) from users').fetchone()[0])
        for r in con.execute('select id, username, email, first_name, last_name from users limit 30'):
            print(r)
    for t in ('news_posts', 'audio_messages', 'songs', 'anketa_responses', 'invitations'):
        if t in tables:
            print(t, con.execute(f'select count(*) from {t}').fetchone()[0])
    con.close()
