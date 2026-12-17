"""Диалог «Кому предназначен вариант» при сохранении подбора.

Вариант можно сохранить для всего класса — тогда он появится в списке
«Варианты учителя». Либо для конкретного ученика: такой вариант виден
только ему в кабинете «Мой прогресс» и проходится как обычный тест.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import (
    Card,
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.help.links import help_button
from app.ui_qt.student.selector import StudentSelector
from app.ui_qt.theme import Theme

__all__ = ["VariantTargetDialog"]


class VariantTargetDialog(QDialog):
    """Спрашивает адресата варианта: весь класс или один ученик."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Кому предназначен вариант")
        remove_window_close_button(self)
        self.setModal(True)
        self.setMinimumWidth(620)
        page_background(self)

        #: ``"class"`` или ``"student"`` после закрытия с ``accept()``.
        self.target = "class"
        #: Выбранный ученик (только для ``target == "student"``).
        self.student: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        card = Card(margins=(24, 20, 24, 20), spacing=12)
        root.addWidget(card)

        title = QLabel("Кому предназначен вариант?")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        title_row.addWidget(title)
        title_row.addStretch(1)
        title_row.addWidget(
            help_button(
                "teacher_tests",
                "Справка: кому выдать вариант и что будет дальше",
                parent=self,
            )
        )
        card.body.addLayout(title_row)

        hint = QLabel(
            "Для класса вариант появится в списке «Статистика класса → "
            "Варианты учителя» и запускается учителем без сохранения. "
            "Для ученика — только в его кабинете «Мой прогресс»; после "
            "решения оценка и микронавыки сохранятся как у обычного теста."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        card.body.addWidget(hint)

        self.class_radio = QRadioButton(
            "Для всего класса — вариант в списке «Варианты учителя»"
        )
        self.class_radio.setChecked(True)
        self.class_radio.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        card.body.addWidget(self.class_radio)

        self.student_radio = QRadioButton(
            "Для конкретного ученика — появится в его «Мой прогресс»"
        )
        self.student_radio.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        card.body.addWidget(self.student_radio)

        self.selector = StudentSelector()
        self.selector.setEnabled(False)
        self.selector.changed.connect(self._sync_state)
        card.body.addWidget(self.selector)

        self.class_radio.toggled.connect(self._sync_state)
        self.student_radio.toggled.connect(self._sync_state)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 0)
        buttons.setSpacing(10)
        cancel = make_button("Отмена", "ghost")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addStretch()
        self.ok_btn = make_button(
            "Сохранить вариант",
            "primary",
            "fa5s.clipboard-check",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.ok_btn.setMinimumWidth(190)
        self.ok_btn.clicked.connect(self._accept)
        buttons.addWidget(self.ok_btn)
        card.body.addLayout(buttons)

        self._sync_state()

    def _sync_state(self) -> None:
        personal = self.student_radio.isChecked()
        self.selector.setEnabled(personal)
        self.ok_btn.setEnabled(
            not personal or self.selector.is_complete()
        )

    def _accept(self) -> None:
        if self.class_radio.isChecked():
            self.target = "class"
            self.student = None
            self.accept()
            return
        student = self.selector.current_student()
        if student is None:
            QMessageBox.warning(
                self,
                "Ученик не выбран",
                "Выберите класс и ФИО ученика, для которого предназначен вариант.",
            )
            return
        self.target = "student"
        self.student = student
        self.accept()
