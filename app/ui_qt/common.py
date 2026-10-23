"""Общие визуальные помощники для Qt-окон приложения.

Модуль не зависит от Tk/customtkinter и от `app._deps`: его можно
импортировать в Qt-потоке без побочного включения `TkAgg`.
"""

from __future__ import annotations

import qtawesome as qta

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QLabel,
    QMessageBox,
    QWidget,
)

from app.ui_qt.theme import Theme


def set_icon(button, name: str, color: str = "white", size: int = 16) -> None:
    """Ставит иконку qtawesome на кнопку (эмодзи в шрифтах есть не всегда)."""
    button.setIcon(qta.icon(name, color=color))
    button.setIconSize(QSize(size, size))


def ask_yes_no(
    parent: QWidget | None,
    title: str,
    text: str,
    yes_text: str = "Да",
    no_text: str = "Нет",
    default_no: bool = True,
) -> bool:
    """Вопрос с русскими подписями кнопок (Qt не переводит их сам)."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    yes = box.button(QMessageBox.Yes)
    no = box.button(QMessageBox.No)
    if yes is not None:
        yes.setText(yes_text)
    if no is not None:
        no.setText(no_text)
    box.setDefaultButton(QMessageBox.No if default_no else QMessageBox.Yes)
    return box.exec() == QMessageBox.Yes


def shadow(widget: QWidget, blur: int = 16, color: str = "#1A00000F") -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, 3)
    effect.setColor(QColor(color))
    widget.setGraphicsEffect(effect)


def btn_style(bg: str, hover: str, fg: str = "white", border: str = "none") -> str:
    return f"""
        QPushButton {{
            background-color: {bg}; color: {fg};
            border: {border}; border-radius: 9px;
            padding: 8px 14px; font-size: 14px; font-weight: bold;
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:pressed {{ background-color: {hover}; }}
        QPushButton:disabled {{ background-color: #CBD5E1; color: #F8FAFC; }}
    """


def card_style(radius: int = 12) -> str:
    return f"""
        QFrame#card {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: {radius}px;
        }}
    """


def apply_card(frame: QFrame, radius: int = 12) -> None:
    """Красит только сам фрейм, не задевая QLabel-потомки (QLabel — тоже QFrame)."""
    frame.setObjectName("card")
    frame.setStyleSheet(card_style(radius))


def pil_to_pixmap(image) -> QPixmap:
    image = image.convert("RGBA")
    data = image.tobytes("raw", "RGBA")
    qimage = QImage(
        data, image.width, image.height, image.width * 4, QImage.Format_RGBA8888
    )
    return QPixmap.fromImage(qimage.copy())


class TitleBar(QFrame):
    """Перетаскивание и двойной клик для frameless-окна."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._toggle_cb = None

    def set_toggle_callback(self, callback) -> None:
        self._toggle_cb = callback

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._toggle_cb:
            self._toggle_cb()
            return
        super().mouseDoubleClickEvent(event)


class ScaledImageLabel(QLabel):
    """QLabel, который сам масштабирует картинку под свой размер."""

    def __init__(self, pixmap: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = pixmap
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("background: white;")
        self.setMinimumSize(200, 150)
        self._update_pixmap()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_pixmap()

    def _update_pixmap(self) -> None:
        if self._source.isNull():
            self.setText("Не удалось открыть изображение")
            return
        target = self.size() * 0.94
        if target.width() < 10 or target.height() < 10:
            return
        self.setPixmap(
            self._source.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )


__all__ = [
    "TitleBar",
    "ScaledImageLabel",
    "apply_card",
    "ask_yes_no",
    "btn_style",
    "card_style",
    "pil_to_pixmap",
    "set_icon",
    "shadow",
]
