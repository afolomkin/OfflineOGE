"""Диалог входа в кабинет: класс и ФИО, без пароля."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import eggs as egg_registry
from app.ui_qt.design.widgets import (
    Card,
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.eggs_ui import EggToast, IriskaCat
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
        #: Крошечное ухо Ириски в правом нижнем углу и плашка о находке.
        self._cat: IriskaCat | None = None
        self._cat_student: int | None = None
        self._egg_toast: EggToast | None = None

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
        complete = self.selector.is_complete()
        self.open_btn.setEnabled(complete)
        if complete:
            self.error_label.hide()
        self._sync_cat(complete)

    # ------------------------------------------------------- кошка Ириска
    def _sync_cat(self, complete: bool) -> None:
        """Показывает крошечное ухо, когда данные выбраны полностью."""
        student = self.selector.current_student() if complete else None
        if student is None:
            self._drop_cat()
            return
        try:
            student_id = int(student.get("id") or 0)
        except (TypeError, ValueError):
            student_id = 0
        if self._cat is not None and self._cat_student == student_id:
            return
        self._drop_cat()
        if student_id <= 0:
            return
        filepath = getattr(_state, "filepath", "")
        if not egg_registry.load_enabled(filepath, "cat"):
            return
        if "cat" in egg_registry.found_eggs(filepath, student_id):
            return
        cat = IriskaCat(self, tiny=True)
        cat.found.connect(lambda: self._on_cat_found(student_id))
        self._cat = cat
        self._cat_student = student_id
        self._place_cat()
        cat.start()

    def _drop_cat(self) -> None:
        old = self._cat
        if old is not None:
            old.deleteLater()
        self._cat = None
        self._cat_student = None

    def _place_cat(self) -> None:
        cat = self._cat
        if cat is None:
            return
        cat.setGeometry(self.rect())

    def _on_cat_found(self, student_id: int) -> None:
        egg = egg_registry.EGG_BY_KEY.get("cat")
        if egg is None:
            return
        filepath = getattr(_state, "filepath", "")
        if not egg_registry.mark_found(filepath, student_id, "cat"):
            return
        toast = self._egg_toast
        if toast is None:
            toast = EggToast(self)
            self._egg_toast = toast
        toast.show_message(
            f"Пасхалка найдена: «{egg.title}»",
            "Ириска передаёт тебе привет!",
        )
        toast.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_cat()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._place_cat()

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
