# Быстрое развертывание Telegram уведомлений

## Шаг 1: Создать Telegram бота (5 минут)

1. Открыть [@BotFather](https://t.me/BotFather)
2. Отправить `/newbot`
3. Ввести имя бота (например: "Wings Notifications")
4. Ввести username бота (например: "wings_notify_bot")
5. Скопировать токен (формат: `123456789:ABCdefGHIjklMNOpqrsTUVwxyz`)

## Шаг 2: Настроить log server (2 минуты)

### 2.1 Обновить файлы

```bash
# Загрузить обновленный main.py на сервер
scp D:\3333\log_server\main.py root@server:/path/to/log_server/
```

### 2.2 Добавить переменную окружения

```bash
# Открыть .env файл log server
nano /path/to/log_server/.env

# Добавить строку
TELEGRAM_BOT_TOKEN=ВАШ_ТОКЕН_БОТА
```

### 2.3 Установить зависимость

```bash
cd /path/to/log_server
source venv/bin/activate
pip install httpx
```

### 2.4 Перезапустить log server

```bash
sudo systemctl restart log-server
sudo systemctl status log-server
```

## Шаг 3: Обновить основное приложение (2 минуты)

### 3.1 Загрузить файлы

```bash
# Обновить log_client.py
scp D:\3333\log_client.py root@server:/home/www/testnl.wngs.by/

# Обновить auth.py
scp D:\3333\auth.py root@server:/home/www/testnl.wngs.by/
```

### 3.2 Перезапустить приложение

```bash
sudo systemctl restart wings-adp
sudo systemctl status wings-adp
```

## Шаг 4: Тестирование (3 минуты)

### 4.1 Начать диалог с ботом

1. Найти бота в Telegram по username
2. Отправить `/start`

### 4.2 Узнать свой chat_id

Отправить боту любое сообщение, затем открыть:
```
https://api.telegram.org/bot<ВАШ_ТОКЕН>/getUpdates
```

Найти `"chat":{"id":123456789}` - это ваш chat_id

### 4.3 Тест через curl

```bash
curl -X POST http://int.lg.wngs.site/api/notifications/login \
  -H "X-API-Key: ВАШ_API_КЛЮЧ" \
  -H "Content-Type: application/json" \
  -d '{
    "telegram_chat_id": "ВАШ_CHAT_ID",
    "user_name": "test",
    "ip_address": "127.0.0.1"
  }'
```

Должно прийти уведомление в Telegram.

### 4.4 Тест через приложение

1. Войти в профиль на сайте с root аккаунтом
2. Привязать Telegram (если еще не привязан)
3. Выйти из системы
4. Войти снова
5. Проверить Telegram - должно прийти уведомление

**Важно:** Уведомления получают только пользователи с ролью `root`

## Проверка логов

### Log server
```bash
sudo journalctl -u log-server -f
```

### Основное приложение
```bash
sudo journalctl -u wings-adp -f
```

## Типичные проблемы

### Уведомление не приходит

**Причина 1:** Пользователь не начал диалог с ботом
- Решение: Отправить `/start` боту

**Причина 2:** Неверный chat_id
- Решение: Проверить chat_id через getUpdates

**Причина 3:** Неверный токен бота
- Решение: Проверить TELEGRAM_BOT_TOKEN в .env

**Причина 4:** Telegram не привязан
- Решение: Привязать Telegram в профиле

**Причина 5:** Пользователь не имеет роль root
- Решение: Уведомления отправляются только root пользователям

### Ошибка "Telegram bot token not configured"

```bash
# Проверить .env
cat /path/to/log_server/.env | grep TELEGRAM

# Добавить если отсутствует
echo "TELEGRAM_BOT_TOKEN=ваш_токен" >> /path/to/log_server/.env

# Перезапустить
sudo systemctl restart log-server
```

### Ошибка "Failed to send Telegram message"

```bash
# Проверить доступность Telegram API
curl https://api.telegram.org/bot<ТОКЕН>/getMe

# Должен вернуть информацию о боте
```

## Файлы для загрузки

### Log Server:
- `log_server/main.py` - обновленный файл с эндпоинтами уведомлений

### Основное приложение:
- `log_client.py` - обновленный клиент с функцией send_login_notification()
- `auth.py` - обновленный модуль с вызовами уведомлений

### Документация:
- `TELEGRAM_NOTIFICATIONS.md` - полная документация
- `DEPLOY_TELEGRAM_NOTIFICATIONS.md` - эта инструкция

## Итого времени: ~10 минут

✅ Готово к развертыванию!

---

**Дата:** 29.04.2026  
**Версия:** 1.0
