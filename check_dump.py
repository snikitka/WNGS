# -*- coding: utf-8 -*-
"""Сверка колонок локального дампа bnteamby_wings.sql с models.py (создание схемы)."""
import re
import models

cols = {t.name: set(c.name for c in t.columns) for t in models.db.metadata.tables.values()}
data = open('bnteamby_wings.sql', encoding='utf-8').read()

print('--- INSERT-колонки, отсутствующие в моделях ---')
for m in re.finditer(r'INSERT INTO `(\w+)` \(([^)]*)\) VALUES', data):
    table, colstr = m.group(1), m.group(2)
    dump_cols = set(re.findall(r'`(\w+)`', colstr))
    model_cols = cols.get(table)
    if model_cols is None:
        print('TABLE NOT IN MODEL:', table)
        continue
    missing = dump_cols - model_cols
    if missing:
        print(f'{table}: dump cols missing in model: {sorted(missing)}')

print('--- таблицы дампа, отсутствующие в моделях ---')
created = set(re.findall(r'CREATE TABLE `(\w+)`', data))
print(sorted(created - set(cols)))
print('--- таблиц в моделях:', len(cols))

# Ожидаемые данные: аудио (songs/audio_messages) + anketa + news + invitations
print('--- сколько строк данных по таблицам ---')
for t in sorted(created):
    n = len(re.findall(r'INSERT INTO `' + t + r'`', data))
    print(f'{t}: inserts={n}')
