from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SelectField, SubmitField, SelectMultipleField, RadioField
from wtforms.validators import DataRequired, Length, EqualTo, ValidationError, Email, Regexp, URL
from models import User
from config import Config
from wtforms import StringField, TextAreaField, SelectField, RadioField, SubmitField, BooleanField
from wtforms.validators import DataRequired, Length, Optional
from flask_wtf.file import FileField, FileAllowed

class AdminLoginForm(FlaskForm):
    """Форма входа администратора"""
    username = StringField('Логин', validators=[
        DataRequired(message='Введите логин'),
        Length(min=3, max=50, message='Логин должен быть от 3 до 50 символов')
    ])

    password = PasswordField('Пароль', validators=[
        DataRequired(message='Введите пароль'),
        Length(min=6, max=100, message='Пароль должен быть от 6 до 100 символов')
    ])

    submit = SubmitField('Войти')
class RegistrationForm(FlaskForm):
    username = StringField('Имя пользователя', validators=[
        DataRequired(),
        Length(min=3, max=80),
        Regexp('^[a-zA-Z0-9_]+$', message='Можно использовать только английские буквы, цифры и символ _')
    ])
    email = StringField('Email', validators=[
        DataRequired(),
        Email(),
        Length(max=120)
    ])
    password = PasswordField('Пароль', validators=[
        DataRequired(),
        Length(min=6)
    ])
    confirm_password = PasswordField('Подтвердите пароль', validators=[
        DataRequired(),
        EqualTo('password')
    ])
    first_name = StringField('Имя', validators=[DataRequired()])
    last_name = StringField('Фамилия', validators=[DataRequired()])
    city = SelectField('Город/Область', choices=[
        (city, city) for city in Config.CITIES
    ], validators=[DataRequired()])

    # Новое поле для согласия на обработку данных
    privacy_policy = BooleanField(
        'Я согласен c Политикой обработки персональных данных и принимаю Согласие на обработку персональных данных',
        validators=[DataRequired(message='Необходимо согласие c Политикой обработки персональных данных и принятие Согласия на обработку персональных данных')]
    )

    submit = SubmitField('Зарегистрироваться')

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data).first()
        if user:
            raise ValidationError('Это имя пользователя уже занято.')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data).first()
        if user:
            raise ValidationError('Этот email уже используется.')


class LoginForm(FlaskForm):
    username = StringField('Имя пользователя', validators=[DataRequired()])
    password = PasswordField('Пароль', validators=[DataRequired()])
    submit = SubmitField('Войти')


class EmailVerificationForm(FlaskForm):
    verification_code = StringField('Код подтверждения', validators=[
        DataRequired(),
        Length(min=6, max=6, message='Код должен содержать 6 цифр')
    ])
    submit = SubmitField('Подтвердить email')


class CustomAnketaForm(FlaskForm):
    # Эти поля будут заполнены автоматически из профиля
    first_name = StringField('Имя', render_kw={'readonly': True})
    last_name = StringField('Фамилия', render_kw={'readonly': True})
    city = StringField('Город/Область', render_kw={'readonly': True})

    # Основные поля анкеты
    was_in_zubrenok = RadioField(
        'Были ли Вы в "Зубрёнке" ранее?',
        choices=[('yes', 'Да'), ('no', 'Нет')],
        validators=[DataRequired()],
        default='no'
    )

    zubrenok_visits = SelectField(
        'Сколько раз Вы были в "Зубрёнке"?',
        choices=[
            ('', 'Выберите количество'),
            ('1', '1 раз'),
            ('2', '2 раза'),
            ('3', '3 раза'),
            ('4', '4 раза'),
            ('5', '5 раз'),
            ('6', '6 раз'),
            ('7', '7 и более')
        ],
        validators=[Optional()]
    )

    education_place = SelectField(
        'Место обучения',
        choices=[
            ('', 'Выберите место обучения'),
            ('school', 'Школа'),
            ('gymnasium', 'Гимназия'),
            ('college', 'Колледж'),
            ('university', 'Университет'),
            ('licei', 'Лицей')
        ],
        validators=[DataRequired()]
    )


    # Новые поля
    telegram_nick = StringField('Ник в Telegram', validators=[
        DataRequired(),
        Length(max=100)
    ], render_kw={'placeholder': '@username'})

    phone = StringField('Номер телефона', validators=[
        DataRequired(),
        Length(max=20)
    ])

    birth_date = StringField('Дата рождения', validators=[
        DataRequired()
    ], render_kw={'placeholder': 'ДД.ММ.ГГГГ'})

    full_years = StringField('Полных лет', validators=[
        DataRequired()
    ])

    # Изменено на текстовое поле
    finished_class = StringField('Класс (который закончили)', validators=[
        DataRequired(),
        Length(max=50)
    ], render_kw={'placeholder': 'Например: 10 класс'})

    parent_name = StringField('ФИО родителя', validators=[
        DataRequired(),
        Length(max=200)
    ])

    parent_phone = StringField('Номер телефона родителя', validators=[
        DataRequired(),
        Length(max=20)
    ])

    # Изменено на RadioField для одиночного выбора
    desired_shifts = RadioField(
        'На какую смену хотите *',
        choices=[
            ('1', '1 смена'),
            ('2', '2 смена'),
            ('3', '3 смена'),
            ('4', '4 смена'),
            ('5', '5 смена')
        ],
        validators=[DataRequired()]
    )

    # Изменено на RadioField для одиночного выбора
    second_time_shifts = RadioField(
        'Если вы хотите второй раз, то на какую смену',
        choices=[
            ('', '-'),
            ('1', '1 смена'),
            ('2', '2 смена'),
            ('3', '3 смена'),
            ('4', '4 смена'),
            ('5', '5 смена')
        ],
        validators=[Optional()]
    )

    previous_shifts = StringField('На каких сменах вы были?', render_kw={
        'placeholder': 'Пример: 5 летняя, 3 летняя'
    })

    recommenders = TextAreaField('Есть ли вожатые или волонтеры, которые могут вас порекомендовать?', render_kw={
        'rows': 3,
        'placeholder': 'Укажите имя, фамилию вожатых. Если волонтер, то укажите ник в TG'
    })
    submit = SubmitField('Отправить анкету')


class SecondAnketaForm(FlaskForm):
    characteristic_url = StringField(
        'Ссылка на характеристику с Яндекс.Диска или Google Диска',
        validators=[
            DataRequired(message='Обязательно укажите ссылку на характеристику'),
            Length(max=500, message='Ссылка слишком длинная')
        ],
        render_kw={
            'placeholder': 'https://disk.yandex.ru/i/... или https://drive.google.com/file/d/...'
        }
    )

    diplomas_url = StringField(
        'Ссылка на дипломы/награды (необязательно)',
        validators=[
            Optional(),
            Length(max=500, message='Ссылка слишком длинная')
        ],
        render_kw={
            'placeholder': 'https://disk.yandex.ru/i/... или https://drive.google.com/file/d/...'
        }
    )

    volunteer_activity = TextAreaField(
        'Опишите свою волонтёрскую деятельность вне центра',
        validators=[
            DataRequired(message='Опишите вашу волонтёрскую деятельность'),
            Length(min=10, max=2000, message='Текст должен быть от 10 до 2000 символов')
        ],
        render_kw={
            'rows': 6,
            'placeholder': 'Расскажите, где и как вы занимались волонтёрством (не в "Зубрёнке")...'
        }
    )

    submit = SubmitField('Отправить первое задание')

class ThirdAnketaForm(FlaskForm):  # Новая форма для третьей анкеты
    question_1 = TextAreaField(
        'Вопрос 1: ТЕКСТ',
        validators=[
            DataRequired(),
            Length(min=10, max=500, message='Ответ должен содержать от 10 до 500 символов')
        ],
        render_kw={
            'rows': 4,
            'placeholder': 'ТЕКСТ'
        }
    )

    question_2 = TextAreaField(
        'Вопрос 2: ТЕКСТ',
        validators=[
            DataRequired(),
            Length(min=10, max=500, message='Ответ должен содержать от 10 до 500 символов')
        ],
        render_kw={
            'rows': 4,
            'placeholder': 'ТЕКСТ'
        }
    )

    question_3 = TextAreaField(
        'Вопрос 3: ТЕКСТ',
        validators=[
            DataRequired(),
            Length(min=10, max=500, message='ТЕКСТ')
        ],
        render_kw={
            'rows': 4,
            'placeholder': 'ТЕКСТ'
        }
    )

    question_4 = TextAreaField(
        'Вопрос 4: ТЕКСТ',
        validators=[
            DataRequired(),
            Length(min=10, max=500, message='Ответ должен содержать от 10 до 500 символов')
        ],
        render_kw={
            'rows': 4,
            'placeholder': 'ТЕКСТ'
        }
    )

    submit = SubmitField('Отправить третью анкету')


class FourthAnketaForm(FlaskForm):  # Новая форма для четвертой анкеты (сочинение)
    essay = TextAreaField(
        'Вам необходимо написать сценарий проведения вечернего огонька для самых маленьких ребят-зубрят (6-9 лет).',
        validators=[
            DataRequired(),
            Length(min=10, max=5000, message='Ответ должен содержать от 10 до 5000 символов')
        ],
        render_kw={
            'rows': 12,
            'placeholder': 'ТЕКСТ'
        }
    )

    submit = SubmitField('Отправить сочинение')

class SupportTicketForm(FlaskForm):
    subject = SelectField('Тема обращения', choices=[
        ('', 'Выберите тему обращения'),
        ('technical', 'Техническая проблема с сайтом'),
        ('registration', 'Проблема с регистрацией/входом'),
        ('anketa', 'Вопрос по заполнению анкеты'),
        ('payment', 'Вопрос по оплате/путевкам'),
        ('other', 'Другой вопрос')
    ], validators=[DataRequired()])
    message = TextAreaField('Ваш вопрос', validators=[
        DataRequired(),
        Length(min=10, max=2000, message='Сообщение должно содержать от 10 до 2000 символов')
    ], render_kw={'rows': 6, 'placeholder': 'Опишите ваш вопрос подробно...'})
    submit = SubmitField('Отправить вопрос')

class TicketReplyForm(FlaskForm):
    message = TextAreaField('Ваш ответ', validators=[
        DataRequired(),
        Length(min=1, max=2000)
    ], render_kw={'rows': 4, 'placeholder': 'Введите ваш ответ...'})
    submit = SubmitField('Отправить ответ')


class PasswordResetRequestForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Email()])
    submit = SubmitField('Отправить ссылку для восстановления')

class PasswordResetForm(FlaskForm):
    password = PasswordField('Новый пароль', validators=[
        DataRequired(),
        Length(min=6, message='Пароль должен содержать минимум 6 символов')
    ])
    confirm_password = PasswordField('Подтвердите пароль', validators=[
        DataRequired(),
        EqualTo('password', message='Пароли должны совпадать')
    ])
    submit = SubmitField('Установить новый пароль')

class ChangePasswordForm(FlaskForm):
    current_password = PasswordField('Текущий пароль', validators=[DataRequired()])
    new_password = PasswordField('Новый пароль', validators=[
        DataRequired(),
        Length(min=6, message='Пароль должен содержать минимум 6 символов')
    ])
    confirm_new_password = PasswordField('Подтвердите новый пароль', validators=[
        DataRequired(),
        EqualTo('new_password', message='Пароли должны совпадать')
    ])
    submit = SubmitField('Сменить пароль')

class SendMessageForm(FlaskForm):
    subject = StringField('Тема сообщения', validators=[DataRequired(), Length(max=200)])
    message = TextAreaField('Сообщение', validators=[DataRequired(), Length(min=1, max=5000)])
    send_email = BooleanField('Отправить на email', default=True)
    send_telegram = BooleanField('Отправить в Telegram', default=True)
    submit = SubmitField('Отправить сообщение')

class BroadcastMessageForm(FlaskForm):
    subject = StringField('Тема рассылки', validators=[DataRequired(), Length(max=200)])
    message = TextAreaField('Сообщение', validators=[DataRequired(), Length(min=1, max=5000)])
    target_group = SelectField('Целевая группа', choices=[
        ('all', 'Все пользователи'),
        ('with_telegram', 'Только с привязанным Telegram'),
        ('with_email', 'Только с подтвержденным email'),
        ('completed_anketa', 'Заполнившие основную анкету')
    ], default='all')
    send_email = BooleanField('Отправить на email', default=True)
    send_telegram = BooleanField('Отправить в Telegram', default=True)
    submit = SubmitField('Отправить рассылку')

class NewsPostForm(FlaskForm):
    title = StringField('Заголовок', validators=[DataRequired()])
    tag = StringField('Тег', validators=[DataRequired()])
    content = TextAreaField('Содержание', validators=[DataRequired()])
    image_url = StringField('URL изображения (опционально)')
    is_published = BooleanField('Опубликовать', default=True)
    submit = SubmitField('Сохранить')

class VolunteerForm(FlaskForm):
    full_name = StringField('ФИО', validators=[DataRequired(), Length(max=200)])
    photo_url = StringField('Ссылка на фото', validators=[Optional(), Length(max=500)])
    photo_file = FileField('Загрузить фото', validators=[
        Optional(),
        FileAllowed(['jpg', 'jpeg', 'png', 'gif'], 'Только изображения!')
    ])
    instagram_url = StringField('Instagram', validators=[Optional(), Length(max=200)])
    description = TextAreaField('Описание', validators=[Optional()])
    shifts = StringField('Смены', validators=[Optional(), Length(max=500)])
    submit = SubmitField('Сохранить')