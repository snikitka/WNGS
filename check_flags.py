# -*- coding: utf-8 -*-
"""Показывает флаги выполнения анкет у пользователей."""
import sys

import pymysql
from config import Config

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

conn = pymysql.connect(host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
                       user=Config.MYSQL_USER, password=Config.MYSQL_PASSWORD,
                       database=Config.MYSQL_DB, charset='utf8mb4')
with conn.cursor() as cur:
    cur.execute("SHOW COLUMNS FROM users")
    cols = [r[0] for r in cur.fetchall()]
    print('колонки users:', [c for c in cols if 'anketa' in c or 'test' in c
                             or 'verif' in c or 'active' in c])
    cur.execute(
        "SELECT id, username, anketa_completed, second_anketa_completed, "
        "third_anketa_completed, fourth_anketa_completed, test_completed, "
        "email_verified FROM users ORDER BY id")
    print('id username ank1 ank2 ank3 ank4 test email_verified')
    for row in cur.fetchall():
        print(row)
conn.close()
