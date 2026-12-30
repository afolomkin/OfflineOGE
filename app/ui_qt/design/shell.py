"""Оболочка приложения: светлый сайдбар, пункты меню, окно с нативной рамкой."""

from __future__ import annotations

import os

import qtawesome as qta

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.icons import set_icon
from app.ui_qt.design.widgets import (
    available_geometry,
    remove_window_close_button,
)
from app.ui_qt.theme import Theme


class NavItem(QPushButton):
    """Пункт бокового меню с активным состоянием."""

    def __init__(
        self,
        text: str,
        icon: str | None = None,
        parent: QWidget | None = None,
        height: int = 40,
    ) -> None:
        super().__init__(text, parent)
        self._icon_name = icon
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(height)
        self.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent; color: {Theme.SIDEBAR_LIGHT_TEXT};
                border: none; border-left: 3px solid transparent;
                border-radius: 0; padding: 0 12px 0 15px;
                text-align: left; font-size: {Theme.FONT_SIZE_BODY}px;
                font-weight: 500;
            }}
            QPushButton:hover {{ background-color: {Theme.SIDEBAR_LIGHT_HOVER}; }}
            QPushButton:focus {{
                background-color: {Theme.SIDEBAR_LIGHT_HOVER};
                border-left: 3px solid {Theme.PRIMARY};
            }}
            QPushButton:checked {{
                background-color: {Theme.SIDEBAR_LIGHT_ACTIVE};
                color: {Theme.SIDEBAR_LIGHT_TEXT_ACTIVE};
                border-left: 3px solid {Theme.PRIMARY};
                font-weight: 600;
            }}
            """
        )
        self.toggled.connect(self._sync_icon)
        self._sync_icon(False)

    def _sync_icon(self, checked: bool) -> None:
        if not self._icon_name:
            return
        color = Theme.SIDEBAR_LIGHT_TEXT_ACTIVE if checked else Theme.SIDEBAR_LIGHT_MUTED
        set_icon(self, self._icon_name, color, 16)

    def set_icon_visible(self, visible: bool) -> None:
        self.setIconSize(QSize(16, 16) if visible else QSize(0, 0))


class Sidebar(QFrame):
    """Светлая навигация; прокручивается, если пунктов больше высоты окна."""

    selected = Signal(str)

    def __init__(
        self,
        sections,
        *,
        title: str = "OfflineOGE",
        subtitle: str = "",
        logo_path: str = "",
        footer_text: str = "",
        on_exit=None,
        on_brand_click=None,
        brand_tooltip: str = "",
        width: int = 250,
        brand: str = "compact",
        item_height: int = 40,
        searchable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar-light")
        self.setFixedWidth(width)
        self.setStyleSheet(
            f"QFrame#sidebar-light {{ background-color: {Theme.SIDEBAR_LIGHT};"
            f"border-right: 1px solid {Theme.SIDEBAR_LIGHT_BORDER}; }}\n"
            "QLabel { background: transparent; }"
        )
        self._buttons: dict[str, NavItem] = {}
        self._groups: list[tuple[QLabel, list[NavItem]]] = []
        self._ungrouped: list[NavItem] = []
        self._current = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand_widget = self._build_brand(title, subtitle, logo_path, brand)
        if on_brand_click is not None:
            brand_widget.setCursor(Qt.PointingHandCursor)
            if brand_tooltip:
                brand_widget.setToolTip(brand_tooltip)
            brand_widget.mousePressEvent = lambda event: (
                on_brand_click() if event.button() == Qt.LeftButton else None
            )
        root.addWidget(brand_widget)
        root.addWidget(self._divider())

        if searchable:
            search_wrap = QWidget()
            search_wrap.setStyleSheet("background: transparent;")
            sl = QVBoxLayout(search_wrap)
            sl.setContentsMargins(10, 8, 10, 4)
            self._search_input = QLineEdit()
            self._search_input.setPlaceholderText("Поиск раздела…")
            self._search_input.setClearButtonEnabled(True)
            self._search_input.setFixedHeight(32)
            self._search_input.setStyleSheet(
                f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
                f"color: {Theme.TEXT_PRIMARY};"
                f"border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_SM}px;"
                f"padding: 3px 8px; font-size: {Theme.FONT_SIZE_CAPTION}px; }}"
                f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
            )
            self._search_input.textChanged.connect(self._filter_items)
            sl.addWidget(self._search_input)
            root.addWidget(search_wrap)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        nav = QVBoxLayout(content)
        nav.setContentsMargins(8, 8, 8, 8)
        nav.setSpacing(2)
        current_group_items: list[NavItem] | None = None
        for section in sections:
            if not section:
                continue
            if section[0] == "group":
                lbl = self._group_label(str(section[1]))
                current_group_items = []
                self._groups.append((lbl, current_group_items))
                nav.addWidget(lbl)
                continue
            key, text, *rest = section
            icon = rest[0] if rest else None
            item = NavItem(str(text), icon, height=item_height)
            item.clicked.connect(lambda _checked=False, k=str(key): self._on_click(k))
            self._buttons[str(key)] = item
            if current_group_items is not None:
                current_group_items.append(item)
            else:
                self._ungrouped.append(item)
            nav.addWidget(item)
        nav.addStretch()
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        if footer_text:
            footer = QLabel(footer_text)
            footer.setWordWrap(True)
            footer.setAlignment(Qt.AlignCenter)
            footer.setStyleSheet(
                f"color: {Theme.SIDEBAR_LIGHT_MUTED}; font-size: {Theme.FONT_SIZE_CAPTION}px;"
                "padding: 6px 12px;"
            )
            root.addWidget(footer)

        if on_exit is not None:
            root.addWidget(self._divider())
            exit_item = NavItem("Выход", "fa5s.sign-out-alt")
            exit_item.setCheckable(False)
            exit_item.clicked.connect(lambda _checked=False: on_exit())
            root.addWidget(exit_item)

    def _filter_items(self, text: str) -> None:
        query = (text or "").strip().lower()
        for item in self._ungrouped:
            item.setVisible(not query or query in item.text().lower())
        for label, items in self._groups:
            group_match = bool(query) and query in label.text().lower()
            any_visible = False
            for item in items:
                visible = not query or group_match or query in item.text().lower()
                item.setVisible(visible)
                if visible:
                    any_visible = True
            label.setVisible(any_visible)

    # ------------------------------------------------------------------ UI
    def _build_brand(
        self, title: str, subtitle: str, logo_path: str, variant: str = "compact"
    ) -> QWidget:
        if variant == "large":
            return self._build_large_brand(title, subtitle, logo_path)

        brand = QWidget()
        brand.setFixedHeight(68)
        layout = QHBoxLayout(brand)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setFixedSize(40, 40)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 10px;"
        )
        if logo_path and os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            if not pixmap.isNull():
                logo.setPixmap(
                    pixmap.scaled(
                        32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                )
        if logo.pixmap().isNull() or logo.pixmap().width() == 0:
            logo.setText("ОГЭ")
            logo.setStyleSheet(
                f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 10px;"
                f"color: {Theme.PRIMARY}; font-size: 13px; font-weight: bold;"
            )
        layout.addWidget(logo)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(0)
        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"color: {Theme.TEXT_PRIMARY}; font-size: 15px; font-weight: bold;"
        )
        text.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setStyleSheet(
                f"color: {Theme.SIDEBAR_LIGHT_MUTED}; font-size: {Theme.FONT_SIZE_CAPTION}px;"
            )
            text.addWidget(subtitle_label)
        layout.addLayout(text, 1)
        return brand

    def _build_large_brand(self, title: str, subtitle: str, logo_path: str) -> QWidget:
        """Крупный логотип для главного окна — как в прежней версии."""
        brand = QWidget()
        brand.setFixedHeight(252)
        layout = QVBoxLayout(brand)
        layout.setContentsMargins(16, 16, 16, 8)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignHCenter)

        size = 180
        logo = QLabel()
        logo.setFixedSize(size, size)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet("background: transparent;")

        pixmap = QPixmap(logo_path) if logo_path and os.path.exists(logo_path) else QPixmap()
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            rounded = QPixmap(size, size)
            rounded.fill(Qt.transparent)
            painter = QPainter(rounded)
            painter.setRenderHint(QPainter.Antialiasing)
            clip = QPainterPath()
            clip.addEllipse(0, 0, size, size)
            painter.setClipPath(clip)
            painter.drawPixmap(
                (size - scaled.width()) // 2,
                (size - scaled.height()) // 2,
                scaled,
            )
            painter.end()
            logo.setPixmap(rounded)
        else:
            logo.setText("ОГЭ")
            logo.setStyleSheet(
                f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: {size // 2}px;"
                f"color: {Theme.PRIMARY}; font-size: 34px; font-weight: bold;"
            )
        layout.addWidget(logo, alignment=Qt.AlignHCenter)

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet(
            f"color: {Theme.TEXT_PRIMARY}; font-size: 17px; font-weight: bold;"
            "background: transparent;"
        )
        layout.addWidget(title_label)

        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setAlignment(Qt.AlignCenter)
            subtitle_label.setStyleSheet(
                f"color: {Theme.SIDEBAR_LIGHT_MUTED}; font-size: {Theme.FONT_SIZE_CAPTION}px;"
                "background: transparent;"
            )
            layout.addWidget(subtitle_label)
        return brand

    def _group_label(self, text: str) -> QLabel:
        label = QLabel(text.upper())
        label.setStyleSheet(
            f"color: {Theme.SIDEBAR_LIGHT_MUTED}; font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            "padding: 10px 12px 4px 12px; letter-spacing: 0.6px;"
        )
        return label

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {Theme.SIDEBAR_LIGHT_BORDER};")
        return line

    # ------------------------------------------------------------- behaviour
    def _on_click(self, key: str) -> None:
        self.set_current(key)
        self.selected.emit(key)

    def set_current(self, key: str) -> None:
        self._current = key
        for item_key, button in self._buttons.items():
            button.setChecked(item_key == key)

    def current_key(self) -> str:
        return self._current


class ShellWindow(QMainWindow):
    """Окно с нативной рамкой ОС: светлый сайдбар + стек страниц."""

    def __init__(
        self,
        title: str,
        *,
        min_size: tuple[int, int] = (1000, 650),
        parent: QWidget | None = None,
        fullscreen: bool = False,
    ) -> None:
        super().__init__(parent)
        #: Открывать окно сразу во весь экран, а не развёрнутым окном:
        #: нижние кнопки (например, «Выход» в админке) не должны уезжать.
        self._fullscreen_on_show = bool(fullscreen)
        self.setWindowTitle(title)
        remove_window_close_button(self)
        area = available_geometry(self)
        # Минимум не должен быть больше рабочего стола: иначе на 10"
        # ноутбуке нижние кнопки страниц уезжают за край экрана.
        self.setMinimumSize(
            min(min_size[0], max(560, area.width() - 16)),
            min(min_size[1], max(360, area.height() - 16)),
        )
        self.resize(
            min(1400, area.width()),
            min(900, area.height()),
        )
        self.setStyleSheet(f"QMainWindow {{ background-color: {Theme.BG_BASE}; }}")
        self._auto_maximized = False

        self._central = QWidget()
        self.setCentralWidget(self._central)
        self._root = QHBoxLayout(self._central)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)

        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}
        self._factories: dict[str, object] = {}
        self.sidebar: Sidebar | None = None

    def setup_shell(self, sidebar: Sidebar) -> None:
        self.sidebar = sidebar
        self._root.addWidget(sidebar)
        self._root.addWidget(self.stack, 1)
        sidebar.selected.connect(self.on_sidebar_selected)

    def reset_shell(self) -> None:
        """Убирает содержимое, чтобы собрать его заново под новую тему.

        Перекрасить готовые виджеты нельзя — цвета темы зашиты в их
        ``setStyleSheet``. Поэтому окна с содержимым, зависящим от темы,
        сначала зовут этот метод, затем собирают сайдбар и страницы заново
        (см. ``AdminWindow.rebuild_ui`` и ``StatisticsWindow.rebuild_ui``).
        """
        old = self.takeCentralWidget()
        if old is not None:
            old.setParent(None)
            old.deleteLater()
        self._central = QWidget()
        self.setCentralWidget(self._central)
        self._root = QHBoxLayout(self._central)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)
        self.stack = QStackedWidget()
        self._pages.clear()
        self._factories.clear()
        self.sidebar = None

    def showEvent(self, event) -> None:
        """Первое открытие — сразу на всю рабочую область экрана."""
        super().showEvent(event)
        if self._auto_maximized:
            return
        self._auto_maximized = True
        if self._fullscreen_on_show:
            QTimer.singleShot(0, self, self.showFullScreen)
        else:
            QTimer.singleShot(0, self, self.showMaximized)

    def on_sidebar_selected(self, key: str) -> None:
        """Реакция на клик в меню: по умолчанию просто меняет страницу.

        Окна, которым нужно другое поведение (например, открытие раздела
        отдельным окном), переопределяют этот метод.
        """
        self.select(key)

    def add_page(self, key: str, page) -> None:
        self._factories[key] = page

    def select(self, key: str) -> QWidget | None:
        if key not in self._factories:
            return None
        page = self._pages.get(key)
        if page is None:
            factory = self._factories[key]
            page = factory() if callable(factory) else factory
            self._pages[key] = page
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        if self.sidebar is not None:
            self.sidebar.set_current(key)
        return page

    def current_key(self) -> str:
        return self.sidebar.current_key() if self.sidebar is not None else ""


__all__ = ["NavItem", "ShellWindow", "Sidebar"]
