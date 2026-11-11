# -*- coding: utf-8 -*-
"""Сколько строк в ключевых таблицах дампа и какие user_id с именами из response_data."""
import re

data = open('bnteamby_wings.sql', encoding='utf-8').read()

def rows_of(tbl):
    m = re.search(r'INSERT INTO `' + tbl + r'` \(([^)]*)\) VALUES\s*', data)
    if not m:
        return []
    columns = re.findall(r'`(\w+)`', m.group(1))
    body = data[m.end():]
    depth, start, rows = 0, None, []
    in_str = esc = False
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
    return columns, rows

for tbl in ('anketa_responses', 'news_posts', 'old_passwords', 'audio_messages', 'songs',
            'second_anketa_responses', 'invitation_usages', 'invitations'):
    r = rows_of(tbl)
    if not r:
        print(tbl, ': NO INSERT')
        continue
    columns, rows = r
    print(f'{tbl}: {len(rows)} rows, cols={columns}')
    if tbl == 'anketa_responses':
        ui = columns.index('user_id')
        ri = columns.index('response_data') if 'response_data' in columns else None
        for row in rows:
            vals, cur, in_s, e = [], '', False, False
            for ch in row:
                if in_s:
                    cur += ch
                    if e: e = False
                    elif ch == '\\': e = True
                    elif ch == "'": in_s = False
                    continue
                if ch == "'":
                    in_s = True; cur += ch
                elif ch == ',':
                    vals.append(cur.strip()); cur = ''
                else:
                    cur += ch
            vals.append(cur.strip())
            uid = vals[ui] if ui < len(vals) else '?'
            name = ''
            if ri is not None and ri < len(vals):
                m = re.search(r'\\"first_name\\":\s*\\"([^\\]*)\\"', vals[ri]) or re.search(r'"first_name":\s*"([^"]*)"', vals[ri])
                ln = re.search(r'\\"last_name\\":\s*\\"([^\\]*)\\"', vals[ri]) or re.search(r'"last_name":\s*"([^"]*)"', vals[ri])
                if m: name += m.group(1)
                if ln: name += ' ' + ln.group(1)
            print('   user_id=', uid, '|', name)
    if tbl == 'news_posts':
        ai = columns.index('author_id')
        print('   authors:', [row.split(',')[ai] if False else None for row in rows][:0] or 'see cols')
