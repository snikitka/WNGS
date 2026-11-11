#!/usr/bin/env python3
"""
Скрипт для миграции таблиц с обновленными именами
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import app, db
from models import *
from sqlalchemy import inspect

def migrate_tables():
    with app.app_context():
        try:
            print("🚀 Начало миграции таблиц...")
            
            # Удаляем существующие таблицы
            print("🗑️  Удаление старых таблиц...")
            db.drop_all()
            
            # Создаем таблицы с новыми именами
            print("🔄 Создание новых таблиц...")
            db.create_all()
            
            # Создаем начальные данные для ServerStatus
            print("📊 Создание начальных данных...")
            from datetime import datetime
            from config import Config
            
            server_status = ServerStatus(
                main_server_status=True,
                auth_server_status=True,
                database_status=True,
                email_service_status=True,
                anketa_one_start=datetime.strptime(Config.ANKETA_ONE_START, '%d.%m.%Y').date(),
                anketa_one_stop=datetime.strptime(Config.ANKETA_ONE_STOP, '%d.%m.%Y').date(),
                anketa_two_start=datetime.strptime(Config.ANKETA_TWO_START, '%d.%m.%Y').date(),
                anketa_two_stop=datetime.strptime(Config.ANKETA_TWO_STOP, '%d.%m.%Y').date(),
                anketa_three_start=datetime.strptime(Config.ANKETA_THREE_START, '%d.%m.%Y').date(),
                anketa_three_stop=datetime.strptime(Config.ANKETA_THREE_STOP, '%d.%m.%Y').date(),
                anketa_four_start=datetime.strptime(Config.ANKETA_FOUR_START, '%d.%m.%Y').date(),
                anketa_four_stop=datetime.strptime(Config.ANKETA_FOUR_STOP, '%d.%m.%Y').date(),
                server_version=Config.VERSION
            )
            
            db.session.add(server_status)
            db.session.commit()
            
            print("✅ Миграция успешно завершена!")
            print("📋 Созданные таблицы:")
            
            # Получаем список таблиц через inspect (совместимо с SQLAlchemy 2.0+)
            inspector = inspect(db.engine)
            tables = inspector.get_table_names()
            for table in tables:
                print(f"   - {table}")
                
        except Exception as e:
            db.session.rollback()
            print(f"❌ Ошибка миграции: {str(e)}")
            import traceback
            traceback.print_exc()

if __name__ == '__main__':
    migrate_tables()