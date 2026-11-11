# -*- coding: utf-8 -*-
"""Сбор user_id, на которые ссылаются данные дампа (для создания placeholder-пользователей)."""
import re

data = open('bnteamby_wings.sql', encoding='utf-8').read()

refs = set()
# anketa_responses, old_passwords, invitation_usages, password_reset_tokens, one_time_tokens
for tbl, col in [
    ('anketa_responses', 'user_id'),
    ('old_passwords', 'user_id'),
    ('invitation_usages', 'user_id'),
    ('password_reset_tokens', 'user_id'),
    ('one_time_tokens', 'user_id'),
    ('second_anketa_responses', 'user_id'),
    ('news_posts', 'author_id'),
    ('server_logs', 'user_id'),
]:
    m = re.search(r'INSERT INTO `' + tbl + r'` \(([^)]*)\) VALUES', data)
    if not m:
        continue
    columns = re.findall(r'`(\w+)`', m.group(1))
    if col not in columns:
        continue
    idx = columns.index(col)
    # разбираем строки VALUES по верхнеуровневым скобкам
    body = data[m.end():]
    depth = 0
    start = None
    rows = []
    in_str = False
    esc = False
    for i, ch in enumerate(body):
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
                start = i
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0 and start is not None:
                rows.append(body[start + 1:i])
                start = None
            elif depth == 0:
                break
    # простой разбор значений верхнего уровня
    for row in rows:
        vals, cur, in_s, e = [], '', False, False
        for ch in row:
            if in_s:
                cur += ch
                if e:
                    e = False
                elif ch == '\\':
                    e = True
                elif ch == "'":
                    in_s = False
                continue
            if ch == "'":
                in_s = True
                cur += ch
            elif ch == ',':
                vals.append(cur.strip())
                cur = ''
            else:
                cur += ch
        vals.append(cur.strip())
        if idx < len(vals):
            v = vals[idx]
            if v.isdigit():
                refs.add(int(v))

print('referenced user ids:', sorted(refs))
