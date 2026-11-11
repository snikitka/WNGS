"""
Модуль для безопасной валидации загружаемых файлов
Проверяет расширение, MIME-тип и magic bytes (сигнатуры файлов)
"""
import os
from werkzeug.utils import secure_filename


# Magic bytes для различных типов файлов
MAGIC_BYTES = {
    'pdf': [b'%PDF'],
    'jpg': [b'\xFF\xD8\xFF'],
    'jpeg': [b'\xFF\xD8\xFF'],
    'png': [b'\x89PNG\r\n\x1a\n'],
    'doc': [b'\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1'],  # MS Office старый формат
    'docx': [b'PK\x03\x04'],  # ZIP-based (Office 2007+)
}

# Допустимые MIME-типы
ALLOWED_MIME_TYPES = {
    'pdf': ['application/pdf'],
    'jpg': ['image/jpeg'],
    'jpeg': ['image/jpeg'],
    'png': ['image/png'],
    'doc': ['application/msword'],
    'docx': [
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/zip'  # docx это zip архив
    ]
}


def check_magic_bytes(file_stream, extension):
    """
    Проверяет magic bytes (сигнатуру) файла

    Args:
        file_stream: файловый поток
        extension: расширение файла без точки

    Returns:
        bool: True если magic bytes соответствуют расширению
    """
    if extension not in MAGIC_BYTES:
        return False

    # Читаем первые 16 байт для проверки
    file_stream.seek(0)
    header = file_stream.read(16)
    file_stream.seek(0)  # Возвращаем указатель в начало

    # Проверяем все возможные сигнатуры для данного типа
    for magic in MAGIC_BYTES[extension]:
        if header.startswith(magic):
            return True

    return False


def validate_file_upload(file, allowed_extensions=None, max_size_mb=10):
    """
    Комплексная валидация загружаемого файла

    Args:
        file: файловый объект из request.files
        allowed_extensions: set допустимых расширений (без точки)
        max_size_mb: максимальный размер в МБ

    Returns:
        tuple: (success: bool, message: str, safe_filename: str or None)
    """
    if allowed_extensions is None:
        allowed_extensions = {'pdf', 'doc', 'docx', 'jpg', 'jpeg', 'png'}

    # 1. Проверка наличия файла
    if not file or file.filename == '':
        return False, 'Файл не выбран', None

    # 2. Проверка расширения
    ext = os.path.splitext(file.filename)[1].lower()
    if not ext:
        return False, 'Файл должен иметь расширение', None

    ext_without_dot = ext[1:]  # Убираем точку
    if ext_without_dot not in allowed_extensions:
        return False, f'Недопустимый формат файла. Разрешены: {", ".join(allowed_extensions)}', None

    # 3. Проверка размера
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)

    max_size_bytes = max_size_mb * 1024 * 1024
    if size > max_size_bytes:
        return False, f'Файл слишком большой (макс. {max_size_mb} МБ)', None

    if size == 0:
        return False, 'Файл пустой', None

    # 4. Проверка MIME-типа
    mime_type = file.content_type
    if ext_without_dot in ALLOWED_MIME_TYPES:
        if mime_type not in ALLOWED_MIME_TYPES[ext_without_dot]:
            return False, f'MIME-тип файла ({mime_type}) не соответствует расширению', None

    # 5. Проверка magic bytes (сигнатуры файла)
    if not check_magic_bytes(file.stream, ext_without_dot):
        return False, 'Содержимое файла не соответствует его расширению', None

    # 6. Безопасное имя файла
    safe_name = secure_filename(file.filename)
    if not safe_name:
        return False, 'Недопустимое имя файла', None

    # Возвращаем указатель в начало для последующего использования
    file.seek(0)

    return True, 'Файл прошел валидацию', safe_name


def sanitize_filename(filename, prefix='', uid='', timestamp=''):
    """
    Создает безопасное имя файла с дополнительными параметрами

    Args:
        filename: оригинальное имя файла
        prefix: префикс (например, 'har', 'dip', 'pho')
        uid: идентификатор пользователя
        timestamp: временная метка

    Returns:
        str: безопасное имя файла
    """
    safe_name = secure_filename(filename)
    ext = os.path.splitext(safe_name)[1].lower()

    parts = []
    if prefix:
        parts.append(prefix)
    if uid:
        parts.append(uid)
    if timestamp:
        parts.append(timestamp)

    if parts:
        return f"{'_'.join(parts)}{ext}"
    else:
        return safe_name
