from flask import Blueprint, render_template, redirect, url_for, flash
from flask_login import login_required, current_user

new_ui_bp = Blueprint('new_ui', __name__, url_prefix='/new')


@new_ui_bp.before_request
def ensure_new_design():
    """Новый дизайн доступен только авторизованным пользователям.

    TODO: когда шаблоны new_ui будут доведены до ума (сейчас они лежат в
    templates/news/new_ui/ и ссылаются на несуществующие endpoint'ы),
    здесь должна появиться проверка пользовательского флага new_design.
    """
    if not current_user.is_authenticated:
        return redirect(url_for('auth.login'))


@new_ui_bp.route('/')
def index():
    """Главная страница нового дизайна.

    Заглушка: прототип шаблонов пока не работает (TemplateNotFound /
    BuildError), поэтому перенаправляем на основную страницу, чтобы
    /new/* не отдавал 500.
    """
    flash('Новая версия дизайна ещё в разработке — показана текущая версия.', 'info')
    return redirect(url_for('index'))
