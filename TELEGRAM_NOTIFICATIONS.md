# Telegram уведомления о входе в систему

## Описание

Система автоматически отправляет уведомления в Telegram пользователям при каждом входе в аккаунт. Это повышает безопасность и позволяет пользователям отслеживать активность своего аккаунта.

## Архитектура

```
┌─────────────────┐         ┌──────────────┐         ┌─────────────────┐
│  Wings App      │────────>│  Log Server  │────────>│  Telegram Bot   │
│  (auth.py)      │  POST   │  (main.py)   │  API    │  API            │
└─────────────────┘         └──────────────┘         └─────────────────┘
```

## Компоненты

### 1. Log Server (log_server/main.py)

Добавлены новые эндпоинты:

#### POST /api/notifications/telegram
Отправка произвольного уведомления в Telegram

**Параметры:**
```json
{
  "chat_id": "123456789",
  "message": "Текст сообщения",
  "parse_mode": "HTML"
}
```

#### POST /api/notifications/login
Отправка уведомления о входе в систему

**Параметры:**
```json
{
  "telegram_chat_id": "123456789",
  "user_name": "john_doe",
  "user_id": 123,
  "uid": "ABC123",
  "ip_address": "192.168.1.1",
  "device_info": {
    "browser": "Chrome",
    "os": "Windows 10/11",
    "device": "Desktop"
  },
  "timestamp": "29.04.2026 12:00:00"
}
```

**Формат уведомления:**
```
🔐 Вход в систему Wings

👤 Пользователь: john_doe
🆔 UID: ABC123
🕐 Время: 29.04.2026 12:00:00
🌐 IP адрес: 192.168.1.1
💻 Устройство: Desktop
🌍 Браузер: Chrome
⚙️ ОС: Windows 10/11

Если это были не вы, немедленно смените пароль!
```

### 2. Log Client (log_client.py)

Добавлены новые функции:

#### send_login_notification()
```python
from log_client import send_login_notification

send_login_notification(
    telegram_chat_id="123456789",
    user_name="john_doe",
    user_id=123,
    uid="ABC123",
    ip_address="192.168.1.1",
    user_agent="Mozilla/5.0..."
)
```

#### parse_user_agent_simple()
Парсит User-Agent для определения браузера, ОС и типа устройства

### 3. Auth Module (auth.py)

Уведомления отправляются в двух местах:

1. **Обычный вход (логин/пароль)** - строка ~214
2. **Вход через Telegram Widget** - строка ~397

## Настройка

### 1. Создать Telegram бота

1. Открыть [@BotFather](https://t.me/BotFather) в Telegram
2. Отправить команду `/newbot`
3. Следовать инструкциям
4. Получить токен бота (например: `123456789:ABCdefGHIjklMNOpqrsTUVwxyz`)

### 2. Настроить переменные окружения

В `.env` файле log server добавить:

```bash
TELEGRAM_BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
```

### 3. Установить зависимости

```bash
pip install httpx
```

### 4. Перезапустить log server

```bash
sudo systemctl restart log-server
```

## Как это работает

1. Пользователь входит в систему (обычный вход или через Telegram)
2. После успешной аутентификации проверяется наличие `user.telegram_id` и `user.role == 'root'`
3. Если Telegram привязан И пользователь имеет роль root, вызывается `send_login_notification()`
4. Функция парсит User-Agent и формирует данные
5. Отправляется POST запрос на log server `/api/notifications/login`
6. Log server формирует красивое сообщение с эмодзи
7. Сообщение отправляется через Telegram Bot API
8. Root пользователь получает уведомление в Telegram

## Требования

- У пользователя должен быть привязан Telegram аккаунт (`user.telegram_id` не пустой)
- **Пользователь должен иметь роль `root`** (`user.role == 'root'`)
- Log server должен быть настроен с `TELEGRAM_BOT_TOKEN`
- Пользователь должен начать диалог с ботом (отправить `/start`)

## Безопасность

- API ключ требуется для всех запросов к log server
- Токен бота хранится в переменных окружения
- Уведомления отправляются только владельцу аккаунта
- В случае ошибки отправки уведомления, вход все равно выполняется

## Тестирование

### 1. Проверить эндпоинт напрямую

```bash
curl -X POST http://int.lg.wngs.site/api/notifications/login \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "telegram_chat_id": "123456789",
    "user_name": "test_user",
    "ip_address": "192.168.1.1",
    "device_info": {
      "browser": "Chrome",
      "os": "Windows 10/11",
      "device": "Desktop"
    }
  }'
```

### 2. Проверить через приложение

1. Привязать Telegram аккаунт в профиле
2. Выйти из системы
3. Войти снова
4. Проверить Telegram - должно прийти уведомление

## Отладка

### Проверить логи log server

```bash
sudo journalctl -u log-server -f
```

### Проверить логи основного приложения

```bash
sudo journalctl -u wings-adp -f
```

### Типичные ошибки

**"Telegram bot token not configured"**
- Не установлена переменная `TELEGRAM_BOT_TOKEN` в .env

**"Failed to send Telegram message"**
- Неверный токен бота
- Пользователь не начал диалог с ботом
- Неверный chat_id

**"Failed to send login notification"**
- Log server недоступен
- Неверный API ключ
- Проблемы с сетью

## API Reference

### Pydantic Models

```python
class TelegramNotification(BaseModel):
    chat_id: str
    message: str
    parse_mode: Optional[str] = "HTML"

class LoginNotification(BaseModel):
    telegram_chat_id: str
    user_name: str
    user_id: Optional[int] = None
    uid: Optional[str] = None
    ip_address: Optional[str] = None
    device_info: Optional[Dict[str, str]] = None
    timestamp: Optional[str] = None
```

## Будущие улучшения

- [ ] Настройка уведомлений (включить/выключить)
- [ ] Уведомления о подозрительной активности
- [ ] Уведомления о смене пароля
- [ ] Уведомления о новых устройствах
- [ ] Геолокация по IP адресу
- [ ] История уведомлений
- [ ] Кнопки быстрых действий в уведомлениях

## Дата создания

29.04.2026

## Версия

1.0
