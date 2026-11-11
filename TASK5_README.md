# Итоговый тест (Задание 5) - Инструкция по установке

## Описание
Добавлено пятое задание — итоговый тест для волонтерского отряда «Крылья». Тест состоит из 10 случайных вопросов из банка в 50 вопросов, время прохождения — 15 минут.

## Установка

### 1. Создание таблиц в базе данных

Выполните SQL команды из файла `sql_migrations/create_test_tables.sql`:

```bash
mysql -u your_user -p your_database < sql_migrations/create_test_tables.sql
```

Или выполните команды вручную в MySQL/MariaDB:

```sql
-- Добавление поля test_completed в таблицу users
ALTER TABLE users ADD COLUMN test_completed TINYINT(1) DEFAULT 0 AFTER fourth_anketa_completed;

-- Создание таблицы банка вопросов
CREATE TABLE IF NOT EXISTS question_bank (
    id INT AUTO_INCREMENT PRIMARY KEY,
    text TEXT NOT NULL,
    option_a VARCHAR(500) NOT NULL,
    option_b VARCHAR(500) NOT NULL,
    option_c VARCHAR(500) NOT NULL,
    option_d VARCHAR(500) NOT NULL,
    correct_option CHAR(1) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Создание таблицы попыток прохождения теста
CREATE TABLE IF NOT EXISTS user_test_attempts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at DATETIME NULL,
    score INT DEFAULT 0,
    is_finished TINYINT(1) DEFAULT 0,
    INDEX idx_user_id (user_id),
    INDEX idx_started_at (started_at),
    INDEX idx_is_finished (is_finished),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Создание таблицы ответов пользователя
CREATE TABLE IF NOT EXISTS user_test_answers (
    id INT AUTO_INCREMENT PRIMARY KEY,
    attempt_id INT NOT NULL,
    question_id INT NOT NULL,
    selected_option CHAR(1) NULL,
    INDEX idx_attempt_id (attempt_id),
    INDEX idx_question_id (question_id),
    FOREIGN KEY (attempt_id) REFERENCES user_test_attempts(id) ON DELETE CASCADE,
    FOREIGN KEY (question_id) REFERENCES question_bank(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

### 2. Заполнение банка вопросов

#### Вариант A: Через Flask CLI команду (рекомендуется)

```bash
flask seed-questions
```

#### Вариант B: Через SQL файл

```bash
mysql -u your_user -p your_database < sql_migrations/seed_questions.sql
```

### 3. Настройка переменных окружения

Добавьте в `.env` файл:

```env
ANKETA_FIVE_START=01.05.2026
ANKETA_FIVE_STOP=31.05.2026
```

### 4. Перезапуск приложения

```bash
# Если используете systemd
sudo systemctl restart your_app_name

# Или просто перезапустите Flask приложение
```

## Структура файлов

### Новые файлы:
- `test_routes.py` — роуты для работы с тестом
- `seed_questions.py` — CLI команда для заполнения вопросов
- `templates/task5_test.html` — страница прохождения теста
- `templates/admin/task5_results.html` — список результатов (не используется, т.к. результаты на странице анкет)
- `templates/admin/task5_user_detail.html` — детальный просмотр результатов пользователя
- `sql_migrations/create_test_tables.sql` — SQL для создания таблиц
- `sql_migrations/seed_questions.sql` — SQL для заполнения вопросов

### Измененные файлы:
- `models.py` — добавлены модели QuestionBank, UserTestAttempt, UserTestAnswer
- `app.py` — добавлена регистрация роутов теста и CLI команд
- `admin.py` — добавлены административные роуты для просмотра результатов
- `config.py` — уже содержит ANKETA_FIVE_START и ANKETA_FIVE_STOP
- `templates/volunteer_school.html` — добавлена карточка задания 5
- `templates/admin/anketa_detail.html` — добавлен блок с результатами теста
- `templates/admin/dashboard.html` — добавлена статистика и ссылка на результаты

## Функционал

### Для пользователей:
1. Доступ к тесту открывается после выполнения заданий 1-4 и в указанные даты
2. Модальное окно с предупреждением перед началом теста
3. 10 случайных вопросов из банка
4. Таймер обратного отсчета 15 минут
5. Автоматическое завершение при истечении времени
6. Невозможность повторного прохождения
7. Результат не показывается пользователю

### Для администраторов:
1. Просмотр списка всех попыток на странице `/admin/task5`
2. Детальный просмотр результатов каждого пользователя
3. Визуализация правильных и неправильных ответов
4. Статистика по тесту в dashboard
5. Интеграция с существующей страницей проверки анкет

## API Endpoints

- `POST /api/task5/start` — начало теста
- `POST /api/task5/submit` — отправка ответов
- `POST /api/task5/expire` — завершение по истечении времени
- `GET /task5` — страница прохождения теста
- `GET /admin/task5` — список результатов (админ)
- `GET /admin/task5/<user_id>` — детали результатов пользователя (админ)

## Безопасность

- Проверка доступа на всех этапах
- Валидация времени выполнения
- Защита от повторной отправки ответов
- Проверка выполнения предыдущих заданий
- CSRF защита на всех формах

## Проверка работоспособности

1. Проверьте, что таблицы созданы:
```sql
SHOW TABLES LIKE '%test%';
SHOW TABLES LIKE 'question_bank';
```

2. Проверьте количество вопросов:
```sql
SELECT COUNT(*) FROM question_bank;
-- Должно быть 50
```

3. Проверьте доступность страницы школы волонтера:
```
http://your-domain/volunteer-school
```

4. Проверьте, что карточка задания 5 отображается

5. Для тестирования измените даты в `.env` на текущие

## Troubleshooting

### Ошибка "Table doesn't exist"
Выполните SQL команды из `sql_migrations/create_test_tables.sql`

### Ошибка "No module named 'test_routes'"
Убедитесь, что файл `test_routes.py` находится в корне проекта

### Тест не отображается
Проверьте:
- Даты в `.env` (ANKETA_FIVE_START, ANKETA_FIVE_STOP)
- Выполнены ли задания 1-4 у тестового пользователя
- Перезапущено ли приложение после изменений

### Вопросы не загружаются
Выполните команду `flask seed-questions` или SQL из `seed_questions.sql`

## Дополнительная информация

- Проходной порог не установлен (информационный тест)
- Администратор не может редактировать результаты
- Результаты автоматически подсчитываются системой
- Пользователь может пройти тест только один раз
- При перезагрузке страницы во время теста вопросы сохраняются
