from flask import url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime
import random
import time

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = 'users'  # ИЗМЕНИТЬ С 'user' НА 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(200), nullable=False)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    uid = db.Column(db.String(8), unique=True, nullable=False, index=True)

    # Email fields
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    email_verified = db.Column(db.Boolean, default=False)
    verification_code = db.Column(db.String(6))
    verification_code_sent_at = db.Column(db.DateTime)
    admin_rating = db.Column(db.Integer, nullable=True)  # 1-5
    admin_comment = db.Column(db.Text, nullable=True)

    # Telegram fields
    telegram_linked = db.Column(db.Boolean, default=False)
    telegram_username = db.Column(db.String(100))
    telegram_id = db.Column(db.String(100))
    telegram_auth_date = db.Column(db.DateTime)
    telegram_photo_url = db.Column(db.String(500))
    avatar_url = db.Column(db.String(500), nullable=True)
    role = db.Column(db.String(20), default='user')
    is_banned = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False)
    deleted_at = db.Column(db.DateTime)
    deleted_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    # Profile completion
    profile_completed = db.Column(db.Boolean, default=False)
    anketa_completed = db.Column(db.Boolean, default=False)
    second_anketa_completed = db.Column(db.Boolean, default=False)
    third_anketa_completed = db.Column(db.Boolean, default=False)
    fourth_anketa_completed = db.Column(db.Boolean, default=False)
    test_completed = db.Column(db.Boolean, default=False)

    # Relationships
    anketa_responses = db.relationship('AnketaResponse', backref='user', lazy=True, cascade="all, delete-orphan")
    second_anketa_responses = db.relationship('SecondAnketaResponse', backref='user', lazy=True,
                                              cascade="all, delete-orphan")
    third_anketa_responses = db.relationship('ThirdAnketaResponse', backref='user', lazy=True,
                                             cascade="all, delete-orphan")
    fourth_anketa_responses = db.relationship('FourthAnketaResponse', backref='user', lazy=True,
                                              cascade="all, delete-orphan")
    test_attempts = db.relationship('UserTestAttempt', backref='user', lazy=True, cascade="all, delete-orphan")
    one_time_tokens = db.relationship('OneTimeToken', backref='user', lazy=True, cascade="all, delete-orphan")
    user_logs = db.relationship('UserLog', backref='user', lazy=True, cascade="all, delete-orphan")

    # @property
    # def avatar_url(self):
    #     """Свойство для получения URL аватара"""
    #     # Проверяем Telegram фото
    #     if self.telegram_photo_url:
    #         return self.telegram_photo_url
    #
    #     # Генерируем инициалы для дефолтного аватара
    #     initials = ""
    #     if self.first_name:
    #         initials += self.first_name[0]
    #     if self.last_name:
    #         initials += self.last_name[0]
    #
    #     if not initials and self.username:
    #         initials = self.username[:2].upper()
    #
    #     # Используем сервис для генерации красивого аватара по инициалам
    #     if initials:
    #         # Выбираем цвет на основе хэша username для консистентности
    #         colors = ['3498db', '2ecc71', 'e74c3c', '9b59b6', '1abc9c', 'f39c12']
    #         color_index = hash(self.username) % len(colors) if self.username else 0
    #
    #         return f"https://ui-avatars.com/api/?name={initials}&background={colors[color_index]}&color=fff&size=200&font-size=0.5&bold=true"
    #
    #     return url_for('static', filename='images/default-avatar.png', _external=True)
    def get_id(self):
        """Переопределяем метод для Flask-Login с учетом удаления"""
        if self.is_deleted:
            return None
        return str(self.id)

    def get_avatar_url(self):
        """Получает URL аватара (Telegram или дефолтный)"""
        telegram_avatar = self.get_telegram_avatar_url()
        if telegram_avatar:
            return telegram_avatar

        # Генерируем дефолтный аватар на основе имени
        return self.generate_default_avatar()

    def generate_default_avatar(self):
        """Генерирует дефолтный аватар с инициалами"""
        # Используем сервис DiceBear для генерации аватара
        initials = f"{self.first_name[0] if self.first_name else ''}{self.last_name[0] if self.last_name else ''}"
        if not initials:
            initials = self.username[:2].upper() if len(self.username) >= 2 else 'U'

        # Разные стили аватаров для разных пользователей
        styles = ['avataaars', 'micah', 'identicon', 'bottts']
        style_index = hash(self.username) % len(styles) if self.username else 0

        return f"https://api.dicebear.com/7.x/{styles[style_index]}/svg?seed={self.username or self.id}&backgroundColor=b6e3f4&text={initials}"

    def can_manage_user(self, target_user):
        """Проверяет, может ли текущий пользователь управлять целевым пользователем"""
        if not target_user:
            return False

        if self.role == 'root':
            return True
        elif self.role == 'admin':
            # Admin не может управлять другими admin и root
            # Также не может управлять собой
            return target_user.role == 'user' and target_user.id != self.id
        return False

    def can_perform_root_action(self):
        """Проверяет, может ли пользователь выполнять root-действия"""
        return self.role == 'root'

    def is_root(self):
        return self.role == 'root'

    def is_admin(self):
        return self.role in ['admin', 'root']

    def has_passed_first_stage(self):
        """Проверяет, одобрена ли основная анкета пользователя (статус stage1_passed или approved)"""
        if not self.anketa_completed:
            return False
        latest = AnketaResponse.query.filter_by(user_id=self.id).order_by(AnketaResponse.submitted_at.desc()).first()
        return latest is not None and latest.status in ['stage1_passed', 'approved']


class ServerStatus(db.Model):
    __tablename__ = 'server_status'

    id = db.Column(db.Integer, primary_key=True)

    # Статусы серверов
    main_server_status = db.Column(db.Boolean, default=True, nullable=False)
    auth_server_status = db.Column(db.Boolean, default=True, nullable=False)
    database_status = db.Column(db.Boolean, default=True, nullable=False)
    email_service_status = db.Column(db.Boolean, default=True, nullable=False)

    # Даты открытия/закрытия анкет
    anketa_one_start = db.Column(db.Date, nullable=False)
    anketa_one_stop = db.Column(db.Date, nullable=False)
    anketa_two_start = db.Column(db.Date, nullable=False)
    anketa_two_stop = db.Column(db.Date, nullable=False)
    anketa_three_start = db.Column(db.Date, nullable=False)
    anketa_three_stop = db.Column(db.Date, nullable=False)
    anketa_four_start = db.Column(db.Date, nullable=False)
    anketa_four_stop = db.Column(db.Date, nullable=False)
    anketa_five_start = db.Column(db.Date, nullable=True)
    anketa_five_stop = db.Column(db.Date, nullable=True)
    anketa_six_start = db.Column(db.Date, nullable=True)
    anketa_six_stop = db.Column(db.Date, nullable=True)

    # Системная информация
    server_version = db.Column(db.String(20), default='1.0.0')
    maintenance_mode = db.Column(db.Boolean, default=False)
    max_concurrent_users = db.Column(db.Integer, default=1000)
    current_load = db.Column(db.Integer, default=0)

    # Временные метки
    last_status_check = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ServerLog(db.Model):
    __tablename__ = 'server_logs'

    id = db.Column(db.Integer, primary_key=True)

    # Основная информация о запросе
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    method = db.Column(db.String(10), nullable=False)
    endpoint = db.Column(db.String(500), nullable=False, index=True)
    ip_address = db.Column(db.String(45), nullable=False)
    user_agent = db.Column(db.Text)

    # Информация о пользователе
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)  # ОБНОВИТЬ ССЫЛКУ
    user_role = db.Column(db.String(20), nullable=True)

    # Статус ответа
    response_status = db.Column(db.Integer, nullable=False, index=True)
    response_time = db.Column(db.Float, nullable=False)

    # Запрос
    request_headers = db.Column(db.JSON, nullable=True)
    request_body = db.Column(db.Text, nullable=True)
    request_params = db.Column(db.JSON, nullable=True)

    # Ответ
    response_headers = db.Column(db.JSON, nullable=True)
    response_body_preview = db.Column(db.String(500), nullable=True)

    # Дополнительная информация
    error_message = db.Column(db.Text, nullable=True)
    session_id = db.Column(db.String(100), nullable=True)
    content_type = db.Column(db.String(100), nullable=True)
    content_length = db.Column(db.Integer, nullable=True)


class UserLog(db.Model):
    __tablename__ = 'user_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)  # ОБНОВИТЬ ССЫЛКУ
    action_type = db.Column(db.String(50), nullable=False)
    uid = db.Column(db.String(6), nullable=True)
    action_details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def __repr__(self):
        return f'<UserLog {self.action_type} {self.created_at}>'


class AnketaResponse(db.Model):
    __tablename__ = 'anketa_responses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)  # ОБНОВИТЬ ССЫЛКУ
    response_data = db.Column(db.Text, nullable=False)
    ball = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='sent')
    rejection_reason = db.Column(db.Text)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)


class SecondAnketaResponse(db.Model):
    __tablename__ = 'second_anketa_responses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)  # ОБНОВИТЬ ССЫЛКУ
    response_data = db.Column(db.Text, nullable=False)
    ball = db.Column(db.Integer, default=0)
    ball_1 = db.Column(db.Integer, default=0)
    ball_2 = db.Column(db.Integer, default=0)
    ball_3 = db.Column(db.Integer, default=0)
    ball_4 = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='sent')
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    evaluated_at = db.Column(db.DateTime)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)


class ThirdAnketaResponse(db.Model):
    __tablename__ = 'third_anketa_responses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)  # ОБНОВИТЬ ССЫЛКУ
    response_data = db.Column(db.Text, nullable=False)
    ball = db.Column(db.Integer, default=0)
    ball_1 = db.Column(db.Integer, default=0)
    ball_2 = db.Column(db.Integer, default=0)
    ball_3 = db.Column(db.Integer, default=0)
    ball_4 = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='sent')
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    evaluated_at = db.Column(db.DateTime)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)


class FourthAnketaResponse(db.Model):
    __tablename__ = 'fourth_anketa_responses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)  # ОБНОВИТЬ ССЫЛКУ
    response_data = db.Column(db.Text, nullable=False)
    ball = db.Column(db.Integer, default=0)
    ball_1 = db.Column(db.Integer, default=0)
    ball_2 = db.Column(db.Integer, default=0)
    ball_3 = db.Column(db.Integer, default=0)
    ball_4 = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='sent')
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    evaluated_at = db.Column(db.DateTime)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)


class OneTimeToken(db.Model):
    __tablename__ = 'one_time_tokens'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)  # ОБНОВИТЬ ССЫЛКУ
    token = db.Column(db.String(32), unique=True, nullable=False, index=True)
    token_type = db.Column(db.String(20), default='anketa')
    used = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)


class Song(db.Model):
    __tablename__ = 'songs'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    artist = db.Column(db.String(200), default='Отряд "Крылья"')
    filename = db.Column(db.String(300), nullable=False)
    lyrics = db.Column(db.Text)
    status = db.Column(db.String(20), default='exclusive')
    order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)


class AudioMessage(db.Model):
    __tablename__ = 'audio_messages'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    filename = db.Column(db.String(300), nullable=False)
    description = db.Column(db.Text)
    order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)


class SupportTicket(db.Model):
    __tablename__ = 'support_tickets'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    status = db.Column(db.String(20), default='new')  # new, in_progress, closed, rejected
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    user = db.relationship('User', backref=db.backref('support_tickets', lazy=True))
    messages = db.relationship('TicketMessage', backref='ticket', lazy=True, cascade='all, delete-orphan')


class PasswordResetToken(db.Model):
    __tablename__ = 'password_reset_tokens'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    token = db.Column(db.String(100), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)


class OldPassword(db.Model):
    __tablename__ = 'old_passwords'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    password_hash = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    changed_by_admin = db.Column(db.Boolean, default=False)


class TicketMessage(db.Model):
    __tablename__ = 'ticket_messages'

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey('support_tickets.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_admin_reply = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationship
    user = db.relationship('User', backref=db.backref('ticket_messages', lazy=True))


def generate_uid():
    """Генерация 8-значного UID с временной компонентой для уменьшения коллизий"""
    timestamp_component = str(int(time.time()))[-4:]
    random_component = ''.join([str(random.randint(0, 9)) for _ in range(4)])
    return timestamp_component + random_component


def generate_verification_code():
    """Генерация 6-значного кода подтверждения"""
    return ''.join([str(random.randint(0, 9)) for _ in range(6)])


class BlockedIP(db.Model):
    __tablename__ = 'blocked_ips'

    id = db.Column(db.Integer, primary_key=True)
    ip_address = db.Column(db.String(45), nullable=False, unique=True, index=True)
    reason = db.Column(db.Text, nullable=True)
    blocked_at = db.Column(db.DateTime, default=datetime.utcnow)
    blocked_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    is_active = db.Column(db.Boolean, default=True)

    # Связи
    blocker = db.relationship('User', foreign_keys=[blocked_by])

    def __repr__(self):
        return f'<BlockedIP {self.ip_address}>'


class Invitation(db.Model):
    __tablename__ = 'invitations'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(200), nullable=False)
    max_uses = db.Column(db.Integer, default=1)  # Максимальное количество использований
    use_count = db.Column(db.Integer, default=0)  # Текущее количество использований
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True)

    # Связи
    creator = db.relationship('User', foreign_keys=[created_by])
    used_by_users = db.relationship('InvitationUsage', backref='invitation', lazy=True)


class InvitationUsage(db.Model):
    __tablename__ = 'invitation_usages'

    id = db.Column(db.Integer, primary_key=True)
    invitation_id = db.Column(db.Integer, db.ForeignKey('invitations.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    used_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Связи
    user = db.relationship('User', backref=db.backref('invitation_usages', lazy=True))


class Notification(db.Model):
    """Уведомление пользователя на сайте (колокольчик в шапке)."""
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, default='')
    link = db.Column(db.String(500), default='')      # куда ведёт клик (например /profile)
    is_read = db.Column(db.Boolean, default=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    # Связи
    user = db.relationship('User', backref=db.backref('notifications', lazy='dynamic'))


class NewsPost(db.Model):
    __tablename__ = 'news_posts'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    tag = db.Column(db.String(50), nullable=False)  # Тема/тег
    image_url = db.Column(db.String(500))  # Опциональное изображение
    author_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_published = db.Column(db.Boolean, default=True)
    views = db.Column(db.Integer, default=0)

    # Связи
    author = db.relationship('User', backref=db.backref('news_posts', lazy=True))


class Volunteer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(200), nullable=False)
    photo_url = db.Column(db.String(500))
    instagram_url = db.Column(db.String(500))
    description = db.Column(db.Text)
    shifts = db.Column(db.String(500))  # например "1 летняя 2025, 2 летняя 2025"

    def to_dict(self):
        return {
            'id': self.id,
            'full_name': self.full_name,
            'photo_url': self.photo_url,
            'instagram_url': self.instagram_url,
            'description': self.description,
            'shifts': self.shifts
        }


class GalleryPhoto(db.Model):
    __tablename__ = 'gallery_photos'
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False)
    url = db.Column(db.String(500), nullable=False)
    caption = db.Column(db.String(200))
    order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ShiftParticipant(db.Model):
    """Участники смен (кто прошел отбор и добавлен в конкретную смену)"""
    __tablename__ = 'shift_participants'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    shift_number = db.Column(db.Integer, nullable=False)  # 1 - 1 летняя, 2 - 2 летняя и т.д.
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    added_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    # Связи
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('shift_participations', lazy='dynamic'))
    adder = db.relationship('User', foreign_keys=[added_by])

    __table_args__ = (
        db.UniqueConstraint('user_id', 'shift_number', name='uq_user_shift'),
    )

    def __repr__(self):
        return f'<ShiftParticipant user={self.user_id} shift={self.shift_number}>'


class SharedReport(db.Model):
    """Одноразовые ссылки на экспорт таблиц смен"""
    __tablename__ = 'shared_reports'

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), unique=True, nullable=False, index=True)
    shift_number = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    max_uses = db.Column(db.Integer, default=1)
    use_count = db.Column(db.Integer, default=0)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    creator = db.relationship('User', foreign_keys=[created_by])

    def is_valid(self):
        return not (self.expires_at < datetime.utcnow() or self.use_count >= self.max_uses)


class ShortLink(db.Model):
    __tablename__ = 'short_links'

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(32), unique=True, nullable=False, index=True)
    original_url = db.Column(db.String(1000), nullable=False)
    password_hash = db.Column(db.String(200), nullable=True)  # хеш пароля, если установлен
    comment = db.Column(db.Text, nullable=True)  # комментарий для буферной страницы
    expires_at = db.Column(db.DateTime, nullable=True)  # если None – бессрочно
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    click_count = db.Column(db.Integer, default=0)

    creator = db.relationship('User', foreign_keys=[created_by])

    def is_expired(self):
        if self.expires_at is None:
            return False
        return datetime.utcnow() > self.expires_at

    def has_password(self):
        return self.password_hash is not None


class Session(db.Model):
    __tablename__ = 'sessions'

    id = db.Column(db.String(128), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)

    is_active = db.Column(db.Boolean, default=True)

    user = db.relationship('User', backref='sessions')


class QuestionBank(db.Model):
    __tablename__ = 'question_bank'
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    option_a = db.Column(db.String(500), nullable=False)
    option_b = db.Column(db.String(500), nullable=False)
    option_c = db.Column(db.String(500), nullable=False)
    option_d = db.Column(db.String(500), nullable=False)
    option_e = db.Column(db.String(500), nullable=True)   # добавлено
    option_f = db.Column(db.String(500), nullable=True)   # добавлено
    option_g = db.Column(db.String(500), nullable=True)   # добавлено
    correct_option = db.Column(db.String(1), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<QuestionBank {self.id}: {self.text[:50]}>'


class UserTestAttempt(db.Model):
    """Попытки прохождения теста пользователями"""
    __tablename__ = 'user_test_attempts'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    score = db.Column(db.Integer, default=0)  # 0-10
    is_finished = db.Column(db.Boolean, default=False)

    # Relationships
    answers = db.relationship('UserTestAnswer', backref='attempt', lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f'<UserTestAttempt user={self.user_id} score={self.score}>'


class UserTestAnswer(db.Model):
    """Ответы пользователя на вопросы теста"""
    __tablename__ = 'user_test_answers'

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('user_test_attempts.id'), nullable=False, index=True)
    question_id = db.Column(db.Integer, db.ForeignKey('question_bank.id'), nullable=False)
    selected_option = db.Column(db.String(1), nullable=True)  # A, B, C, D или NULL если не отвечено

    # Relationships
    question = db.relationship('QuestionBank', backref='user_answers')

    def __repr__(self):
        return f'<UserTestAnswer attempt={self.attempt_id} question={self.question_id}>'
class PreliminaryShiftParticipant(db.Model):
    """Предварительный список участников смен (до переноса в основной)"""
    __tablename__ = 'preliminary_shift_participants'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    shift_number = db.Column(db.Integer, nullable=False)
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    added_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    # Отношения
    user = db.relationship('User', foreign_keys=[user_id],
                           backref=db.backref('preliminary_shift_participations', lazy='dynamic'))
    adder = db.relationship('User', foreign_keys=[added_by])

    __table_args__ = (
        db.UniqueConstraint('user_id', 'shift_number', name='uq_preliminary_user_shift'),
    )

    def __repr__(self):
        return f'<PreliminaryParticipant user={self.user_id} shift={self.shift_number}>'