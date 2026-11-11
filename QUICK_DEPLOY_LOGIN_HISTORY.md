# БЫСТРАЯ ИНСТРУКЦИЯ: ИСТОРИЯ ВХОДОВ
## Развертывание за 5 минут

---

## ✅ ЧТО СДЕЛАНО

1. ✅ Добавлены API эндпоинты в log_server для получения логов пользователя
2. ✅ Создан клиент `log_client.py` для взаимодействия с log server
3. ✅ Добавлены API роуты в основное приложение
4. ✅ Создана страница истории входов с красивым интерфейсом
5. ✅ Добавлена кнопка "История входов" в профиль пользователя

---

## 🚀 БЫСТРОЕ РАЗВЕРТЫВАНИЕ

### 1. Обновить Log Server (1 мин)

```bash
# На сервере log_server
cd /path/to/log_server
nano main.py
# Скопировать обновленный код из D:\3333\log_server\main.py

# Перезапустить
sudo systemctl restart log-server
```

### 2. Создать API ключ (1 мин)

```bash
# Вариант А: Через веб-интерфейс
# Открыть http://int.lg.wngs.site/
# Войти: admin / admin123
# Создать API ключ

# Вариант Б: Через curl
curl -X POST http://int.lg.wngs.site/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}' > token.json

TOKEN=$(cat token.json | grep -o '"access_token":"[^"]*' | cut -d'"' -f4)

curl -X POST http://int.lg.wngs.site/api/admin/api-keys \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"wings-adp-main","description":"Main app"}' > api_key.json

# Скопировать ключ из api_key.json
```

### 3. Обновить основное приложение (2 мин)

```bash
# На сервере основного приложения
cd /home/www/testnl.wngs.by

# Загрузить файлы:
# - log_client.py (новый)
# - app.py (обновлен)
# - templates/login_history.html (новый)
# - templates/profile_new.html (обновлен)

# Обновить .env
nano .env
```

Добавить в `.env`:
```
LOG_SERVER_URL=http://int.lg.wngs.site
LOG_SERVER_API_KEY=ваш_ключ_из_шага_2
```

### 4. Перезапустить (1 мин)

```bash
sudo systemctl restart wings-adp
# или
pkill -f gunicorn && gunicorn -w 4 -b 0.0.0.0:5000 app:app &
```

### 5. Проверить (30 сек)

```bash
# Проверить API
curl -H "X-API-Key: ваш_ключ" \
     "http://int.lg.wngs.site/api/logs/user/1/login-history?limit=5"

# Открыть в браузере
# https://testnl.wngs.by/profile
# Нажать "История входов"
```

---

## 📋 ЧЕКЛИСТ

- [ ] Log server обновлен и перезапущен
- [ ] API ключ создан и скопирован
- [ ] Файлы загружены на сервер:
  - [ ] log_client.py
  - [ ] app.py (обновлен)
  - [ ] templates/login_history.html
  - [ ] templates/profile_new.html (обновлен)
- [ ] .env обновлен с LOG_SERVER_URL и LOG_SERVER_API_KEY
- [ ] Приложение перезапущено
- [ ] Проверена работа через браузер

---

## 🎯 РЕЗУЛЬТАТ

После развертывания пользователи смогут:

1. Открыть свой профиль
2. Нажать кнопку "История входов"
3. Увидеть таблицу с:
   - Датой и временем входа
   - Статусом (успешно/неудачно)
   - IP адресом
   - Типом устройства (Desktop/Mobile/Tablet)
   - Браузером (Chrome, Firefox, Safari, etc.)
   - Операционной системой (Windows, macOS, Linux, etc.)

Админы дополнительно смогут:
- Просматривать историю входов любого пользователя через API
- Использовать `/api/user/{user_id}/login-history`

---

## 🐛 ЕСЛИ ЧТО-ТО НЕ РАБОТАЕТ

### Log server недоступен
```bash
curl http://int.lg.wngs.site/health
# Должен вернуть: {"status":"healthy",...}
```

### API ключ не работает
```bash
curl -H "X-API-Key: ваш_ключ" http://int.lg.wngs.site/api/logs/stats
# Не должен вернуть 401
```

### История пуста
```bash
# Проверить логи в БД
mysql -u user -p logs_db -e "SELECT * FROM logs WHERE user_id=1 LIMIT 5;"
```

### Ошибка в браузере
```bash
# Проверить логи приложения
tail -f /var/log/wings-adp/app.log

# Проверить консоль браузера (F12)
```

---

## 📞 ПОДДЕРЖКА

Полная документация: `LOG_SERVER_INTEGRATION.md`

Файлы для загрузки:
- `D:\3333\log_client.py`
- `D:\3333\app.py` (обновлен)
- `D:\3333\templates\login_history.html`
- `D:\3333\templates\profile_new.html` (обновлен)
- `D:\3333\log_server\main.py` (обновлен)

---

**Время развертывания:** ~5 минут  
**Сложность:** Низкая  
**Требуется перезапуск:** Да
