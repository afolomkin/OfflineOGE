"""Общие константы и вспомогательные функции редактора навыков."""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsDropShadowEffect

from app.ui_qt.theme import Theme


def skill_stats_path() -> str:
    """Единый путь к ``skill_stats.json`` для редактора и генератора графиков.

    Файл пишет расчёт статистики (``StatsCalculationDialog``) и читают
    визуализация редактора и генератор графиков. Раньше путь считался в двух
    местах по-разному: редактор — от ``__file__``, генератор — от
    ``sys.executable`` при ``sys.frozen``. В собранном exe это разные
    каталоги, и сохранённая статистика не находилась.

    Dev: рядом с исходниками пакета (``app/skill_stats.json``).
    Frozen: рядом с ``.exe`` — ``__file__`` внутри PyInstaller указывает
    во временный каталог распаковки, который удаляется при выходе.

    Реализация живёт в :mod:`app.skills.skill_charts` — единственном месте,
    которое читает этот файл; здесь оставлен прежний публичный алиас.
    """
    from app.skills.skill_charts import skill_stats_path as _chart_stats_path

    return _chart_stats_path()


def _shadow(widget, blur=Theme.CARD_SHADOW_BLUR, offset_y=3):
    """Добавляет мягкую карточную тень."""
    s = QGraphicsDropShadowEffect()
    s.setBlurRadius(blur)
    s.setOffset(0, offset_y)
    s.setColor(QColor(Theme.CARD_SHADOW_COLOR))
    widget.setGraphicsEffect(s)


PRIORITY_WEIGHTS = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
PRIORITY_VALUES = ["низкий", "средний", "высокий"]
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".bmp")


def weight_to_category(weight: float) -> str:
    if weight < 0.4:
        return "низкий"
    elif weight < 0.7:
        return "средний"
    return "высокий"


def category_to_weight(cat: str) -> float:
    return PRIORITY_WEIGHTS.get(str(cat).lower(), 0.6)


def get_priority_color(cat: str) -> tuple[str, str]:
    """Возвращает (bg_color, fg_color) для бейджа приоритета."""
    c = str(cat).lower()
    if c == "высокий":
        return "#FEE2E2", "#DC2626"  # Мягкий красный
    elif c == "средний":
        return "#FEF3C7", "#D97706"  # Мягкий янтарный
    return "#DBEAFE", "#2563EB"      # Мягкий синий


