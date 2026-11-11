"""Создание тестовых пользователей в локальной БД (если их ещё нет)."""
import sqlite3

con = sqlite3.connect('local_dev.db')
cur = con.cursor()
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]
print('tables:', tables)
if 'users' in tables:
    print('users:', cur.execute('SELECT id, username, role FROM users').fetchall())
con.close()
