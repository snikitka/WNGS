module.exports = {
  apps: [{
    name: 'newwngs',
    script: '/home/www/wngs.dev2go.xyz/venv/bin/gunicorn',
    interpreter: 'none',
    args: '-w 4 -b 127.0.0.1:6060 app:app',
    cwd: '/home/www/wngs.dev2go.xyz',
    env: {
      // Переменные из .env
      ANKETA_ONE_START: '04.05.2026',
      ANKETA_ONE_STOP: '19.05.2026',
      ANKETA_TWO_START: '04.05.2026',
      ANKETA_TWO_STOP: '19.05.2026',
      ANKETA_THREE_START: '05.05.2026',
      ANKETA_THREE_STOP: '19.05.2026',
      ANKETA_FOUR_START: '07.05.2026',
      ANKETA_FOUR_STOP: '19.05.2026',
      ANKETA_FIVE_START: '18.05.2026',
      ANKETA_FIVE_STOP: '19.05.2026',
      AUTH_SERVER_AVAILABLE: 'True',
      DATABASE_URL: 'sqlite:///wing_app.db',
      LOGS: 'False',

      // ВАЖНО: Замените эти значения на реальные из .env файла
      MAIL_PASSWORD: 'F8i+L]hTa6bH',
      S3_ACCESS_KEY: 'HP1DQUMHXW64HZ2EBI5K',
      S3_SECRET_KEY: 'b12M0cFLJLoXxsA2R1w8ZzupHe2em0hjdxT4ubL+',
      SECRET_KEY: '6ae5b147385a9b5197c3891ce48faa939a4f254d8ad083a8c07ec0ac39381dc1c3c03416c1fddc1b361d27171ed68099f54fd2c487bb4d6f2ba7dc783094f1f1',
      TELEGRAM_BOT_TOKEN: '7347749794:AAGfnm07N6WK-Hexsu3pJ52dsmfqVPgSy-c',
      TELEGRAM_BOT_USERNAME: 'zubrtog_bot',

      // Новые обязательные переменные для безопасности
      MYSQL_HOST: 'localhost',
      MYSQL_USER: 'bnteamby_wings_host',
      MYSQL_PASSWORD: 'azsxdcqawsed',
      MYSQL_DB: 'bnteamby_wings',
      MYSQL_PORT: '3306',

      JWT_SECRET_KEY: '6ae5b147385a9b5197c3891ce48faa939a4f254d8ad083a8c07ec0ac39381dc1c3c03416c1fddc1b361d27171ed68099f54fd2c487bb4d6f2ba7dc783094f1f1',

      MAIL_SERVER: 'smtp.hoster.by',
      MAIL_PORT: '587',
      MAIL_USE_TLS: 'True',
      MAIL_USERNAME: 'no-reply@wngs.by',
      MAIL_DEFAULT_SENDER: 'no-reply@wngs.by',
      ADMIN_EMAIL: 's.nikitko@internet.ru',

      STATUS_BOARD_PASSWORD: 'admin123',
      YANDEX_DISK_TOKEN: 'y0__xDRnvflBBj-jzogtqjrqhQQBjV94UtY-1FampRLeFZellfw6w',

      SESSION_COOKIE_SECURE: 'True',

      SERVER_ADMIN: 'Nikitko S.A.',
      SERVER_ADM_RANK: '-',
      SERVER_ADM_SHOW: 'False',
      SERVER_COMMENT: '-',
      SERVER_REASON: '403',
      SQLALCHEMY_DATABASE_URI: 'mysql+pymysql://bnteamby_wings_host:azsxdcqawsed@localhost:3306/bnteamby_wings',
      STATUS_SERVER: 'True',
      VERSION: '1.81.3-P',

      // Log Server Configuration
      LOG_SERVER_URL: 'http://int.lg.wngs.site:8000',
      LOG_SERVER_API_KEY: '82EFxb49U_s-HHkoeeyoFNW0aCrM7ZsLnteytWEQrMz1Oa9Ca2LuSG0RnoNm2egF',  // Заполните после создания API ключа на сервере логов
      LOG_BATCH_SIZE: '50',
      LOG_FLUSH_INTERVAL: '10',

      NODE_ENV: 'production'
    },
    watch: false,
    autorestart: true,
    max_memory_restart: '4G',
    error_file: '/home/www/wngs.dev2go.xyz/logs/pm2-error.log',
    out_file: '/home/www/wngs.dev2go.xyz/logs/pm2-out.log',
    log_date_format: 'YYYY-MM-DD HH:mm:ss'
  },
  {
    // RQ-воркер: обрабатывает очередь wings_tasks (task_queue.py).
    // Без него задачи queue.enqueue(...) (например, письмо о сбросе
    // пароля из админки) зависают в Redis.
    name: 'newwngs-worker',
    script: '/home/www/wngs.dev2go.xyz/venv/bin/python',
    interpreter: 'none',
    args: 'run_worker.py',
    cwd: '/home/www/wngs.dev2go.xyz',
    env: {
      NODE_ENV: 'production'
    },
    watch: false,
    autorestart: true,
    max_memory_restart: '1G',
    error_file: '/home/www/wngs.dev2go.xyz/logs/pm2-worker-error.log',
    out_file: '/home/www/wngs.dev2go.xyz/logs/pm2-worker-out.log',
    log_date_format: 'YYYY-MM-DD HH:mm:ss'
  }]
};
