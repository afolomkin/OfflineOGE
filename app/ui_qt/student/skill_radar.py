"""Диалог «Лепестковые диаграммы» в кабинете ученика.

Показывает формирование микронавыков по каждому номеру задания: тот же
вид, что и кнопка «Графики» в отчёте «Навыки ученика», но открывается
из кабинета и строится по уже загруженному профилю — без повторных
запросов к базе.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.student_profile_repo import StudentProfile
from app.ui_qt.design.widgets import (
    build_header,
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.stats.radar_charts import fill_radar_layout
from app.ui_qt.theme import Theme


class SkillRadarDialog(QDialog):
    """Лепестковые диаграммы микронавыков одного ученика."""

    def __init__(
        self, profile: StudentProfile, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._profile = profile
        self.setWindowTitle("Формирование микронавыков")
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        remove_window_close_button(self)
        self.resize(1080, 780)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        page_background(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = build_header(
            "Формирование микронавыков",
            f"{profile.fio or 'Ученик'} · лепестковые диаграммы по номерам заданий",
            "fa5s.chart-pie",
        )
        close_btn = make_button("Закрыть", "secondary", "fa5s.times", height=34)
        close_btn.clicked.connect(self.accept)
        header.layout().addWidget(close_btn)
        layout.addWidget(header)

        hint = QLabel(
            "Каждый луч — отдельный микронавык, длина луча — процент "
            "сформированности. Красным выделены навыки высокого приоритета."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self._radar_layout = QVBoxLayout(holder)
        self._radar_layout.setContentsMargins(0, 0, 0, 0)
        self._radar_layout.setSpacing(10)
        scroll.setWidget(holder)
        layout.addWidget(scroll, 1)

        fill_radar_layout(self._radar_layout, self._groups())

        footer = QHBoxLayout()
        footer.addStretch(1)
        footer_close = make_button("Закрыть", "secondary", height=34)
        footer_close.clicked.connect(self.accept)
        footer.addWidget(footer_close)
        layout.addLayout(footer)

    def _groups(self) -> list[tuple[int, list[tuple[str, int, str]]]]:
        """Номер задания → список (название, процент, приоритет)."""
        groups: list[tuple[int, list[tuple[str, int, str]]]] = []
        for group in sorted(self._profile.skills, key=lambda item: item.task_type):
            entries = [
                (
                    item.name or f"Навык {item.skill_id}",
                    item.percent,
                    item.priority,
                )
                for item in group.items
            ]
            groups.append((group.task_type, entries))
        return groups


__all__ = ["SkillRadarDialog"]
