"""PySide6 frameless main window for OfflineOGE."""
from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt
from PySide6.QtGui import QCursor, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qapp.ui_qt.admin_view import AdminView
from qapp.ui_qt.main_charts import MainCharts, gather_dashboard_stats
from qapp.ui_qt.stats_view import StatsView
from qapp.ui_qt.testing_view import TestingView
from qapp.ui_qt.theme import Theme


SIDEBAR_WIDTH = 280
TOP_BAR_HEIGHT = 44


@dataclass(frozen=True)
class MainWindowState:
    filepath: str
    version: str
    graph_start_date: str = ""
    graph_end_date: str = ""
    organization_name: str = ""


class WindowDragArea(QWidget):
    def __init__(self, window: QMainWindow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._window = window
        self._drag_pos: QPoint | None = None
        self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            if self._window.isMaximized():
                self._window.showNormal()
                self._drag_pos = QPoint(self._window.width() // 2, TOP_BAR_HEIGHT // 2)
            self._window.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and hasattr(self._window, "toggle_maximized"):
            self._window.toggle_maximized()  # type: ignore[attr-defined]
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class NavButton(QWidget):
    def __init__(self, icon: str, text: str, on_click, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._active = False
        self.indicator = QFrame()
        self.indicator.setFixedWidth(4)
        self.indicator.setStyleSheet("background: transparent; border-radius: 2px;")
        self.button = QPushButton(f"{icon}  {text}")
        self.button.setObjectName("NavButton")
        self.button.setFixedHeight(48)
        self.button.clicked.connect(on_click)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 12, 2)
        layout.setSpacing(8)
        layout.addWidget(self.indicator)
        layout.addWidget(self.button, 1)
        effect = QGraphicsOpacityEffect(self.indicator)
        effect.setOpacity(0.0)
        self.indicator.setGraphicsEffect(effect)
        self._indicator_effect = effect

    def set_active(self, active: bool) -> None:
        self._active = active
        self.indicator.setStyleSheet(
            f"background: {Theme.SIDEBAR_INDICATOR if active else 'transparent'}; border-radius: 2px;"
        )
        self.button.setStyleSheet(
            f"background: {Theme.SIDEBAR_HOVER if active else 'transparent'};"
            f"color: {Theme.SIDEBAR_TEXT};"
        )
        animation = QPropertyAnimation(self._indicator_effect, b"opacity", self)
        animation.setDuration(180)
        animation.setStartValue(self._indicator_effect.opacity())
        animation.setEndValue(1.0 if active else 0.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


class MainWindow(QMainWindow):
    def __init__(self, state: MainWindowState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.nav_buttons: list[NavButton] = []
        self.setWindowTitle("OfflineOGE")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setMinimumSize(1100, 700)
        self.resize(1440, 900)
        self._build_ui()
        self._center_on_screen()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(self._build_sidebar())
        right = QWidget()
        right.setObjectName("ContentArea")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self._build_top_bar())
        self.stack = QStackedWidget()
        self.charts = MainCharts(
            self.state.filepath,
            self.state.graph_start_date,
            self.state.graph_end_date,
        )
        self.stack.addWidget(self.charts)
        self.stack.addWidget(TestingView())
        self.stack.addWidget(StatsView())
        self.stack.addWidget(AdminView())
        right_layout.addWidget(self.stack, 1)
        main_layout.addWidget(right, 1)
        self._select_page(0)

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(6)
        logo = self._build_logo()
        layout.addWidget(logo)
        layout.addWidget(self._divider())
        layout.addSpacing(6)
        items = [
            ("▶", "Тестирование", 1),
            ("▣", "Статистика", 2),
            ("⚙", "Администратор", 3),
        ]
        for icon, title, index in items:
            nav = NavButton(icon, title, lambda _checked=False, i=index: self._select_page(i))
            self.nav_buttons.append(nav)
            layout.addWidget(nav)
        layout.addStretch(1)
        if self.state.organization_name:
            org = QLabel(self.state.organization_name)
            org.setObjectName("OrganizationLabel")
            org.setAlignment(Qt.AlignmentFlag.AlignCenter)
            org.setWordWrap(True)
            org.setContentsMargins(14, 10, 14, 10)
            layout.addWidget(org)
        layout.addWidget(self._divider())
        exit_button = NavButton("⎋", "Выход", self.close)
        layout.addWidget(exit_button)
        return sidebar

    def _build_logo(self) -> QWidget:
        logo_box = QWidget()
        logo_box.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        logo_box.mousePressEvent = lambda event: self.show_about_dialog() if event.button() == Qt.MouseButton.LeftButton else None
        layout = QVBoxLayout(logo_box)
        layout.setContentsMargins(12, 0, 12, 6)
        layout.setSpacing(2)
        logo_path = os.path.join(self.state.filepath, "logo.png") if self.state.filepath else ""
        if not os.path.exists(logo_path):
            logo_path = os.path.abspath(os.path.join(os.getcwd(), ".any_files", "pictures", "logo.png"))
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            image_label.setPixmap(pixmap.scaled(156, 156, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            image_label.setText("ОГЭ")
            image_label.setStyleSheet(f"color: {Theme.SIDEBAR_TEXT}; font-size: 40px; font-weight: 700;")
        title = QLabel("Оффлайн ОГЭ")
        title.setObjectName("LogoTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(image_label)
        layout.addWidget(title)
        return logo_box

    def _divider(self) -> QFrame:
        divider = QFrame()
        divider.setObjectName("SidebarDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return divider

    def _build_top_bar(self) -> QWidget:
        top_bar = QWidget()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(TOP_BAR_HEIGHT)
        layout = QHBoxLayout(top_bar)
        layout.setContentsMargins(14, 0, 0, 0)
        layout.setSpacing(0)
        drag = WindowDragArea(self)
        drag_layout = QHBoxLayout(drag)
        drag_layout.setContentsMargins(0, 0, 0, 0)
        self.info_label = QLabel(self._build_info_text())
        self.info_label.setObjectName("TopBarInfo")
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        drag_layout.addWidget(self.info_label)
        layout.addWidget(drag, 1)
        layout.addWidget(self._window_button("—", self.showMinimized, "Свернуть"))
        layout.addWidget(self._window_button("□", self.toggle_maximized, "Развернуть"))
        layout.addWidget(self._window_button("×", self.close, "Закрыть", close=True))
        return top_bar

    def _window_button(self, text: str, handler, tooltip: str, *, close: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("CloseButton" if close else "WindowButton")
        button.setToolTip(tooltip)
        button.setFixedSize(46, TOP_BAR_HEIGHT)
        button.clicked.connect(handler)
        return button

    def _build_info_text(self) -> str:
        graph_start = self._parse_state_date(self.state.graph_start_date)
        graph_end = self._parse_state_date(self.state.graph_end_date)
        period_info = ""
        if self.state.graph_start_date or self.state.graph_end_date:
            parts = []
            if graph_start:
                parts.append(f"с {graph_start:%d.%m.%Y}")
            elif self.state.graph_start_date:
                parts.append(f"с {self.state.graph_start_date}")
            if graph_end:
                parts.append(f"по {graph_end:%d.%m.%Y}")
            elif self.state.graph_end_date:
                parts.append(f"по {self.state.graph_end_date}")
            period_info = f" (Период: {' '.join(parts)})"
        try:
            stats = gather_dashboard_stats(
                self.state.filepath,
                graph_start,
                graph_end,
            ).top_bar
        except Exception:
            stats = None
        if stats is None:
            return f"Загружаем сводку... {self.state.version}".strip()
        task_count = max(0, stats.task_count - 1)
        return (
            f"Заданий в тренажёре: {task_count}. "
            f"Самый трудолюбивый: {stats.top_student_name} ({stats.top_student_tests} шт). "
            f"Тестов пройдено: {stats.total_tests}{period_info}. {self.state.version}"
        )

    @staticmethod
    def _parse_state_date(value: str):
        from qapp.ui_qt.main_charts import _parse_date
        return _parse_date(value)

    def _select_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for offset, nav in enumerate(self.nav_buttons, start=1):
            nav.set_active(offset == index)

    def toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def show_about_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Оффлайн ОГЭ")
        dialog.setModal(True)
        dialog.setFixedSize(560, 360)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)
        title = QLabel("Оффлайн ОГЭ")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color: {Theme.PRIMARY}; font-size: 24px; font-weight: 700;")
        desc = QLabel("Адаптивная система персонализированной\nподготовки к ОГЭ по информатике")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setStyleSheet(f"color: {Theme.TEXT_SECONDARY}; font-size: 14px;")
        body = QHBoxLayout()
        body.setSpacing(28)
        logo = QLabel()
        logo.setFixedSize(126, 126)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_path = os.path.join(self.state.filepath, "logo.png") if self.state.filepath else ""
        if not os.path.exists(logo_path):
            logo_path = os.path.abspath(os.path.join(os.getcwd(), ".any_files", "pictures", "logo.png"))
        if os.path.exists(logo_path):
            logo.setPixmap(QPixmap(logo_path).scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        authors = QLabel("Авторы:\nСиницын В.\nСарычев С.\nФоломкин А.И.")
        authors.setStyleSheet(f"color: {Theme.TEXT_SECONDARY}; font-size: 14px; line-height: 1.3;")
        body.addStretch(1)
        body.addWidget(logo)
        body.addWidget(authors)
        body.addStretch(1)
        version = QLabel(self.state.version)
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version.setStyleSheet(f"color: {Theme.TEXT_MUTED}; font-size: 12px;")
        close = QPushButton("Закрыть")
        close.setObjectName("PrimaryButton")
        close.clicked.connect(dialog.accept)
        layout.addWidget(title)
        layout.addWidget(desc)
        layout.addLayout(body)
        layout.addWidget(version)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignCenter)
        dialog.exec()

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        self.move(
            geometry.center().x() - self.width() // 2,
            geometry.center().y() - self.height() // 2,
        )

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
