"""Диалог входа в кабинет: класс и ФИО, без пароля."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import (
    Card,
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.student.selector import StudentSelector
from app.ui_qt.theme import Theme


class StudentPickerDialog(QDialog):
    """Спрашивает «кто ты?» перед открытием кабинета."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Мой прогресс")
        remove_window_close_button(self)
        self.setModal(True)
        self.setMinimumWidth(560)
        self._student: dict | None = None

        page_background(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        card = Card(margins=(24, 20, 24, 20), spacing=14)
        root.addWidget(card)

        title = QLabel("Кто ты?")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        card.body.addWidget(title)

        hint = QLabel(
            "Выбери класс и своё ФИО. Пароль не нужен: это открытый профиль "
            "на этом компьютере."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        card.body.addWidget(hint)

        self.selector = StudentSelector()
        self.selector.changed.connect(self._check_ready)
        card.body.addWidget(self.selector)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.DANGER};"
            "background: transparent;"
        )
        self.error_label.hide()
        card.body.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 0)
        buttons.setSpacing(10)
        cancel = make_button("Отмена", "ghost")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addStretch()
        self.open_btn = make_button(
            "Открыть кабинет",
            "primary",
            "fa5s.user-graduate",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.open_btn.setMinimumWidth(190)
        self.open_btn.clicked.connect(self._accept)
        buttons.addWidget(self.open_btn)
        card.body.addLayout(buttons)

        self._check_ready()

    def _check_ready(self) -> None:
        self.open_btn.setEnabled(self.selector.is_complete())
        if self.selector.is_complete():
            self.error_label.hide()

    def _accept(self) -> None:
        student = self.selector.current_student()
        if student is None:
            self.error_label.setText(
                "Не нашёл такого ученика в базе. Проверь класс и ФИО."
            )
            self.error_label.show()
            return
        from app.core.recent_students import remember_student

        remember_student(student)
        self._student = student
        self.accept()

    def selected_student(self) -> dict | None:
        return self._student


__all__ = ["StudentPickerDialog"]
