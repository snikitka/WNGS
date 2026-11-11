# ИНТЕГРАЦИЯ С LOG SERVER - ИСТОРИЯ ВХОДОВ
## Дата: 29.04.2026

---

## 📋 ЧТО БЫЛО ДОБАВЛЕНО

### 1. API эндпоинты в Log Server (`log_server/main.py`)

#### GET /api/logs/user/{user_identifier}
Получить все логи конкретного пользователя по user_id или uid

**Параметры:**
- `user_identifier` - ID пользователя (число) или UID (строка)
- `limit` - количество записей (по умолчанию 100, макс 1000)
- `offset` - смещение для пагинации

**Требует:** API ключ в заголовке `X-API-Key`

**Пример запроса:**
```bash
curl -H "X-API-Key: your_api_key" \
     "http://int.lg.wngs.site/api/logs/user/123?limit=50"
```

**Ответ:**
```json
{
  "user_identifier": "123",
  "logs": [...],
  "total": 500,
  "count": 50,
  "offset": 0,
  "limit": 50
}
```

#### GET /api/logs/user/{user_identifier}/login-history
Получить историю входов конкретного пользователя

**Параметры:**
- `user_identifier` - ID пользователя (число) или UID (строка)
- `limit` - количество записей (по умолчанию 50, макс 500)
- `offset` - смещение для пагинации

**Требует:** API ключ в заголовке `X-API-Key`

**Пример запроса:**
```bash
curl -H "X-API-Key: your_api_key" \
     "http://int.lg.wngs.site/api/logs/user/123/login-history?limit=20"
```

**Ответ:**
```json
{
  "user_identifier": "123",
  "login_history": [
    {
      "id": 1,
      "timestamp": "2026-04-28T12:00:00",
      "action_type": "LOGIN",
      "action_details": "Успешный вход",
      "ip_address": "192.168.1.1",
      "user_agent": "Mozilla/5.0...",
      "success": true,
      "device_info": {
        "browser": "Chrome",
        "os": "Windows 10/11",
        "device": "Desktop",
        "raw": "Mozilla/5.0..."
      }
    }
  ],
  "total": 50,
  "count": 20,
  "offset": 0,
  "limit": 20
}
```

### 2. Клиент для Log Server (`log_client.py`)

Новый модуль для взаимодействия с Log Server из основного приложения.

**Класс LogServerClient:**
- `get_user_logs(user_identifier, limit, offset)` - получить все логи
- `get_user_login_history(user_identifier, limit, offset)` - получить историю входов
- `send_log_batch(logs, source)` - отправить батч логов

**Удобные функции:**
- `get_user_login_history(user_id, uid, limit)` - получить историю входов
- `get_user_all_logs(user_id, uid, limit)` - получить все логи

### 3. API эндпоинты в основном приложении (`app.py`)

#### GET /api/user/login-history
Получить историю входов текущего пользователя

**Требует:** Авторизация (login_required)

**Параметры:**
- `limit` - количество записей (по умолчанию 50, макс 100)

**Пример:**
```javascript
fetch('/api/user/login-history?limit=50')
  .then(response => response.json())
  .then(data => console.log(data.login_history));
```

#### GET /api/user/{user_id}/login-history
Получить историю входов конкретного пользователя (только для админов)

**Требует:** Права администратора

**Параметры:**
- `user_id` - ID пользователя
- `limit` - количество записей (по умолчанию 50, макс 200)

### 4. Веб-интерфейс

#### Страница `/profile/login-history`
Новая страница для просмотра истории входов пользователя

**Функции:**
- Отображение последних 50 входов
- Информация о дате/времени, IP, устройстве, браузере, ОС
- Статус входа (успешно/неудачно)
- Автоматическое определение типа устройства (Desktop/Mobile/Tablet)

#### Кнопка в профиле
Добавлена кнопка "История входов" в профиле пользователя (`profile_new.html`)

---

## 🚀 ИНСТРУКЦИЯ ПО НАСТРОЙКЕ

### ШАГ 1: Обновить Log Server

```bash
# На сервере log_server
cd /path/to/log_server

# Обновить main.py (уже сделано)
# Перезапустить сервис
sudo systemctl restart log-server
# или
pkill -f "uvicorn main:app"
uvicorn main:app --host 0.0.0.0 --port 8000 &
```

### ШАГ 2: Создать API ключ

```bash
# Войти в log server веб-интерфейс
# http://int.lg.wngs.site/

# Логин: admin / admin123 (или ваши учетные данные)

# Перейти в раздел API Keys
# Создать новый ключ с названием "wings-adp-main"
# Скопировать сгенерированный ключ
```

**Или через API:**
```bash
# 1. Получить JWT токен
TOKEN=$(curl -X POST http://int.lg.wngs.site/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}' \
  | jq -r '.access_token')

# 2. Создать API ключ
curl -X POST http://int.lg.wngs.site/api/admin/api-keys \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"wings-adp-main","description":"Main app API key"}'

# Сохраните полученный ключ!
```

### ШАГ 3: Настроить основное приложение

```bash
# На сервере основного приложения
cd /home/www/testnl.wngs.by

# Обновить .env
nano .env
```

Добавить/обновить:
```bash
LOG_SERVER_URL=http://int.lg.wngs.site
LOG_SERVER_API_KEY=ваш_api_ключ_из_шага_2
```

### ШАГ 4: Загрузить новые файлы

```bash
# Загрузить на сервер:
# - log_client.py
# - обновленный app.py
# - templates/login_history.html
# - обновленный templates/profile_new.html

# Установить зависимости (если нужно)
pip install requests
```

### ШАГ 5: Перезапустить приложение

```bash
# Перезапустить Flask приложение
sudo systemctl restart wings-adp
# или
pkill -f "gunicorn"
gunicorn -w 4 -b 0.0.0.0:5000 app:app &
```

### ШАГ 6: Проверить работу

```bash
# 1. Проверить доступность log server
curl http://int.lg.wngs.site/health

# 2. Проверить API с ключом
curl -H "X-API-Key: ваш_ключ" \
     "http://int.lg.wngs.site/api/logs/user/1/login-history?limit=5"

# 3. Открыть в браузере
# https://testnl.wngs.by/profile
# Нажать кнопку "История входов"
```

---

## 🧪 ТЕСТИРОВАНИЕ

### Тест 1: Проверка API log server

```python
import requests

api_key = "ваш_api_ключ"
headers = {"X-API-Key": api_key}

# Получить историю входов пользователя с ID=1
response = requests.get(
    "http://int.lg.wngs.site/api/logs/user/1/login-history",
    headers=headers,
    params={"limit": 10}
)

print(response.json())
```

### Тест 2: Проверка клиента

```python
from log_client import get_user_login_history

# Получить историю входов
history = get_user_login_history(user_id=1, limit=10)
print(f"Найдено входов: {len(history)}")

for entry in history:
    print(f"{entry['timestamp']} - {entry['ip_address']} - {entry['device_info']['browser']}")
```

### Тест 3: Проверка веб-интерфейса

1. Войти в систему как пользователь
2. Перейти в профиль
3. Нажать "История входов"
4. Проверить отображение данных

---

## 📊 СТРУКТУРА ДАННЫХ

### Формат записи истории входа

```json
{
  "id": 123,
  "timestamp": "2026-04-28T12:00:00",
  "action_type": "LOGIN",
  "action_details": "Успешный вход в систему",
  "ip_address": "192.168.1.100",
  "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36...",
  "success": true,
  "device_info": {
    "browser": "Chrome",
    "os": "Windows 10/11",
    "device": "Desktop",
    "raw": "Mozilla/5.0..."
  }
}
```

### Типы action_type для входов

- `LOGIN` - успешный вход
- `LOGIN_SUCCESS` - успешный вход (альтернативное название)
- `LOGIN_FAILED` - неудачная попытка входа
- Или любая запись с `endpoint == '/login'`

---

## 🔒 БЕЗОПАСНОСТЬ

### API ключи

- Храните API ключи в `.env`, НЕ в коде
- Используйте разные ключи для разных окружений (dev/prod)
- Регулярно ротируйте ключи
- Отзывайте скомпрометированные ключи немедленно

### Доступ к истории входов

- Обычные пользователи видят только свою историю
- Админы могут видеть историю любого пользователя
- Все запросы логируются

### Защита данных

- IP адреса хранятся для безопасности
- User-Agent парсится для удобства, но полная строка сохраняется
- Данные не удаляются автоматически (настройте retention policy)

---

## 🐛 TROUBLESHOOTING

### Проблема: "Ошибка при получении истории входов"

**Причины:**
1. Log server недоступен
2. Неверный API ключ
3. Пользователь не найден

**Решение:**
```bash
# Проверить доступность
curl http://int.lg.wngs.site/health

# Проверить API ключ
curl -H "X-API-Key: ваш_ключ" http://int.lg.wngs.site/api/logs/stats

# Проверить логи
tail -f /var/log/wings-adp/app.log
```

### Проблема: "История входов пуста"

**Причины:**
1. Логи еще не отправлялись на log server
2. Неправильный user_id или uid
3. Логи не содержат action_type='LOGIN'

**Решение:**
```bash
# Проверить наличие логов в БД log server
mysql -u user -p logs_db -e "SELECT COUNT(*) FROM logs WHERE user_id=1 AND action_type='LOGIN';"

# Проверить отправку логов из основного приложения
# В app.py должен быть вызов log_user_action_remote()
```

### Проблема: "Устройство определяется как Unknown"

**Причина:** User-Agent не распознан парсером

**Решение:** Обновить функцию `parse_user_agent()` в `log_server/main.py`

---

## 📝 TODO / УЛУЧШЕНИЯ

- [ ] Добавить фильтрацию по датам в веб-интерфейсе
- [ ] Добавить экспорт истории в CSV/PDF
- [ ] Добавить уведомления о подозрительных входах
- [ ] Добавить геолокацию по IP
- [ ] Добавить графики активности
- [ ] Добавить возможность завершить все сессии кроме текущей
- [ ] Добавить 2FA при входе с нового устройства

---

## 📚 СВЯЗАННЫЕ ФАЙЛЫ

**Log Server:**
- `log_server/main.py` - основной файл с API

**Основное приложение:**
- `log_client.py` - клиент для работы с log server
- `app.py` - добавлены роуты и API эндпоинты
- `templates/login_history.html` - страница истории входов
- `templates/profile_new.html` - обновлен профиль (добавлена кнопка)
- `.env` - добавлены переменные LOG_SERVER_URL и LOG_SERVER_API_KEY

---

**Дата создания:** 29.04.2026  
**Версия:** 1.0  
**Автор:** AI Assistant
