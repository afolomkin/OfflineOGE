"""Flet-версия панели администратора (зеркало ``app/admin/panel.py``).

Из старого 2834-строчного tkinter-окна на Flet перенесены: пароль на
вход, навигационный сайдбар (15 пунктов в 4 секциях + Выход), панели
«Записи» и «Настройка». Остальные пункты до их миграции отображаются
едиными плейсхолдерами (``_stub.build_stub_panel``).
"""
from __future__ import annotations

from fapp.views.admin.admin_view import build_admin_view

__all__ = ["build_admin_view"]
