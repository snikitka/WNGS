module.exports = {
  apps: [{
    name: 'wngs_beta',
    script: '/home/www/testnl.wngs.by/venv/bin/gunicorn',
    interpreter: 'none',
    args: '-w 4 -b 127.0.0.1:5001 app:app',
    cwd: '/home/www/testnl.wngs.by',
    env: {
      // Переменные из .env
      ANKETA_ONE_START: '22.02.2026',
      ANKETA_ONE_STOP: '24.04.2026',
      ANKETA_TWO_START: '22.02.2026',
      ANKETA_TWO_STOP: '24.04.2026',
      ANKETA_THREE_START: '22.01.2026',
      ANKETA_THREE_STOP: '15.05.2026',
      ANKETA_FOUR_START: '22.02.2026',
      ANKETA_FOUR_STOP: '15.05.2026',
      AUTH_SERVER_AVAILABLE: 'True',
      DATABASE_URL: 'sqlite:///wing_app.db',
      LOGS: 'False',
      MAIL_PASSWORD: 'F8i+L]hTa6bH',
      S3_ACCESS_KEY: 'HP1DQUMHXW64HZ2EBI5K',
      S3_SECRET_KEY: 'b12M0cFLJLoXxsA2R1w8ZzupHe2em0hjdxT4ubL+',
      SECRET_KEY: '6ae5b147385a9b5197c3891ce48faa939a4f254d8ad083a8c07ec0ac39381dc1c3c03416c1fddc1b361d27171ed68099f54fd2c487bb4d6f2ba7dc783094f1f1',
      SERVER_ADMIN: 'Nikitko S.A.',
      SERVER_ADM_RANK: '-',
      SERVER_ADM_SHOW: 'False',
      SERVER_COMMENT: '-',
      SERVER_REASON: '403',
      SQLALCHEMY_DATABASE_URI: 'mysql+pymysql://bnteamby_wings_host:azsxdcqawsed@localhost:3306/bnteamby_wings',
      STATUS_SERVER: 'True',
      TELEGRAM_BOT_TOKEN: '7347749794:AAGfnm07N6WK-Hexsu3pJ52dsmfqVPgSy-c',
      TELEGRAM_BOT_USERNAME: 'zubrtog_bot',
      VERSION: '1.3.6 Beta 2',

      NODE_ENV: 'production'
    },
    watch: false,
    autorestart: true,
    max_memory_restart: '1G',
    error_file: '/home/www/testnl.wngs.by/logs/pm2-error.log',
    out_file: '/home/www/testnl.wngs.by/logs/pm2-out.log',
    log_date_format: 'YYYY-MM-DD HH:mm:ss'
  }]
};
