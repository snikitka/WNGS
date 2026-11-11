#!/bin/bash
# Открывает все окна анкет (для проверки работоспособности заданий и анкет)
set -e
cd /var/www/wngs-app
python3 - <<'PY'
import re

path = '.env'
with open(path, encoding='utf-8') as fh:
    lines = fh.read().splitlines()

start_val, stop_val = '01.01.2026', '31.12.2027'
out, seen = [], set()
for line in lines:
    m = re.match(r'(ANKETA_[A-Z]+_(?:START|STOP))=(.*)', line)
    if m:
        key = m.group(1)
        seen.add(key)
        out.append(f"{key}={start_val if key.endswith('START') else stop_val}")
    else:
        out.append(line)

for name in ('ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX'):
    for key in (f'ANKETA_{name}_START', f'ANKETA_{name}_STOP'):
        if key not in seen:
            out.append(f"{key}={start_val if key.endswith('START') else stop_val}")

with open(path, 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(out) + '\n')
print('окна анкет открыты: 01.01.2026 - 31.12.2027')
PY
grep ANKETA .env
systemctl restart wngs-app
sleep 6
systemctl is-active wngs-app
