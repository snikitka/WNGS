-- Очистка NULL в баллах анкет (данные импортированы без колонки ball)
UPDATE anketa_responses SET ball = 0 WHERE ball IS NULL;
UPDATE second_anketa_responses SET ball = 0 WHERE ball IS NULL;
UPDATE second_anketa_responses SET ball_1 = 0 WHERE ball_1 IS NULL;
UPDATE second_anketa_responses SET ball_2 = 0 WHERE ball_2 IS NULL;
UPDATE second_anketa_responses SET ball_3 = 0 WHERE ball_3 IS NULL;
UPDATE second_anketa_responses SET ball_4 = 0 WHERE ball_4 IS NULL;
UPDATE third_anketa_responses SET ball = 0 WHERE ball IS NULL;
UPDATE fourth_anketa_responses SET ball = 0 WHERE ball IS NULL;
SELECT COUNT(*) AS nulls_left FROM anketa_responses WHERE ball IS NULL;
