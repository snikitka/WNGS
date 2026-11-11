# -*- coding: utf-8 -*-
"""Счётчик строк в prod_data.sql по таблицам."""
import io
import re

text = io.open('prod_data.sql', encoding='utf-8').read()
for m in re.finditer(r'INSERT INTO `(\w+)` \(([^)]*)\) VALUES(.*?);', text, re.S):
    table = m.group(1)
    body = m.group(3)
    # строки начинаются с (\r\n — считаем по верхнеуровневым скобкам
    depth = 0
    rows = 0
    in_str = esc = False
    for ch in body:
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == "'":
                in_str = False
            continue
        if ch == "'":
            in_str = True
        elif ch == '(':
            if depth == 0:
                rows += 1
            depth += 1
        elif ch == ')':
            depth -= 1
    print(f'{table}: {rows} строк, {len(body)} байт данных')
