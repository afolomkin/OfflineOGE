from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


class MainChartsView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QGridLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setHorizontalSpacing(18)
        layout.setVerticalSpacing(18)
        titles = [
            "Решаемость заданий",
            "Динамика тестирования",
            "Средний балл по классам",
            "Навыки класса",
            "Активность по теории",
            "Рейтинг учеников",
        ]
        for index, title in enumerate(titles):
            layout.addWidget(self._card(title), index // 3, index % 3)

    def _card(self, title: str) -> QFrame:
        card = QFrame(self)
        card.setObjectName("Card")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)
        title_label = QLabel(title, card)
        title_label.setObjectName("CardTitle")
        body = QLabel("QChart", card)
        body.setObjectName("MutedText")
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setMinimumHeight(180)
        layout.addWidget(title_label)
        layout.addWidget(body, 1)
        return card
