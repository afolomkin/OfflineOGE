"""Версия и сборка программы.

``APP_VERSION`` — то, что видим людям. ``APP_BUILD`` — растущее целое для
служебных проверок (``--self-check``) и старого канала обновления по
manifest.json: сам себя обновляет папка ``<данные>/update/program``, где
версии не сравниваются. Формат сборки: ``ГГГГММДДNN``.
"""

from __future__ import annotations

APP_VERSION = "4.5.0"
APP_BUILD = 2026123001

__all__ = ["APP_BUILD", "APP_VERSION"]
