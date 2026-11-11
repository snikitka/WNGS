# -*- coding: utf-8 -*-
"""Извлечение INSERT-инструкций из бэкапа bnteamby_wings.sql → prod_data.sql.

Дамп обрезан (нет таблицы users и PRIMARY KEY), поэтому:
  - берём только INSERT-данные (DDL дампа не применяется — схему создаёт
    db.create_all() по models.py);
  - пропускаем server_logs (исторические отладочные логи запросов);
  - оборачиваем в FOREIGN_KEY_CHECKS=0, т.к. данные ссылаются на
    пользователей, которых в дампе нет (создадим их отдельно).
"""
import io
import re

SRC = 'bnteamby_wings.sql'
DST = 'prod_data.sql'

# Таблицы, которые не импортируем
SKIP_TABLES = {'server_logs'}


def extract_inserts(text):
    """Возвращает список INSERT-инструкций (учитывая ';' внутри строк)."""
    out = []
    pos = 0
    while True:
        idx = text.find('INSERT INTO', pos)
        if idx == -1:
            break
        # сканируем до ';' вне строковых литералов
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
        if end is None:
            # Дамп обрезан: последняя INSERT-инструкция неполная
            # (по порядку таблиц это server_logs — мы её и так пропускаем).
            print(f'ВНИМАНИЕ: неполная INSERT на позиции {idx} — пропускаем (конец файла)')
            break
        stmt = text[idx:end + 1].strip()
        table = re.match(r'INSERT INTO `(\w+)`', stmt)
        if table and table.group(1) not in SKIP_TABLES:
            out.append(stmt)
        pos = end + 1
    return out


def main():
    with io.open(SRC, encoding='utf-8') as f:
        data = f.read()
    inserts = extract_inserts(data)
    tables = sorted({re.match(r'INSERT INTO `(\w+)`', s).group(1) for s in inserts})
    with io.open(DST, 'w', encoding='utf-8', newline='\n') as f:
        f.write('-- Данные из bnteamby_wings.sql (только INSERT, без DML-дампа DDL)\n')
        f.write('SET NAMES utf8mb4;\n')
        f.write('SET FOREIGN_KEY_CHECKS=0;\n\n')
        f.write('\n\n'.join(inserts))
        f.write('\n\nSET FOREIGN_KEY_CHECKS=1;\n')
    print(f'OK: {len(inserts)} INSERT, таблиц: {tables}')
    print(f'Файл: {DST}')


if __name__ == '__main__':
    main()
