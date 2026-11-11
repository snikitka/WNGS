module.exports = {
  apps: [
    {
      name: 'wings-fastapi',
      script: '/home/www/testnl.wngs.by/venv/bin/uvicorn',
      interpreter: 'none',
      args: 'fastapi_wings.main_new:app --host 127.0.0.1 --port 8000 --workers 8 --loop uvloop --http httptools',
      cwd: '/home/www/testnl.wngs.by',
      env: {
        // Database
        MAIN_DB_HOST: 'localhost',
        MAIN_DB_USER: 'bnteamby_wings_host',
        MAIN_DB_PASSWORD: 'azsxdcqawsed',
        MAIN_DB_NAME: 'bnteamby_wings',
        MAIN_DB_PORT: '3306',

        // JWT
        JWT_SECRET_KEY: '6ae5b147385a9b5197c3891ce48faa939a4f254d8ad083a8c07ec0ac39381dc1c3c03416c1fddc1b361d27171ed68099f54fd2c487bb4d6f2ba7dc783094f1f1',
        JWT_ACCESS_TOKEN_EXPIRE_MINUTES: '10080', // 7 дней

        // Redis
        REDIS_URL: 'redis://127.0.0.1:6379/0',

        // Email
        MAIL_SERVER: 'smtp.hoster.by',
        MAIL_PORT: '587',
        MAIL_USE_TLS: 'True',
        MAIL_USERNAME: 'no-reply@wngs.by',
        MAIL_PASSWORD: 'F8i+L]hTa6bH',
        MAIL_DEFAULT_SENDER: 'no-reply@wngs.by',
        ADMIN_EMAIL: 's.nikitko@internet.ru',

        // S3
        S3_ACCESS_KEY: 'HP1DQUMHXW64HZ2EBI5K',
        S3_SECRET_KEY: 'b12M0cFLJLoXxsA2R1w8ZzupHe2em0hjdxT4ubL+',

        // Telegram
        TELEGRAM_BOT_TOKEN: '7347749794:AAGfnm07N6WK-Hexsu3pJ52dsmfqVPgSy-c',
        TELEGRAM_BOT_USERNAME: 'zubrtog_bot',

        // Dates
        ANKETA_ONE_START: '22.04.2026',
        ANKETA_ONE_STOP: '15.05.2026',
        ANKETA_TWO_START: '22.04.2026',
        ANKETA_TWO_STOP: '15.05.2026',
        ANKETA_THREE_START: '22.04.2026',
        ANKETA_THREE_STOP: '25.05.2026',
        ANKETA_FOUR_START: '22.04.2026',
        ANKETA_FOUR_STOP: '25.05.2026',

        // Shifts
        SHIFT_1_START: '2026-05-30',
        SHIFT_1_END: '2026-06-16',
        SHIFT_2_START: '2026-06-18',
        SHIFT_2_END: '2026-07-05',
        SHIFT_3_START: '2026-07-07',
        SHIFT_3_END: '2026-07-24',
        SHIFT_4_START: '2026-07-26',
        SHIFT_4_END: '2026-08-12',
        SHIFT_5_START: '2026-08-14',
        SHIFT_5_END: '2026-08-30',
        PRICE_PER_DAY: '136.05',

        // Other
        VERSION: '2.0.0',
        NODE_ENV: 'production',
        PYTHONUNBUFFERED: '1'
      },
      watch: false,
      autorestart: true,
      max_memory_restart: '2G',
      instances: 1,
      exec_mode: 'fork',
      error_file: '/home/www/testnl.wngs.by/logs/fastapi-error.log',
      out_file: '/home/www/testnl.wngs.by/logs/fastapi-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss',
      merge_logs: true,

      // Graceful shutdown
      kill_timeout: 5000,
      wait_ready: true,
      listen_timeout: 10000
    },

    // Celery worker для фоновых задач
    {
      name: 'wings-celery',
      script: '/home/www/testnl.wngs.by/venv/bin/celery',
      interpreter: 'none',
      args: '-A fastapi_wings.celery_app worker --loglevel=info --concurrency=4',
      cwd: '/home/www/testnl.wngs.by',
      env: {
        REDIS_URL: 'redis://127.0.0.1:6379/0',
        MAIN_DB_HOST: 'localhost',
        MAIN_DB_USER: 'bnteamby_wings_host',
        MAIN_DB_PASSWORD: 'azsxdcqawsed',
        MAIN_DB_NAME: 'bnteamby_wings',
        MAIN_DB_PORT: '3306',
        MAIL_SERVER: 'smtp.hoster.by',
        MAIL_PORT: '587',
        MAIL_USERNAME: 'no-reply@wngs.by',
        MAIL_PASSWORD: 'F8i+L]hTa6bH',
      },
      watch: false,
      autorestart: true,
      max_memory_restart: '1G',
      error_file: '/home/www/testnl.wngs.by/logs/celery-error.log',
      out_file: '/home/www/testnl.wngs.by/logs/celery-out.log',
    }
  ]
};
