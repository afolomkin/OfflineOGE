"""Полноразмерный просмотр изображения задания.

Открывается по клику на превью в «Записях»: картинка вписывается в окно,
масштабируется колесом мыши (или кнопками), панорамируется перетаскиванием
и открывается в системном просмотрщике по кнопке.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import (
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.theme import Theme

_MIN_SCALE = 0.05
_MAX_SCALE = 8.0


class _ZoomView(QGraphicsView):
    """Сцена с картинкой: колесо — масштаб, перетаскивание — панорама."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("zoom-view")
        self.setFrameShape(QFrame.NoFrame)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setAlignment(Qt.AlignCenter)
        self.setRenderHints(
            QPainter.Antialiasing
            | QPainter.SmoothPixmapTransform
            | QPainter.TextAntialiasing
        )
        self.setBackgroundBrush(QColor(Theme.BG_BASE))
        self.setStyleSheet(
            f"QGraphicsView#zoom-view {{ background-color: {Theme.BG_BASE};"
            "border: none; }"
        )
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.SmoothTransformation)
        self._scene.addItem(self._item)
        self._auto_fit = True

    # ------------------------------------------------------------- картинка
    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._item.setPixmap(pixmap)
        self._scene.setSceneRect(self._item.boundingRect())
        self.fit_to_window()

    def has_image(self) -> bool:
        return not self._item.pixmap().isNull()

    def fit_to_window(self) -> None:
        self._auto_fit = True
        self.resetTransform()
        if self.has_image():
            self.fitInView(self._item, Qt.KeepAspectRatio)

    def actual_size(self) -> None:
        self._auto_fit = False
        self.resetTransform()

    def zoom_by(self, factor: float) -> None:
        current = self.transform().m11()
        target = current * factor
        if target < _MIN_SCALE or target > _MAX_SCALE:
            return
        self._auto_fit = False
        self.scale(factor, factor)

    def zoom_in(self) -> None:
        self.zoom_by(1.25)

    def zoom_out(self) -> None:
        self.zoom_by(1 / 1.25)

    # --------------------------------------------------------------- events
    def wheelEvent(self, event) -> None:  # noqa: N802
        if not self.has_image():
            super().wheelEvent(event)
            return
        self.zoom_by(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._auto_fit and self.has_image():
            self.fitInView(self._item, Qt.KeepAspectRatio)


class ImageViewerDialog(QDialog):
    """Окно полноразмерного просмотра картинки задания."""

    def __init__(
        self,
        image_path: str,
        title: str = "Просмотр изображения",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.image_path = image_path
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.Window, True)
        remove_window_close_button(self)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(1180, 820)
        page_background(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header(title))

        self.view = _ZoomView(self)
        root.addWidget(self.view, 1)

        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            placeholder = QLabel(
                "Не удалось открыть изображение:\n" + os.path.basename(image_path)
            )
            placeholder.setAlignment(Qt.AlignCenter)
            placeholder.setWordWrap(True)
            placeholder.setStyleSheet(
                f"color: {Theme.TEXT_TERTIARY}; font-size: 13px; background: transparent;"
            )
            root.addWidget(placeholder, 1)
            self.view.hide()
        else:
            self.view.set_pixmap(pixmap)

    def _build_header(self, title: str) -> QWidget:
        bar = QFrame()
        bar.setObjectName("image-viewer-header")
        bar.setFixedHeight(58)
        bar.setStyleSheet(
            f"QFrame#image-viewer-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 0, 16, 0)
        layout.setSpacing(8)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        label = QLabel(title)
        label.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        text.addWidget(label)
        hint = QLabel(
            f"{os.path.basename(self.image_path)} · колесо — масштаб, "
            "перетаскивание — сдвиг"
        )
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(hint)
        layout.addLayout(text, 1)

        for caption, icon, slot in (
            ("−", None, lambda: self.view.zoom_out()),
            ("+", None, lambda: self.view.zoom_in()),
            ("По окну", "fa5s.expand", lambda: self.view.fit_to_window()),
            ("1:1", "fa5s.search", lambda: self.view.actual_size()),
        ):
            button = make_button(caption, "secondary", icon, height=34)
            button.clicked.connect(slot)
            layout.addWidget(button)

        open_btn = make_button("Открыть в системе", "secondary", "fa5s.external-link-alt", 34)
        open_btn.clicked.connect(self._open_externally)
        layout.addWidget(open_btn)

        close_btn = make_button("Закрыть", "primary", "fa5s.times", 34)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return bar

    def _open_externally(self) -> None:
        if not os.path.isfile(self.image_path):
            return
        try:
            if os.name == "nt":
                os.startfile(self.image_path)  # noqa: S606
            else:
                import subprocess

                subprocess.Popen(["xdg-open", self.image_path])  # noqa: S603,S607
        except Exception:
            pass


__all__ = ["ImageViewerDialog"]
