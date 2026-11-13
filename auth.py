# -*- coding: utf-8 -*-
"""Шим обратной совместимости: код сервиса перенесён в services/auth/routes.py.

Оставлен, чтобы существующие импорты (`from auth import auth`) не ломались.
Новый код импортируйте напрямую: `from services.auth import auth`.
"""
from services.auth.routes import auth  # noqa: F401

__all__ = ['auth']
