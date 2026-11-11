from models import db, User, Song, AudioMessage, ServerStatus
from config import Config
import traceback

def init_db(app):
    db.init_app(app)

    with app.app_context():
        try:
            print("🔄 Создание таблиц в базе данных...")
            db.create_all()
            print("✅ Таблицы успешно созданы!")
            create_default_data()
        except Exception as e:
            print(f"❌ Ошибка при создании таблиц: {str(e)}")
            print(f"🔍 Подробности: {traceback.format_exc()}")
            raise

def create_default_data():
    try:
        # Проверяем и создаем статус сервера если нужно
        if ServerStatus.query.count() == 0:
            print("📊 Создание начального статуса сервера...")
            from datetime import datetime
            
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

        # Add sample songs
        if Song.query.count() == 0:
            print("🎵 Добавление демо-песен...")
            songs = [
                Song(
                    title="Песня 1",
                    filename="song1.mp3",
                    lyrics="Текст песни 1...",
                    status="exclusive",
                    order=1
                ),
                Song(
                    title="Песня 2",
                    filename="song2.mp3",
                    lyrics="Текст песни 2...",
                    status="available",
                    order=2
                )
            ]
            for song in songs:
                db.session.add(song)

        # Add sample audio messages
        if AudioMessage.query.count() == 0:
            print("🎧 Добавление демо-аудио сообщений...")
            messages = [
                AudioMessage(
                    title="Аудио сообщение 1",
                    filename="audio1.mp3",
                    description="Описание аудио сообщения 1",
                    order=1
                )
            ]
            for msg in messages:
                db.session.add(msg)

        db.session.commit()
        print("✅ Демо-данные успешно добавлены!")
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ Ошибка при добавлении демо-данных: {str(e)}")
        print(f"🔍 Подробности: {traceback.format_exc()}")
        raise