"""Базовые компоненты дизайн-системы: кнопки, карточки, шапки, фильтры."""

from __future__ import annotations

import html

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.flow import FlowLayout
from app.ui_qt.design.icons import set_icon
from app.ui_qt.theme import Theme


# ---------------------------------------------------------------------- #
# Карточки и фон
# ---------------------------------------------------------------------- #

def tint(color: str, alpha: float = 0.10) -> str:
    """Полупрозрачный оттенок токена: Qt не понимает суффикс #RRGGBBAA."""
    from PySide6.QtGui import QColor

    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def card_style(radius: int = Theme.RADIUS_LG) -> str:
    return f"""
        QFrame#card {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: {radius}px;
        }}
    """


def apply_card(frame: QFrame, radius: int = Theme.RADIUS_LG) -> None:
    """Красит только сам фрейм, не задевая QLabel-потомки."""
    frame.setObjectName("card")
    frame.setStyleSheet(card_style(radius))


class Card(QFrame):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        radius: int = Theme.RADIUS_LG,
        margins: tuple[int, int, int, int] = (16, 14, 16, 14),
        spacing: int = 10,
    ) -> None:
        super().__init__(parent)
        apply_card(self, radius)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)


def page_background(widget: QWidget) -> None:
    """Фон только у самого контейнера: без селектора правило красит всех потомков."""
    name = widget.objectName() or f"pageRoot{id(widget):x}"
    widget.setObjectName(name)
    widget.setAttribute(Qt.WA_StyledBackground, True)
    widget.setStyleSheet(
        f"QWidget#{name} {{ background-color: {Theme.BG_BASE}; }}"
    )


class ImagePreviewLabel(QLabel):
    """Масштабируемый предпросмотр изображения с заглушкой и кликом."""

    clicked = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        min_size: tuple[int, int] = (240, 180),
    ) -> None:
        super().__init__(parent)
        self.setObjectName("taskPreview")
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(*min_size)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._source = QPixmap()

    def set_source(self, pixmap: QPixmap) -> None:
        self._source = QPixmap(pixmap)
        self.setText("")
        self._update_pixmap()
        loaded = not self._source.isNull()
        self.setCursor(Qt.PointingHandCursor if loaded else Qt.ArrowCursor)
        self.setToolTip(
            "Нажмите, чтобы открыть изображение целиком" if loaded else ""
        )

    def show_message(self, text: str) -> None:
        self._source = QPixmap()
        super().clear()
        self.setText(text)
        self.setCursor(Qt.ArrowCursor)
        self.setToolTip("")

    def _update_pixmap(self) -> None:
        if self._source.isNull():
            return
        target = self.size()
        target.setWidth(max(10, int(target.width() * 0.96)))
        target.setHeight(max(10, int(target.height() * 0.96)))
        super().setPixmap(
            self._source.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_pixmap()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and not self._source.isNull():
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def remove_window_close_button(widget: QWidget) -> None:
    """Убирает системный «крестик», оставляя заголовок и рамку окна.

    Закрывать окно можно только явной кнопкой внутри него. Свёртывание и
    разворот сохраняются. Системное меню Windows платформа может вернуть
    автоматически, но кнопки закрытия в заголовке не будет.
    """
    flags = widget.windowFlags()
    if flags & Qt.FramelessWindowHint:
        return
    flags |= Qt.CustomizeWindowHint | Qt.WindowTitleHint
    flags &= ~(Qt.WindowCloseButtonHint | Qt.WindowSystemMenuHint)
    widget.setWindowFlags(flags)


def available_geometry(widget: QWidget | None = None) -> QRect:
    """Рабочая область экрана, на котором находится окно.

    Для окна, ещё не показанного на конкретном мониторе, Qt возвращает
    основной экран — этого достаточно при старте приложения.
    """
    screen = widget.screen() if widget is not None else None
    if screen is None:
        screen = QApplication.primaryScreen()
    if screen is None:
        return QRect(0, 0, 1280, 720)
    return screen.availableGeometry()


def fit_window_to_screen(
    widget: QWidget,
    *,
    min_size: tuple[int, int] | None = None,
    margin: int = 8,
) -> None:
    """Не даёт окну оказаться больше рабочей области экрана.

    На нетбуках и 10-дюймовых ноутбуках рабочий стол бывает всего
    1024×600. Жёсткие ``setMinimumSize``/``setFixedSize`` в этом случае
    выталкивают нижние кнопки за пределы экрана, поэтому минимум и
    стартовый размер аккуратно уменьшаются.
    """
    area = available_geometry(widget)
    max_width = max(320, area.width() - margin * 2)
    max_height = max(240, area.height() - margin * 2)

    if min_size is not None:
        widget.setMinimumSize(
            min(int(min_size[0]), max_width),
            min(int(min_size[1]), max_height),
        )
    else:
        minimum = widget.minimumSize()
        maximum = widget.maximumSize()
        if (
            minimum.width() > 0
            and minimum.height() > 0
            and minimum == maximum
            and (
                minimum.width() > max_width
                or minimum.height() > max_height
            )
        ):
            # Жёсткий setFixedSize() больше экрана: уменьшаем его, иначе
            # кнопки диалога остаются за нижней или правой границей.
            widget.setFixedSize(
                min(minimum.width(), max_width),
                min(minimum.height(), max_height),
            )
        elif minimum.width() > max_width or minimum.height() > max_height:
            widget.setMinimumSize(
                min(minimum.width(), max_width),
                min(minimum.height(), max_height),
            )

    if widget.isMaximized() or widget.isFullScreen():
        return

    width = min(widget.width(), max_width)
    height = min(widget.height(), max_height)
    if width != widget.width() or height != widget.height():
        widget.resize(width, height)

    frame = widget.frameGeometry()
    x = min(max(frame.x(), area.x()), area.x() + area.width() - width)
    y = min(max(frame.y(), area.y()), area.y() + area.height() - height)
    widget.move(x, y)


def maximize_window(
    widget: QWidget, *, min_size: tuple[int, int] | None = None
) -> None:
    """Подгоняет минимум под экран и разворачивает окно на всю область."""
    fit_window_to_screen(widget, min_size=min_size)
    widget.setGeometry(available_geometry(widget))
    widget.showMaximized()


class _WindowFitFilter(QObject):
    """Страховка для всех окон: не выпускает их за рабочую область."""

    _SKIP_TYPES = {
        Qt.Popup,
        Qt.ToolTip,
        Qt.SplashScreen,
    }

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Show and isinstance(obj, QWidget):
            if obj.isWindow() and obj.windowType() not in self._SKIP_TYPES:
                # После Show layout уже знает реальный размер, поэтому
                # подгоняем в следующем цикле событий.
                QTimer.singleShot(0, obj, lambda: fit_window_to_screen(obj))
        return False


_FIT_FILTER: _WindowFitFilter | None = None


def install_window_fit_filter(app) -> None:
    """Один раз ставит фильтр, который подгоняет каждое окно под экран."""
    global _FIT_FILTER
    if _FIT_FILTER is not None:
        return
    _FIT_FILTER = _WindowFitFilter(app)
    app.installEventFilter(_FIT_FILTER)


def show_message(parent: QWidget | None, icon, title: str, text: str) -> int:
    """Показывает QMessageBox со светлой темой принудительно.

    Глобального QSS иногда не хватает: диалог, открытый из дочернего
    виджета, в тёмной теме Windows рисуется чёрным с тёмным текстом.
    Палитра и стили задаются прямо на окне.
    """
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(QMessageBox.Ok)
    box.setPalette(Theme.palette())
    box.setStyleSheet(
        f"QMessageBox {{ background-color: {Theme.BG_PANEL}; }}"
        f"QMessageBox QLabel {{ color: {Theme.TEXT_PRIMARY}; background: transparent; }}"
    )
    return box.exec()


# ---------------------------------------------------------------------- #
# Кнопки
# ---------------------------------------------------------------------- #

def _button_kinds() -> dict[str, tuple[str, str, str, str, str]]:
    """Цвета кнопок по активной теме.

    Именно функция, а не словарь на уровне модуля: словарь запоминал цвета
    в момент импорта, и в тёмной теме все кнопки оставались светлыми.
    """
    return {
        "primary": (
            Theme.PRIMARY,
            Theme.PRIMARY_HOVER,
            Theme.TEXT_ON_PRIMARY,
            Theme.PRIMARY,
            Theme.TEXT_ON_PRIMARY,
        ),
        "success": (
            Theme.SUCCESS,
            Theme.SUCCESS_DARK,
            "#FFFFFF",
            Theme.SUCCESS,
            "#FFFFFF",
        ),
        "warning": (
            Theme.WARNING,
            "#D97706",
            "#0F172A",
            Theme.WARNING,
            "#FFFFFF",
        ),
        "danger": (
            Theme.DANGER,
            Theme.DANGER_DARK,
            "#FFFFFF",
            Theme.DANGER,
            "#FFFFFF",
        ),
        "soft": (
            Theme.PRIMARY_LIGHT,
            Theme.PRIMARY,
            Theme.TEXT_PRIMARY if Theme.is_dark() else Theme.PRIMARY,
            Theme.PRIMARY,
            Theme.TEXT_ON_PRIMARY,
        ),
        "secondary": (
            Theme.BG_PANEL,
            Theme.BG_CARD,
            Theme.TEXT_SECONDARY,
            Theme.BORDER,
            Theme.TEXT_PRIMARY,
        ),
        "ghost": (
            "transparent",
            Theme.BG_CARD,
            Theme.TEXT_SECONDARY,
            "transparent",
            Theme.TEXT_PRIMARY,
        ),
    }


def _button_qss(kind: str, padding: str = "0 14px") -> str:
    kinds = _button_kinds()
    bg, hover, fg, border, hover_fg = kinds.get(kind, kinds["secondary"])
    hover_color = f"color: {hover_fg};" if hover_fg != fg else ""
    return f"""
        QPushButton {{
            background-color: {bg}; color: {fg};
            border: 1px solid {border}; border-radius: {Theme.RADIUS_SM}px;
            padding: {padding}; font-size: {Theme.FONT_SIZE_BODY}px;
            font-weight: {'bold' if kind in ('primary', 'success', 'warning', 'danger') else '600'};
        }}
        QPushButton:hover {{ background-color: {hover}; {hover_color} }}
        QPushButton:pressed {{ background-color: {hover}; {hover_color} }}
        QPushButton:focus {{ border: 2px solid {Theme.PRIMARY_HOVER}; }}
        QPushButton:disabled {{
            background-color: {Theme.BG_CARD}; color: {Theme.TEXT_MUTED};
            border: 1px solid {Theme.BORDER};
        }}
    """


def _apply_button_icon(button: QPushButton, icon: str, kind: str) -> None:
    kinds = _button_kinds()
    _bg, _hover, fg, _border, _hover_fg = kinds.get(kind, kinds["secondary"])
    icon_color = fg if fg != "transparent" else Theme.TEXT_SECONDARY
    button.setProperty("designIcon", icon)
    try:
        import qtawesome as qta

        button.setIcon(
            qta.icon(icon, color=icon_color, color_disabled=Theme.TEXT_MUTED)
        )
        button.setIconSize(QSize(14, 14))
    except Exception:
        set_icon(button, icon, icon_color, 14)


def make_button(
    text: str,
    kind: str = "secondary",
    icon: str | None = None,
    height: int = Theme.CONTROL_HEIGHT,
    parent: QWidget | None = None,
    *,
    padding: str = "0 14px",
) -> QPushButton:
    button = QPushButton(text, parent)
    button.setCursor(Qt.PointingHandCursor)
    button.setFixedHeight(height)
    button.setProperty("designKind", kind)
    button.setProperty("designPadding", padding)
    button.setStyleSheet(_button_qss(kind, padding))
    if icon:
        _apply_button_icon(button, icon, kind)
    return button


def make_icon_button(
    icon: str,
    tooltip: str = "",
    kind: str = "secondary",
    size: int = Theme.CONTROL_HEIGHT,
    parent: QWidget | None = None,
) -> QPushButton:
    """Компактная кнопка только с иконкой; подпись живёт в подсказке."""
    button = make_button(
        "", kind, icon, height=size, parent=parent, padding="0"
    )
    button.setFixedSize(size, size)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    return button


def restyle_button(
    button: QPushButton, kind: str, icon: str | None = None
) -> None:
    """Перекрашивает кнопку из make_button (для кнопок-переключателей)."""
    padding = button.property("designPadding") or "0 14px"
    button.setProperty("designKind", kind)
    button.setStyleSheet(_button_qss(kind, padding))
    current_icon = icon or button.property("designIcon")
    if current_icon:
        _apply_button_icon(button, current_icon, kind)


# ---------------------------------------------------------------------- #
# Шапка страницы и фильтры
# ---------------------------------------------------------------------- #

class PageHeader(QFrame):
    """Шапка страницы. layout() — QHBoxLayout, действия добавляются справа."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon: str = "fa5s.chart-bar",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        apply_card(self, 14)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(14)

        badge = QLabel()
        badge.setFixedSize(44, 44)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 12px;"
        )
        if icon:
            try:
                import qtawesome as qta

                badge.setPixmap(qta.icon(icon, color=Theme.PRIMARY).pixmap(22, 22))
            except Exception:
                pass
        layout.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        text.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setWordWrap(True)
            subtitle_label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            text.addWidget(subtitle_label)
        layout.addLayout(text, 1)


class FilterBar(QFrame):
    """Карточка фильтров с переносом контролов на узких экранах.

    Совместима с прежним API QHBoxLayout: addWidget/addSpacing/addStretch/addLayout.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_card(self, Theme.RADIUS_LG)
        self._flow = FlowLayout(h_spacing=10, v_spacing=8)
        self._flow.setContentsMargins(14, 10, 14, 10)
        self.setLayout(self._flow)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_spacing(self, spacing: int) -> None:
        """Меняет расстояние между элементами фильтр-бара."""
        self._flow.setSpacing(spacing)

    def addWidget(self, widget: QWidget, stretch: int = 0, alignment=None) -> None:  # noqa: N802
        if stretch:
            widget.setSizePolicy(QSizePolicy.Expanding, widget.sizePolicy().verticalPolicy())
        self._flow.addWidget(widget)

    def addSpacing(self, amount: int) -> None:  # noqa: N802
        self._flow.addSpacing(amount)

    def addStretch(self, stretch: int = 0) -> None:  # noqa: N802
        # В потоке выравнивание всегда слева; вызов оставлен для совместимости.
        return

    def addLayout(self, layout) -> None:  # noqa: N802
        holder = QWidget()
        holder.setLayout(layout)
        self._flow.addWidget(holder)


def filter_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
        "background: transparent;"
    )
    return label


def build_filter_card() -> tuple[FilterBar, FilterBar]:
    bar = FilterBar()
    return bar, bar


def build_header(title: str, subtitle: str, icon: str = "fa5s.chart-bar") -> PageHeader:
    return PageHeader(title, subtitle, icon)


# ---------------------------------------------------------------------- #
# KPI и сводки
# ---------------------------------------------------------------------- #

class KpiCard(QFrame):
    def __init__(
        self,
        caption: str,
        value: str = "0",
        hint: str = "",
        icon: str = "fa5s.chart-bar",
        color: str = Theme.PRIMARY,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        apply_card(self, Theme.RADIUS_LG)
        self.setMinimumHeight(88)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        badge = QLabel()
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {tint(color)}; border-radius: 10px;"
        )
        if icon:
            try:
                import qtawesome as qta

                badge.setPixmap(qta.icon(icon, color=color).pixmap(20, 20))
            except Exception:
                pass
        layout.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        self.value_label = QLabel(value)
        self.value_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_DISPLAY}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        text.addWidget(self.value_label)
        caption_label = QLabel(caption)
        caption_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(caption_label)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
                "background: transparent;"
            )
            text.addWidget(hint_label)
        layout.addLayout(text, 1)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class _SummaryValue(QLabel):
    """Значение сводки в одну строку: длинный текст сокращается многоточием.

    Обычный ``QLabel`` с ``wordWrap`` раздувал шапку: имя самого
    трудолюбивого ломалось на несколько строк, и на экранах вроде 1024×768
    диаграммы уезжали вниз. Здесь значение всегда занимает одну строку, а
    лишнее обрезается — полный текст остаётся в подсказке.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = ""
        self._color = Theme.TEXT_PRIMARY
        # Preferred, а не Ignored: иначе сегмент «Заданий»/«Тестов» без
        # растяжения получал нулевую ширину и число не было видно.
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setStyleSheet("background: transparent;")

    def set_value(self, text: str, color: str | None = None, *, bold: bool = True) -> None:
        """Задаёт текст, цвет и насыщенность значения."""
        self._full_text = str(text or "")
        self._color = color or Theme.TEXT_PRIMARY
        weight = "600" if bold else "400"
        # Шрифт задаётся стилем: paintEvent берёт метрики уже с ним.
        self.setStyleSheet(
            f"background: transparent; color: {self._color};"
            f" font-size: 12px; font-weight: {weight};"
        )
        self.update()

    def full_text(self) -> str:
        return self._full_text

    def sizeHint(self) -> QSize:  # noqa: N802 — API Qt
        metrics = self.fontMetrics()
        # Запас по ширине: без него «964» уже не помещалось в свои 20 px
        # и превращалось в «9…».
        width = min(metrics.horizontalAdvance(self._full_text) + 8, 280)
        return QSize(max(width, 16), metrics.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 — API Qt
        # Короткие значения (счётчики) не сжимаются; длинные имена лидера
        # по-прежнему можно урезать многоточием.
        metrics = self.fontMetrics()
        width = min(metrics.horizontalAdvance(self._full_text) + 8, 44)
        return QSize(width, metrics.height())

    def paintEvent(self, event) -> None:  # noqa: N802 — API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setPen(QColor(self._color))
        text = self.fontMetrics().elidedText(
            self._full_text, Qt.ElideRight, max(0, self.width() - 2)
        )
        painter.drawText(self.rect(), int(self.alignment()), text)


class SummaryStrip(QFrame):
    """Горизонтальная сводка над графиками: задания, лидер, тесты, версия.

    Верхняя строка — показатели и кнопки, вторая — мелкая подпись с именем
    компьютера и версией. Так подписи показателей не сжимаются в столбик, а
    шапка не растёт: на маленьких экранах графики остаются высокими.
    """

    #: Пороги ширины сводки: полный / сокращённые подписи / только иконки
    #: и значения. Нужны, чтобы не задавать окну минимальную ширину больше
    #: экрана на нетбуках.
    FULL_MIN_WIDTH = 1050
    SHORT_MIN_WIDTH = 640

    def __init__(
        self, version: str = "", parent: QWidget | None = None, *, computer_name: str = ""
    ) -> None:
        super().__init__(parent)
        self.setObjectName("summary-strip")
        self.setMinimumHeight(56)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet(
            "QFrame#summary-strip {"
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            f" stop:0 {Theme.PRIMARY_LIGHT}, stop:0.35 {Theme.BG_PANEL},"
            f" stop:1 {Theme.BG_PANEL});"
            f"border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_MD}px;"
            "}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 6, 16, 6)
        root.setSpacing(1)

        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self._layout = layout
        root.addLayout(layout)

        self._caption_labels: list[tuple[QLabel, str, str]] = []
        self._action_buttons: list[tuple[QPushButton, str]] = []
        self._version_label: QLabel | None = None
        self._computer_label: QLabel | None = None
        self._computer_text = ""
        self._mode: str | None = None

        self.tasks_value = _SummaryValue()
        self.top_value = _SummaryValue()
        self.tests_value = _SummaryValue()

        layout.addWidget(
            self._segment(
                "fa5s.tasks", Theme.PRIMARY,
                "Заданий в тренажёре", "Зад.", self.tasks_value,
            ),
            0,
        )
        layout.addWidget(self._divider())
        layout.addWidget(
            self._segment(
                "fa5s.trophy", Theme.WARNING,
                "Самый трудолюбивый", "Лидер", self.top_value,
            ),
            1,
        )
        layout.addWidget(self._divider())
        layout.addWidget(
            self._segment(
                "fa5s.check-circle", Theme.SUCCESS,
                "Тестов пройдено", "Тесты", self.tests_value,
            ),
            0,
        )
        layout.addStretch()

        # Вторая строка — служебная подпись мелким шрифтом. Раньше имя
        # компьютера и версия стояли в общей строке и отнимали место у
        # показателей: подписи ломались на несколько строк, а шапка росла.
        meta = QHBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(6)
        meta.addStretch(1)
        self._meta_layout = meta
        root.addLayout(meta)

        computer_label = QLabel()
        computer_label.setTextFormat(Qt.RichText)
        computer_label.setStyleSheet("background: transparent; font-size: 10px;")
        self._computer_label = computer_label
        meta.addWidget(computer_label)

        self._meta_dot = QLabel("·")
        self._meta_dot.setStyleSheet(
            f"color: {Theme.TEXT_MUTED}; font-size: 10px; background: transparent;"
        )
        self._meta_dot.setVisible(False)
        meta.addWidget(self._meta_dot)

        self._version_label = None
        if version:
            # _state.vers уже содержит слово «Версия», но в тестах и в
            # старых вызовах может прийти просто номер — не дублируем.
            shown_version = " ".join(str(version).split())
            if not shown_version.lower().startswith("версия"):
                shown_version = f"Версия {shown_version}"
            version_label = QLabel(shown_version)
            version_color = (
                Theme.TEXT_TERTIARY if Theme.is_dark() else Theme.TEXT_MUTED
            )
            version_label.setStyleSheet(
                f"color: {version_color}; font-size: 10px;"
                "background: transparent;"
            )
            version_label.setToolTip(shown_version)
            self._version_label = version_label
            meta.addWidget(version_label)

        self.set_computer_name(computer_name)
        self._refresh_meta_visibility()
        self._apply_mode("hidden")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_mode(self._mode_for_width(self.width()))

    def _mode_for_width(self, width: int) -> str:
        if width >= self.FULL_MIN_WIDTH:
            return "full"
        if width >= self.SHORT_MIN_WIDTH:
            return "short"
        return "hidden"

    def _apply_mode(self, mode: str) -> None:
        if self._mode == mode:
            return
        self._mode = mode
        compact = mode != "full"
        self._layout.setSpacing(8 if compact else 14)
        # «short» — короткие подписи, «hidden» — только иконки и значения
        # (у сегментов есть подсказки). Совсем узкий экран всё равно
        # остаётся читаемым, а графики не уезжают за правый край.
        for label, full, short in self._caption_labels:
            label.setVisible(mode != "hidden")
            label.setText(self._caption_html(short if mode == "short" else full))
        self._refresh_meta_visibility()
        for button, full_text in self._action_buttons:
            # В компактном режиме кнопка остаётся иконкой с подсказкой —
            # текст «Мой прогресс» съедает ширину на узких экранах.
            button.setText("" if compact else full_text)
            button.setToolTip(full_text)

    def _refresh_meta_visibility(self) -> None:
        """Вторая строка видна, если есть что показать."""
        computer = bool(self._computer_text)
        if self._computer_label is not None:
            self._computer_label.setVisible(computer)
        version = self._version_label is not None
        if self._version_label is not None:
            self._version_label.setVisible(version)
        self._meta_dot.setVisible(computer and version)

    @staticmethod
    def _caption_html(text: str) -> str:
        # В тёмной теме приглушённый серый на синем градиенте читается хуже —
        # подписи делаем на ступень светлее.
        color = Theme.TEXT_SECONDARY if Theme.is_dark() else Theme.TEXT_TERTIARY
        return (
            f'<span style="color:{color}; font-size:11px;">'
            f"{html.escape(text)}:</span>"
        )

    def set_computer_name(self, name: str) -> None:
        """Показывает имя этого компьютера во второй строке сводки.

        Пустое имя (папка данных ещё не задана) просто скрывает подпись.
        """
        shown = " ".join(str(name or "").split())
        self._computer_text = shown
        label = self._computer_label
        if label is None:
            return
        if not shown:
            label.setText("")
            label.setToolTip("")
            self._refresh_meta_visibility()
            return
        label.setText(
            f'<span style="color:{Theme.TEXT_MUTED}; font-size:10px;">'
            'Компьютер:</span> '
            f'<span style="color:{Theme.TEXT_SECONDARY}; font-size:10px;'
            f' font-weight:600;">{html.escape(shown)}</span>'
        )
        label.setToolTip(f"Этот компьютер: {shown}")
        self._refresh_meta_visibility()

    def add_action(self, text: str, icon: str | None = None, kind: str = "primary"):
        """Добавляет кнопку в правую часть сводки."""
        button = make_button(text, kind, icon, height=Theme.CONTROL_HEIGHT_SM)
        self._layout.addWidget(button)
        self._action_buttons.append((button, text))
        if self._mode != "full":
            button.setText("")
        button.setToolTip(text)
        return button

    def add_icon_action(
        self, icon: str, tooltip: str, kind: str = "ghost"
    ) -> QPushButton:
        """Квадратная кнопка только с иконкой (например, смена темы).

        В ``_action_buttons`` не попадает: подписи у неё нет, и в компактном
        режиме скрывать нечего — иконка остаётся всегда.
        """
        button = make_button("", kind, icon, height=Theme.CONTROL_HEIGHT_SM)
        button.setFixedWidth(Theme.CONTROL_HEIGHT_SM)
        button.setIconSize(QSize(16, 16))
        # В общем стиле кнопки боковые отступы под текст — тут они съели бы
        # всю ширину и иконка пропала бы.
        button.setStyleSheet(_button_qss(kind) + " QPushButton { padding: 0; }")
        button.setToolTip(tooltip)
        self._layout.addWidget(button)
        return button

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setFixedSize(1, 20)
        line.setStyleSheet(f"background-color: {Theme.DIVIDER}; border: none;")
        return line

    def _segment(
        self,
        icon: str,
        color: str,
        caption: str,
        short_caption: str,
        value_label: QLabel,
    ) -> QWidget:
        segment = QWidget()
        segment.setStyleSheet("background: transparent;")
        segment.setToolTip(caption)
        layout = QHBoxLayout(segment)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        badge = QLabel()
        badge.setFixedSize(24, 24)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(f"background-color: {tint(color)}; border-radius: 7px;")
        try:
            import qtawesome as qta

            badge.setPixmap(qta.icon(icon, color=color).pixmap(13, 13))
        except Exception:
            pass
        layout.addWidget(badge)

        text = QLabel(self._caption_html(caption))
        text.setTextFormat(Qt.RichText)
        # Подпись всегда в одну строку: перенос превращал «Самый
        # трудолюбивый» в столбик и растягивал шапку по высоте.
        text.setWordWrap(False)
        text.setMinimumWidth(0)
        self._caption_labels.append((text, caption, short_caption))
        layout.addWidget(text)

        value_label.setTextFormat(Qt.PlainText)
        layout.addWidget(value_label, 1)
        return segment

    def update_data(self, data) -> None:
        tasks = getattr(data, "total_tasks", 0)
        tests = getattr(data, "total_tests", 0)
        student = str(getattr(data, "top_student", "") or "").strip()
        student_tests = int(getattr(data, "top_tests", 0) or 0)

        self.tasks_value.set_value(str(tasks))
        self.tests_value.set_value(str(tests))
        if not student or student == "Нет данных":
            self.top_value.set_value(
                "нет данных", Theme.TEXT_TERTIARY, bold=False
            )
            self.top_value.setToolTip("")
        else:
            suffix = f" ({student_tests} шт)" if student_tests else ""
            self.top_value.set_value(student + suffix)
            self.top_value.setToolTip(
                f"{student} — {student_tests} тестов" if student_tests else student
            )


def summary_chip(
    caption: str, value: str, color: str | None = None
) -> tuple[QFrame, QLabel]:
    """Компактная плашка «подпись / значение» для шапок и сводок."""
    color = color or Theme.PRIMARY
    frame = QFrame()
    apply_card(frame, Theme.RADIUS_MD)
    frame.setMinimumWidth(78)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 6, 12, 6)
    layout.setSpacing(0)

    value_label = QLabel(value)
    value_label.setStyleSheet(
        f"font-size: 18px; font-weight: bold; color: {color}; background: transparent;"
    )
    caption_label = QLabel(caption)
    caption_label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent;"
    )
    layout.addWidget(value_label)
    layout.addWidget(caption_label)
    return frame, value_label


def empty_state(text: str, hint: str = "") -> QLabel:
    label = QLabel(f"{text}\n{hint}".strip())
    label.setAlignment(Qt.AlignCenter)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    label.setStyleSheet(
        f"font-size: 14px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent; padding: 40px 20px;"
    )
    return label


# ---------------------------------------------------------------------- #
# Таблицы
# ---------------------------------------------------------------------- #

def table_style() -> str:
    """QSS таблиц под текущую тему.

    Стиль собирается в момент вызова: цвета ``Theme`` меняются при
    переключении темы, поэтому модульная константа зафиксировала бы светлую
    палитру ещё до ``Theme.apply``.
    """
    return f"""
    QTableWidget, QTableView {{
        background-color: {Theme.BG_PANEL};
        alternate-background-color: {Theme.BG_CARD};
        border: none;
        gridline-color: {Theme.DIVIDER};
        color: {Theme.TEXT_PRIMARY};
        font-size: 12px;
    }}
    QTableWidget::item, QTableView::item {{ padding: 4px 8px; }}
    QTableWidget::item:selected, QTableView::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}
    QHeaderView {{ background-color: {Theme.BG_CARD}; }}
    QHeaderView::section {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {Theme.BORDER};
        padding: 6px 8px;
        font-size: 12px;
        font-weight: bold;
    }}
"""


def apply_table_style(table: QTableWidget) -> None:
    table.setStyleSheet(table_style())
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(30)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignCenter)
    header.setHighlightSections(False)
    # Колонки тянутся мышью, а не «залипают» в Stretch.
    header.setSectionResizeMode(QHeaderView.Interactive)
    header.setMinimumSectionSize(40)


def fit_table_columns(
    table,
    *,
    min_width: int = 56,
    max_width: int = 420,
    fill_column: int | None = None,
) -> None:
    """Подгоняет ширину колонок по содержимому, оставляя их перетаскиваемыми.

    ``fill_column`` добирает остаток ширины таблицы — визуально колонка
    «растянута», но её по-прежнему можно тянуть мышью.
    """
    model = table.model()
    columns = model.columnCount() if model is not None else 0
    if columns <= 0:
        return
    header = table.horizontalHeader()
    for column in range(columns):
        header.setSectionResizeMode(column, QHeaderView.Interactive)
    table.resizeColumnsToContents()
    for column in range(columns):
        width = table.columnWidth(column)
        if width < min_width:
            table.setColumnWidth(column, min_width)
        elif width > max_width:
            table.setColumnWidth(column, max_width)

    if fill_column is not None and 0 <= fill_column < columns:
        viewport = table.viewport().width()
        if viewport > 0:
            total = sum(table.columnWidth(c) for c in range(columns))
            extra = viewport - total - 2
            if extra > 0:
                table.setColumnWidth(
                    fill_column, table.columnWidth(fill_column) + extra
                )


def enable_column_resize(table, *, fit: bool = False, min_width: int = 56,
                         max_width: int = 420) -> None:
    """Разрешает менять ширину любой колонки (и при желании сразу подгоняет)."""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setMinimumSectionSize(40)
    header.setSectionResizeMode(QHeaderView.Interactive)
    if fit:
        fit_table_columns(table, min_width=min_width, max_width=max_width)


def make_table(headers: list[str], parent: QWidget | None = None) -> QTableWidget:
    table = QTableWidget(parent)
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    apply_table_style(table)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    return table



__all__ = [
    "Card",
    "FilterBar",
    "ImagePreviewLabel",
    "KpiCard",
    "PageHeader",
    "apply_card",
    "apply_table_style",
    "available_geometry",
    "build_filter_card",
    "build_header",
    "card_style",
    "empty_state",
    "enable_column_resize",
    "filter_label",
    "fit_table_columns",
    "fit_window_to_screen",
    "install_window_fit_filter",
    "make_button",
    "make_icon_button",
    "make_table",
    "maximize_window",
    "page_background",
    "restyle_button",
    "remove_window_close_button",
    "set_icon",
    "summary_chip",
    "table_style",
]
