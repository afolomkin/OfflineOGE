"""Ряд из четырёх растений для кабинета и карточки учителя.

Показывает весь сад сразу: выращенные растения, текущее и серые силуэты
будущих. Все данные берутся из одного числа ``plant_stage``; ни одного
нового чтения или запроса к базе этот модуль не делает.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.core import plant_progress
from app.ui import plant_images
from app.ui_qt.common import pil_to_pixmap
from app.ui_qt.theme import Theme

#: Размер картинки в кабинете ученика и в карточке учителя.
CABINET_IMAGE = (78, 136)
TEACHER_IMAGE = (62, 108)


def plant_pixmap(
    species_index: int,
    stage: int,
    *,
    silhouette: bool = False,
) -> QPixmap:
    """Готовая картинка растения (или его силуэт) для QLabel."""
    image = plant_images.generate(stage, species_index)
    if silhouette:
        image = plant_images.silhouette(image)
    return pil_to_pixmap(image)


def tests_word(count: int) -> str:
    """Склонение слова «тест» для подписи оставшегося пути."""
    count = abs(int(count))
    if count % 10 == 1 and count % 100 != 11:
        return "тест"
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return "теста"
    return "тестов"


def tests_left_text(total: int) -> str:
    """Подпись «до следующего растения: N тестов»."""
    left = plant_progress.tests_left(total)
    if left <= 0:
        return "все растения выращены"
    return f"до следующего растения: {left} {tests_word(left)}"


def build_garden(
    total: int,
    *,
    image_size: tuple[int, int] = CABINET_IMAGE,
    spacing: int = 6,
) -> QWidget:
    """Ряд из четырёх слотов: выращенные, текущее и силуэты будущих."""
    total = plant_progress.normalize_stage(total)
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    for index in range(plant_progress.PLANTS_TOTAL):
        row.addWidget(_build_slot(index, total, image_size), 1)
    return holder


def _build_slot(
    index: int,
    total: int,
    image_size: tuple[int, int],
) -> QFrame:
    species = plant_images.species_for(index)
    grown = plant_progress.grown_count(total)
    active = plant_progress.active_index(total)

    if index < grown:
        mode = "done"
        stage = plant_progress.STAGES_PER_PLANT
    elif index == active:
        mode = "active"
        stage = plant_progress.current_stage(total)
    else:
        mode = "future"
        stage = plant_progress.STAGES_PER_PLANT

    if mode == "active":
        border = Theme.PRIMARY
        background = Theme.PRIMARY_LIGHT
        title_color = Theme.PRIMARY
        border_width = 2
    elif mode == "done":
        border = Theme.SUCCESS
        background = Theme.SUCCESS_LIGHT
        title_color = Theme.SUCCESS_DARK
        border_width = 1
    else:
        border = Theme.BORDER
        background = "transparent"
        title_color = Theme.TEXT_TERTIARY
        border_width = 1

    frame = QFrame()
    frame.setObjectName("plantSlot")
    frame.setAttribute(Qt.WA_StyledBackground, True)
    frame.setStyleSheet(
        "QFrame#plantSlot {"
        f" border: {border_width}px solid {border};"
        f" border-radius: 12px; background-color: {background};"
        "}"
    )

    layout = QVBoxLayout(frame)
    layout.setContentsMargins(5, 5, 5, 6)
    layout.setSpacing(3)

    image = QLabel()
    image.setAlignment(Qt.AlignCenter)
    image.setStyleSheet("background: transparent;")
    image.setFixedSize(*image_size)
    pixmap = plant_pixmap(index, stage, silhouette=(mode == "future"))
    if not pixmap.isNull():
        image.setPixmap(
            pixmap.scaled(
                image_size[0],
                image_size[1],
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )
    layout.addWidget(image, 0, Qt.AlignHCenter)

    title = QLabel(species.title)
    title.setAlignment(Qt.AlignCenter)
    title.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_SMALL}px; font-weight: 600;"
        f" color: {title_color}; background: transparent;"
    )
    layout.addWidget(title)

    if mode == "done":
        status_text = "выращено"
    elif mode == "active":
        status_text = (
            f"{plant_images.get_stage_name(stage, index)} · "
            f"{stage}/{plant_progress.STAGES_PER_PLANT}"
        )
    else:
        status_text = "впереди"
    status = QLabel(status_text)
    status.setAlignment(Qt.AlignCenter)
    status.setWordWrap(True)
    status.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_SMALL}px; color: {Theme.TEXT_TERTIARY};"
        " background: transparent;"
    )
    layout.addWidget(status)

    if mode == "done":
        tip = f"{species.title}: выращено"
    elif mode == "active":
        tip = (
            f"{species.title}: {plant_images.get_stage_name(stage, index)}, "
            f"стадия {stage} из {plant_progress.STAGES_PER_PLANT}"
        )
    else:
        tip = f"{species.title}: силуэт, растение ещё не начало расти"
    frame.setToolTip(tip)
    return frame


__all__ = [
    "CABINET_IMAGE",
    "TEACHER_IMAGE",
    "build_garden",
    "plant_pixmap",
    "tests_left_text",
    "tests_word",
]
