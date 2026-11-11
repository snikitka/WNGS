# -*- coding: utf-8 -*-
"""Заменяет ссылки на мёртвый S3 (storage-623.s3hoster.by) в данных БД.

Проходит по всем текстовым колонкам схемы bnteamby_wings и делает
https://storage-623.s3hoster.by/ -> /static/s3/
"""
import io
import sys

import pymysql

from config import Config

OLD = 'https://storage-623.s3hoster.by/'
NEW = '/static/s3/'

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

conn = pymysql.connect(
    host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
    user=Config.MYSQL_USER, password=Config.MYSQL_PASSWORD,
    database=Config.MYSQL_DB, charset='utf8mb4',
)

updated_rows = 0
updated_cells = 0

with conn.cursor() as cur:
    cur.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema=%s AND data_type IN "
        "('varchar','text','mediumtext','longtext')",
        (Config.MYSQL_DB,),
    )
    columns = cur.fetchall()

    for table, column in columns:
        try:
            cur.execute(
                f"UPDATE `{table}` SET `{column}` = REPLACE(`{column}`, %s, %s) "
                f"WHERE `{column}` LIKE %s",
                (OLD, NEW, f'%{OLD}%'),
            )
        except Exception as exc:  # noqa: BLE001 — колонка может быть недоступна
            print(f'  ! {table}.{column}: {exc}')
            conn.rollback()
            continue
        if cur.rowcount:
            updated_rows += cur.rowcount
            updated_cells += cur.rowcount
            print(f'  обновлено {table}.{column}: {cur.rowcount} строк')

    # итог: сколько ссылок осталось
    left = 0
    for table, column in columns:
        try:
            cur.execute(
                f"SELECT COUNT(*) FROM `{table}` WHERE `{column}` LIKE %s",
                (f'%storage-623.s3hoster.by%',),
            )
            left += cur.fetchone()[0]
        except Exception:
            conn.rollback()

conn.commit()
conn.close()

print(f'Готово: обновлено строк {updated_rows}, осталось ссылок на S3: {left}')
