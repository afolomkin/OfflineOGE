from __future__ import annotations

import os

from PySide6.QtCore import QPoint, Qt, QSize
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qapp.router import Router
from qapp.state import AppState
from qapp.theme import Theme
from qapp.views.admin_view import AdminView
from qapp.views.main_charts import MainChartsView
from qapp.views.stats_view import StatsView
from qapp.views.testing_view import TestingView


class WindowDragArea(QFrame):
    def __init__(self, window: QMainWindow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._window = window
        self._drag_position: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_position = (
                event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            )
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if self._window.isMaximized():
                self._window.showNormal()
                self._drag_position = QPoint(self._window.width() // 2, 18)
            self._window.move(event.globalPosition().toPoint() - self._drag_position)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_position = None
        event.accept()


class NavButton(QWidget):
    def __init__(self, icon: str, text: str, on_click, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.indicator = QFrame(self)
        self.indicator.setObjectName("NavIndicator")
        self.indicator.setProperty("active", "false")
        self.indicator.setFixedWidth(4)
        self.button = QPushButton(f"{icon}  {text}", self)
        self.button.setObjectName("NavButton")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setFixedHeight(48)
        self.button.clicked.connect(on_click)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 16, 3)
        layout.setSpacing(8)
        layout.addWidget(self.indicator)
        layout.addWidget(self.button, 1)

    def set_active(self, active: bool) -> None:
        value = "true" if active else "false"
        self.indicator.setProperty("active", value)
        self.button.setProperty("active", value)
        self.indicator.style().unpolish(self.indicator)
        self.indicator.style().polish(self.indicator)
        self.button.style().unpolish(self.button)
        self.button.style().polish(self.button)


class MainWindow(QMainWindow):
    def __init__(self, state: AppState, router: Router) -> None:
        super().__init__()
        self.state = state
        self.router = router
        self._nav_buttons: dict[str, NavButton] = {}
        self.setWindowTitle("OfflineOGE")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setMinimumSize(1100, 720)
        self.resize(1360, 820)
        root = QWidget(self)
        root.setObjectName("RootWindow")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_sidebar())
        root_layout.addWidget(self._build_content(), 1)
        self.router.install(self.content_stack)
        self._install_routes()
        self.navigate("main")

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame(self)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(280)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 22, 0, 18)
        layout.setSpacing(8)
        logo = self._build_logo(sidebar)
        layout.addWidget(logo)
        layout.addSpacing(20)
        for route, icon, text in [
            ("testing", "📝", "Тестирование"),
            ("stats", "📊", "Статистика"),
            ("admin", "⚙", "Администратор"),
        ]:
            nav = NavButton(icon, text, lambda checked=False, route=route: self.navigate(route), sidebar)
            self._nav_buttons[route] = nav
            layout.addWidget(nav)
        layout.addStretch(1)
        org_label = QLabel(self.state.organization_name or "OfflineOGE", sidebar)
        org_label.setObjectName("OrgLabel")
        org_label.setWordWrap(True)
        org_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        org_label.setContentsMargins(18, 0, 18, 0)
        layout.addWidget(org_label)
        exit_button = QPushButton("⏻  Выход", sidebar)
        exit_button.setObjectName("ExitButton")
        exit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_button.setFixedHeight(48)
        exit_button.clicked.connect(QApplication.quit)
        exit_layout = QHBoxLayout()
        exit_layout.setContentsMargins(12, 4, 16, 0)
        exit_layout.addWidget(exit_button)
        layout.addLayout(exit_layout)
        return sidebar

    def _build_logo(self, parent: QWidget) -> QWidget:
        wrapper = QWidget(parent)
        wrapper.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(8)
        logo_label = QLabel(wrapper)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_label.setFixedHeight(132)
        logo_path = os.path.join(self.state.filepath, "logo.png") if self.state.filepath else ""
        fallback_path = ".any_files/pictures/logo.png"
        pixmap = QPixmap(logo_path if logo_path and os.path.exists(logo_path) else fallback_path)
        if not pixmap.isNull():
            logo_label.setPixmap(
                pixmap.scaled(
                    QSize(128, 128),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            logo_label.setText("ОГЭ")
            logo_label.setObjectName("LogoTitle")
        title = QLabel("Оффлайн ОГЭ", wrapper)
        title.setObjectName("LogoTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo_label)
        layout.addWidget(title)
        wrapper.mousePressEvent = lambda event: self.show_about()
        return wrapper

    def _build_content(self) -> QFrame:
        panel = QFrame(self)
        panel.setObjectName("ContentPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_top_bar())
        self.content_stack = QStackedWidget(panel)
        self.content_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.content_stack, 1)
        return panel

    def _build_top_bar(self) -> QFrame:
        top_bar = QFrame(self)
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(44)
        layout = QHBoxLayout(top_bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        drag_area = WindowDragArea(self, top_bar)
        drag_layout = QHBoxLayout(drag_area)
        drag_layout.setContentsMargins(16, 0, 16, 0)
        self.stats_label = QLabel(self._stats_text(), drag_area)
        self.stats_label.setObjectName("TopStats")
        self.stats_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        drag_layout.addWidget(self.stats_label, 1)
        layout.addWidget(drag_area, 1)
        layout.addWidget(self._window_button("—", self.showMinimized, "WindowButton"))
        layout.addWidget(self._window_button("□", self._toggle_maximized, "WindowButton"))
        layout.addWidget(self._window_button("×", self.close, "CloseButton"))
        return top_bar

    def _window_button(self, text: str, slot, object_name: str) -> QPushButton:
        button = QPushButton(text, self)
        button.setObjectName(object_name)
        button.setFixedSize(48, 44)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def _install_routes(self) -> None:
        self.router.add_route("main", MainChartsView(self))
        self.router.add_route("testing", TestingView())
        self.router.add_route("stats", StatsView())
        self.router.add_route("admin", AdminView())

    def navigate(self, route: str) -> None:
        self.router.navigate(route)
        for name, button in self._nav_buttons.items():
            button.set_active(name == route)

    def _toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _stats_text(self) -> str:
        task_count, total_tests, active_student = self._safe_stats()
        return (
            f"Всего заданий: {task_count}. "
            f"Активный ученик: {active_student}. "
            f"Всего тестов: {total_tests}. "
            f"{self.state.vers}"
        )

    def _safe_stats(self) -> tuple[int, int, str]:
        if not self.state.filepath:
            return self.state.task_count, self.state.total_tests, self.state.active_student
        db_path = os.path.join(self.state.filepath, "database.db")
        if not os.path.exists(db_path):
            return self.state.task_count, self.state.total_tests, self.state.active_student
        try:
            import sqlite3

            conn = sqlite3.connect(db_path)
            try:
                task_count = int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] or 0)
                total_tests = int(conn.execute("SELECT COUNT(*) FROM test_history").fetchone()[0] or 0)
                row = conn.execute(
                    """
                    SELECT TRIM(COALESCE(s.lname, '') || ' ' || COALESCE(s.fname, '')),
                           COUNT(*) AS cnt
                    FROM test_history th
                    LEFT JOIN students s ON s.id = th.student_id
                    WHERE s.lname IS NOT NULL AND s.lname != ''
                    GROUP BY th.student_id
                    ORDER BY cnt DESC
                    LIMIT 1
                    """
                ).fetchone()
            finally:
                conn.close()
            active_student = row[0] if row and row[0] else self.state.active_student
            self.state.task_count = task_count
            self.state.total_tests = total_tests
            self.state.active_student = active_student
            return task_count, total_tests, active_student
        except Exception:
            return self.state.task_count, self.state.total_tests, self.state.active_student

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "О программе",
            "Оффлайн ОГЭ\n\nАдаптивная система персонализированной подготовки к ОГЭ по информатике.",
        )
