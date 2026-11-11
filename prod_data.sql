-- Данные из bnteamby_wings.sql (только INSERT, без DML-дампа DDL)
SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS=0;

INSERT INTO `anketa_responses` (`id`, `user_id`, `response_data`, `status`, `rejection_reason`, `submitted_at`, `ip_address`, `user_agent`) VALUES
(4, 4, '{\n  \"csrf_token\": \"ImY1YWM5NWNlNWZiN2JhZGVkNDAwMjc1ZWY4NzU4YjFkMjg5NzY4Yjci.aSwQbQ.qOd9w8UNce0aOFoIkGavzSQwnUE\",\n  \"first_name\": \"Варя\",\n  \"last_name\": \"Щёкотова\",\n  \"city\": \"Минск\",\n  \"was_in_zubrenok\": \"yes\",\n  \"zubrenok_visits\": \"7\",\n  \"previous_shifts\": \"Бла бла бла\",\n  \"telegram_nick\": \"@varvr\",\n  \"phone\": \"+375333898943\",\n  \"birth_date\": \"13.05.2005\",\n  \"full_years\": \"20\",\n  \"finished_class\": \"1\",\n  \"education_place\": \"Бгу\",\n  \"parent_name\": \"Чеб Игорь Николаевич\",\n  \"parent_phone\": \"+375296353007\",\n  \"desired_shifts\": \"5\",\n  \"second_time_shifts\": \"2\",\n  \"recommenders\": \"Игорь Чеб\",\n  \"one_time_token\": \"2bc567ea5fa54321bd679284be8b92ab\"\n}', 'sent', NULL, '2025-11-30 12:39:13', '46.53.243.200', 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_3_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.3.2 Mobile/22D82 Safari/604.1'),
(15, 7, '{\n  \"csrf_token\": \"IjI0YjEwNTQ4YTE2NTlmNjFhNTFkODA0OTdjYzRlYWIxZWZhNGJkMjgi.aV4q5A.VeqCS5CZF4fsqokkjqZegHhssuY\",\n  \"first_name\": \"Игорь\",\n  \"last_name\": \"Чеб\",\n  \"city\": \"Минск\",\n  \"was_in_zubrenok\": \"yes\",\n  \"zubrenok_visits\": \"7\",\n  \"previous_shifts\": \"Многих разных\",\n  \"telegram_nick\": \"@chebb0212\",\n  \"phone\": \"+375296353007\",\n  \"birth_date\": \"02.12.1970\",\n  \"full_years\": \"11\",\n  \"finished_class\": \"10\",\n  \"education_place\": \"Жизнь\",\n  \"parent_name\": \"Сам себе родитель\",\n  \"parent_phone\": \"+375296353007\",\n  \"desired_shifts\": \"5\",\n  \"second_time_shifts\": \"4\",\n  \"recommenders\": \"Т. В. \"\n}', 'approved', NULL, '2026-01-07 12:48:06', '37.214.70.126', 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36'),
(20, 8, '{\n  \"csrf_token\": \"ImYyY2ZkMjkyZTY4M2FlMjBlZmJkY2M5MDlhNzYxNjVlOGRiZTc1MzAi.aYCZtA.vQNRQJPuFKbmp-49ssxaBkffvGc\",\n  \"first_name\": \"кОд\",\n  \"last_name\": \"КоД\",\n  \"city\": \"Где-то в датацентре\",\n  \"was_in_zubrenok\": \"yes\",\n  \"zubrenok_visits\": \"3\",\n  \"previous_shifts\": \"1 лет\",\n  \"telegram_nick\": \"@1223\",\n  \"phone\": \"80295424631\",\n  \"birth_date\": \"05.03.2009\",\n  \"full_years\": \"16\",\n  \"finished_class\": \"111\",\n  \"education_place\": \"111\",\n  \"parent_name\": \"11111\",\n  \"parent_phone\": \"80295424631\",\n  \"desired_shifts\": \"2\",\n  \"second_time_shifts\": \"\",\n  \"recommenders\": \"1231231321232323232323232323232323232323232323232323232323232323232323232323232323232323232323\"\n}', 'sent', NULL, '2026-02-02 15:34:57', '185.136.159.181', 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1'),
(29, 1, '{\n  \"csrf_token\": \"ImE5MDEzNjVjMWVmZTAyMTgxYTgzZGM4NzMxNGRhZDZkNWQwMGUxYTci.aZs8ow.vlnPkijR3h8GKcpQ3iMvJzftGmM\",\n  \"first_name\": \"Сергей\",\n  \"last_name\": \"Никитко\",\n  \"city\": \"Датацентр\",\n  \"was_in_zubrenok\": \"no\",\n  \"zubrenok_visits\": \"\",\n  \"previous_shifts\": \"\",\n  \"telegram_nick\": \"@sergei_nikitka\",\n  \"phone\": \"80295424631\",\n  \"birth_date\": \"05.03.2009\",\n  \"full_years\": \"16\",\n  \"finished_class\": \"111\",\n  \"education_place\": \"111\",\n  \"parent_name\": \"1\",\n  \"parent_phone\": \"80295424631\",\n  \"desired_shifts\": \"2\",\n  \"second_time_shifts\": \"\",\n  \"recommenders\": \"\"\n}', 'sent', NULL, '2026-02-22 20:28:19', '128.65.57.194', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36');

INSERT INTO `audio_messages` (`id`, `title`, `filename`, `description`, `order`, `is_active`) VALUES
(1, 'Аудио сообщение 1', 'audio1.mp3', 'Описание аудио сообщения 1', 1, 1);

INSERT INTO `invitations` (`id`, `code`, `password_hash`, `max_uses`, `use_count`, `created_by`, `created_at`, `expires_at`, `is_active`) VALUES
(3, 'WINGS2026', 'pbkdf2:sha256:600000$SHn9bzCSKwZONpdX$ff2fd66b93e58beb92fe1eb9c696c4c6346f8ff4f9a67ee6a594a76f40c6cf72', 1, 1, 1, '2025-12-08 18:20:33', '2025-12-09 18:20:33', 0),
(4, 'WINGS20261', 'pbkdf2:sha256:600000$G3ZPKeKbIzupnaLG$72fbda258f60019ea89df2f3ecc85e5d4eb0601a888f04824e3ab5e3659774f2', 1, 1, 1, '2025-12-08 18:52:36', '2026-01-07 18:52:36', 0);

INSERT INTO `invitation_usages` (`id`, `invitation_id`, `user_id`, `used_at`) VALUES
(1, 3, 1, '2025-12-08 18:29:49'),
(2, 4, 1, '2025-12-08 18:52:59');

INSERT INTO `news_posts` (`id`, `title`, `content`, `tag`, `image_url`, `author_id`, `created_at`, `updated_at`, `is_published`, `views`) VALUES
(6, 'Тест заголовок', 'ТЕСТОВЫЙ ТЕЕКСТ', 'Тест тег', '/static/images/1.png', 1, '2025-12-08 19:38:54', '2026-01-29 18:45:25', 1, 23),
(7, 'Сайт запущен!', 'Тест', 'Сайт', '/static/images/1.png', 1, '2026-01-19 14:30:22', '2026-02-18 04:15:21', 1, 15);

INSERT INTO `old_passwords` (`id`, `user_id`, `password_hash`, `created_at`, `changed_by_admin`) VALUES
(1, 1, 'pbkdf2:sha256:600000$dMuKztzqvSRLi5Aq$d2f6a78806a7a6cf013d78965946144e1f4a320d9ea78d4faf811119a703ee11', '2025-11-28 20:59:29', 0),
(2, 1, 'pbkdf2:sha256:600000$dMuKztzqvSRLi5Aq$d2f6a78806a7a6cf013d78965946144e1f4a320d9ea78d4faf811119a703ee11', '2025-12-01 19:44:32', 0),
(3, 1, 'pbkdf2:sha256:600000$EJOGaqbvUSZxIwas$257326d91f0f2ee43989fab04eb145a640a46d99a3c2858f3d43937bed32f530', '2025-12-23 14:00:33', 0),
(4, 1, 'pbkdf2:sha256:600000$rW4rXgmPCsDlfAEy$3f6608eb3f3fbe9a75d8377595f8174e7cea31c0d21e89423379b123f29292a5', '2025-12-23 14:00:52', 0);

INSERT INTO `one_time_tokens` (`id`, `user_id`, `token`, `token_type`, `used`, `created_at`, `expires_at`) VALUES
(16, 4, '2bc567ea5fa54321bd679284be8b92ab', 'anketa', 1, '2025-11-30 09:37:49', '2025-12-01 12:37:49'),
(103, 4, '02728ffc16bc476eb99ad399d126bd55', 'second_anketa', 0, '2025-12-21 12:57:40', '2025-12-22 15:57:40'),
(104, 4, '5ad8392c992042889d31128ad228ee79', 'third_anketa', 0, '2025-12-21 12:58:01', '2025-12-22 15:58:01'),
(105, 4, '85802da5d2e244a888bc13dbc2769d5a', 'fourth_anketa', 0, '2025-12-21 12:58:28', '2025-12-22 15:58:28'),
(124, 7, '47d6f66b4c884073acaed76375f4ebac', 'anketa', 1, '2026-01-07 09:44:03', '2026-01-08 12:44:03'),
(140, 8, 'a1f58046912246459781a074c42d0b27', 'anketa', 1, '2026-02-02 12:33:55', '2026-02-03 15:33:55'),
(162, 1, 'ed5f53a1eb414f3c896cd3e555cf97d8', 'anketa', 1, '2026-02-22 17:28:03', '2026-02-23 20:28:03'),
(163, 1, '91a80de1d98042cc87846097d9cff69d', 'second_anketa', 0, '2026-02-23 19:47:37', '2026-02-24 22:47:37'),
(164, 7, '04efd126283a460aad85902fa4f47a03', 'second_anketa', 0, '2026-02-25 13:34:04', '2026-02-26 16:34:04');

INSERT INTO `password_reset_tokens` (`id`, `user_id`, `token`, `created_at`, `expires_at`, `used`) VALUES
(1, 1, 'e00715ec-2cee-4cbe-95a0-2aec4e932cb4', '2025-12-01 19:43:56', '2025-12-02 19:43:56', 1),
(24, 8, '3451327f-0cd2-44eb-848e-278a2b036e8a', '2026-02-02 18:39:14', '2026-02-03 18:39:14', 0),
(26, 1, '62833570-e9ea-4257-b3cc-138408f5450d', '2026-02-23 19:48:26', '2026-02-24 19:48:26', 0);

SET FOREIGN_KEY_CHECKS=1;
