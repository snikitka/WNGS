# -*- coding: utf-8 -*-
"""Проверка: сколько строк в каждой извлечённой INSERT и что между ними."""
import io
import re

text = io.open('bnteamby_wings.sql', encoding='utf-8').read()

pos = 0
while True:
    idx = text.find('INSERT INTO', pos)
    if idx == -1:
        break
    i, in_str, esc, end = idx, False, False, None
    while i < len(text):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == "'":
                in_str = False
        else:
            if ch == "'":
                in_str = True
            elif ch == ';':
                end = i
                break
        i += 1
    if end is None:
        print('НЕПОЛНАЯ:', text[idx:idx + 60].replace('\r', '').replace('\n', ' '))
        break
    stmt = text[idx:end + 1]
    table = re.match(r'INSERT INTO `(\w+)`', stmt).group(1)
    # считаем строки VALUES: верхнеуровневые скобки после VALUES
    vpos = stmt.find('VALUES')
    depth, rows = 0, 0
    in_s, e2 = False, False
    for ch in stmt[vpos:]:
        if in_s:
            if e2:
                e2 = False
            elif ch == '\\':
                e2 = True
            elif ch == "'":
                in_s = False
            continue
        if ch == "'":
            in_s = True
        elif ch == '(':
            if depth == 0:
                rows += 1
            depth += 1
        elif ch == ')':
            depth -= 1
    print(f'{table}: rows={rows}, stmt_len={len(stmt)}, at={idx}-{end}')
    pos = end + 1
