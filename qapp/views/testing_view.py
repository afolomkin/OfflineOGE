from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class TestingView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label = QLabel("🧪", self)
        icon_label.setObjectName("StubIcon")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label = QLabel("Тестирование", self)
        title_label.setObjectName("StubTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_label = QLabel("Модуль в разработке", self)
        text_label.setObjectName("StubText")
        text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_label)
        layout.addWidget(title_label)
        layout.addWidget(text_label)
