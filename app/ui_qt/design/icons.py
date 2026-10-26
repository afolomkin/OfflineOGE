"""Иконки qtawesome: на виджетах и в виде PNG-ассетов для QSS."""

from __future__ import annotations

import os
import tempfile

import qtawesome as qta

from PySide6.QtCore import QSize


def icon_asset(name: str, color: str, size: int = 16) -> str:
    """PNG-файл иконки в кэше; путь можно подставлять в QSS url()."""
    asset_dir = os.path.join(tempfile.gettempdir(), "oge_qt_assets")
    os.makedirs(asset_dir, exist_ok=True)
    path = os.path.join(
        asset_dir, f"{name.replace('/', '_')}_{color.strip('#')}_{size}.png"
    )
    if not os.path.exists(path):
        try:
            qta.icon(name, color=color).pixmap(size, size).save(path, "PNG")
        except Exception:
            return ""
    return path.replace("\\", "/")


def set_icon(button, name: str, color: str = "white", size: int = 16) -> None:
    """Ставит иконку qtawesome на кнопку (эмодзи в шрифтах есть не всегда)."""
    try:
        button.setIcon(qta.icon(name, color=color))
        button.setIconSize(QSize(size, size))
    except Exception:
        pass


__all__ = ["icon_asset", "set_icon"]
