# -*- coding: utf-8 -*-
"""Сервис регистрации/авторизации (выделение из auth.py)."""
from services.auth.routes import auth  # noqa: F401 — Blueprint 'auth'

__all__ = ['auth']
