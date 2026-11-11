# -*- coding: utf-8 -*-
"""Отладка: почему извлекается мало данных (длина первой INSERT)."""
import io

text = io.open('bnteamby_wings.sql', encoding='utf-8').read()
idx = text.find('INSERT INTO')
print('first INSERT at', idx, 'file size', len(text))

i = idx
in_str = False
esc = False
end = None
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

print('end:', end, 'len stmt:', (end - idx) if end else None)
stmt = text[idx:end + 1] if end else text[idx:idx + 500]
print('head:', stmt[:200])
print('tail:', stmt[-200:])
# где встретились кавычки до конца
