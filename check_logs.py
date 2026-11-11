"""Проверка: просмотры страниц пишутся в user_log фоновой пачкой."""
import sqlite3

con = sqlite3.connect('instance/local_dev.db')
tables = [r[0] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%log%'"
).fetchall()]
print('log-таблицы:', tables)

log_table = next((t for t in tables if 'user_log' in t.lower()), None)
if log_table:
    rows = con.execute(
        f"SELECT action_type, COUNT(*) FROM {log_table} "
        f"WHERE action_type LIKE 'PAGE_VIEW%' GROUP BY action_type"
    ).fetchall()
    print(f'{log_table} PAGE_VIEW:', rows)
    print(f'total {log_table}:', con.execute(f'SELECT COUNT(*) FROM {log_table}').fetchone()[0])
else:
    print('Таблица user_log не найдена')
con.close()
