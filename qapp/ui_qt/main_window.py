import os
import sys

import qtawesome as qta

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFrame,
    QPushButton, QLabel, QStackedWidget, QApplication, QDialog,
    QGraphicsDropShadowEffect
)
from PySide6.QtCore import Qt, QPoint, QTimer, QSize
from PySide6.QtGui import QMouseEvent, QIcon, QFont

from app import _state
from app.core import settings_repo
from qapp.testing.training import TrainingWindow
from app.stats.hub import StatisticsHubWindow
from qapp.admin.panel import AdminPanelWindow
from qapp.ui_qt.theme import Theme
from qapp.ui_qt.main_charts import ChartPanel


class _AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("О программе")
        self.setFixedSize(560, 340)
        self.setStyleSheet(f"QDialog {{ background-color: {Theme.BG_PANEL}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        h = QFrame()
        h.setStyleSheet(f"background-color: {Theme.PRIMARY}; min-height: 56px;")
        hl = QHBoxLayout(h)
        hl.setContentsMargins(20, 0, 20, 0)
        t = QLabel("OfflineOGE")
        t.setStyleSheet(f"color: white; font-size: 18px; font-weight: bold; font-family: {Theme.FONT_FAMILY};")
        hl.addWidget(t)
        layout.addWidget(h)

        b = QVBoxLayout()
        b.setContentsMargins(24, 20, 24, 20)
        b.setSpacing(12)
        d = QLabel("Адаптивная система персонализированной\nподготовки к ОГЭ по информатике")
        d.setAlignment(Qt.AlignCenter)
        d.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_SECONDARY};")
        b.addWidget(d)
        a = QLabel("Авторы:\nСиницын В.\nСарычев С.\nФоломкин А.И.")
        a.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; padding-left: 10px;")
        b.addWidget(a)
        btn = QPushButton("Закрыть")
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {Theme.PRIMARY}; color: white; border: none;
                border-radius: 6px; padding: 8px 28px; font-size: 13px; font-weight: bold; }}
            QPushButton:hover {{ background-color: {Theme.PRIMARY_HOVER}; }}
        """)
        btn.clicked.connect(self.accept)
        b.addWidget(btn, alignment=Qt.AlignCenter)
        layout.addLayout(b)


class _TopBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self._drag_pos = QPoint()

        self.setStyleSheet("background-color: #2D3748;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 0, 0)
        layout.setSpacing(0)

        layout.addStretch()

        self.info_label = QLabel("Загружаем сводку...")
        self.info_label.setAlignment(Qt.AlignCenter)
        self.info_label.setStyleSheet("color: #FFFFFF; font-size: 11px; background: transparent;")
        layout.addWidget(self.info_label)

        layout.addStretch()

        for icon_name, tooltip, is_close in [
            ('─', 'Свернуть', False),
            ('□', 'Развернуть', False),
            ('✕', 'Закрыть', True),
        ]:
            btn = QPushButton(icon_name)
            btn.setToolTip(tooltip)
            btn.setFixedSize(46, 40)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: #FFFFFF; border: none;
                    border-radius: 0; font-size: 16px; font-weight: normal;
                }}
                QPushButton:hover {{
                    background-color: {Theme.DANGER if is_close else '#4A5568'};
                }}
            """)
            layout.addWidget(btn)
            if is_close:
                self.close_btn = btn
            elif '□' in icon_name:
                self.max_btn = btn
            else:
                self.min_btn = btn

    def mousePressEvent(self, e: QMouseEvent):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPosition().toPoint()

    def mouseMoveEvent(self, e: QMouseEvent):
        if e.buttons() == Qt.LeftButton:
            w = self.window()
            w.move(w.pos() + e.globalPosition().toPoint() - self._drag_pos)
            self._drag_pos = e.globalPosition().toPoint()


class _SidebarBtn(QPushButton):
    def __init__(self, icon_name: str, text: str, parent=None):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self._update_icon(Theme.SIDEBAR_TEXT)
        self.setFixedHeight(52)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.SIDEBAR}; color: {Theme.SIDEBAR_TEXT};
                font-size: 15px; font-weight: 500; text-align: left;
                padding: 0 20px 0 24px; border: none;
                border-left: 4px solid transparent;
            }}
            QPushButton:hover {{
                background-color: {Theme.SIDEBAR_HOVER};
                border-left: 4px solid {Theme.SIDEBAR_INDICATOR};
            }}
        """)

    def _update_icon(self, color):
        try:
            self.setIcon(qta.icon(self._icon_name, color=color))
            self.setIconSize(QSize(18, 18))
        except:
            pass

    def flash(self):
        old = self.styleSheet()
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.SIDEBAR}; color: {Theme.SIDEBAR_TEXT};
                font-size: 15px; font-weight: 500; text-align: left;
                padding: 0 20px 0 24px; border: none;
                border-left: 4px solid {Theme.WARNING};
            }}
        """)
        QTimer.singleShot(250, lambda: self.setStyleSheet(old))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"OfflineOGE {_state.vers}" if _state.vers else "OfflineOGE")
        self.setWindowFlags(Qt.FramelessWindowHint)

        screen = QApplication.primaryScreen().geometry()
        w, h = int(screen.width() * 0.92), int(screen.height() * 0.88)
        self.setGeometry((screen.width()-w)//2, (screen.height()-h)//2, w, h)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        main_layout.addWidget(self._build_sidebar())
        main_layout.addWidget(self._build_right_panel(), 1)

        self._update_top_bar_stats()

    def _build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(280)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)

        logo_path = os.path.join(_state.filepath, "logo.png") if _state.filepath else ""

        lw = QWidget()
        lw.setStyleSheet("background: transparent;")
        ll = QVBoxLayout(lw)
        ll.setAlignment(Qt.AlignCenter)
        ll.setSpacing(4)

        self.logo_btn = QPushButton()
        self.logo_btn.setCursor(Qt.PointingHandCursor)
        self.logo_btn.setFixedSize(260, 260)
        self.logo_btn.clicked.connect(self._show_about)
        if logo_path and os.path.exists(logo_path):
            self.logo_btn.setIcon(QIcon(logo_path))
            self.logo_btn.setIconSize(QSize(220, 220))
            self.logo_btn.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 130px; }")
        else:
            self.logo_btn.setText("ОГЭ")
            self.logo_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Theme.SIDEBAR_HOVER}; color: {Theme.SIDEBAR_TEXT};
                    border: none; border-radius: 130px; font-size: 48px; font-weight: bold;
                }}
            """)
        ll.addWidget(self.logo_btn, alignment=Qt.AlignCenter)

        lt = QLabel("OfflineOGE")
        lt.setAlignment(Qt.AlignCenter)
        lt.setStyleSheet(f"color: {Theme.SIDEBAR_TEXT}; font-size: 18px; font-weight: bold; background: transparent;")
        lt.setCursor(Qt.PointingHandCursor)
        lt.mousePressEvent = lambda e: self._show_about() if e.button() == Qt.LeftButton else None
        ll.addWidget(lt)
        layout.addWidget(lw)

        div = QFrame()
        div.setFixedHeight(1)
        div.setStyleSheet(f"background-color: {Theme.SIDEBAR_DIVIDER};")
        layout.addWidget(div)
        layout.addSpacing(6)

        self.btns = []
        for icon, text, idx in [
            ('fa5s.play-circle', 'Тестирование', 0),
            ('fa5s.chart-bar', 'Статистика', 1),
            ('fa5s.cog', 'Администратор', 2),
        ]:
            btn = _SidebarBtn(icon, text)
            btn.clicked.connect(lambda checked=False, i=idx, b=btn: (b.flash(), self._nav_click(i)))
            layout.addWidget(btn)
            self.btns.append(btn)

        layout.addStretch()

        org_name = settings_repo.get_setting(_state.filepath, "organization_name", "") if _state.filepath else ""
        if org_name:
            ol = QLabel(org_name)
            ol.setAlignment(Qt.AlignCenter)
            ol.setWordWrap(True)
            ol.setStyleSheet(f"color: {Theme.SIDEBAR_TEXT_MUTED}; font-size: 11px; background: transparent; padding: 4px 12px;")
            layout.addWidget(ol)

        div2 = QFrame()
        div2.setFixedHeight(1)
        div2.setStyleSheet(f"background-color: {Theme.SIDEBAR_DIVIDER};")
        layout.addWidget(div2)

        exit_btn = _SidebarBtn('fa5s.sign-out-alt', 'Выход')
        exit_btn.clicked.connect(self._exit_app)
        layout.addWidget(exit_btn)

        return sidebar

    def _nav_click(self, idx: int):
        if _state.nachalo is None:
            print("[Qt] _state.nachalo not set — skipping")
            return
        def _create():
            try:
                if idx == 0:
                    TrainingWindow()
                elif idx == 1:
                    StatisticsHubWindow(_state.nachalo)
                elif idx == 2:
                    AdminPanelWindow()
            except Exception as ex:
                print(f"[Qt] Tk window error: {ex}")
        _state.nachalo.after(0, _create)

    def _build_right_panel(self):
        self.top_bar = _TopBar()
        self.top_bar.min_btn.clicked.connect(self.showMinimized)
        self.top_bar.max_btn.clicked.connect(self._toggle_max)
        self.top_bar.close_btn.clicked.connect(self._exit_app)

        self.stacked = QStackedWidget()
        self.chart_panel = ChartPanel()
        self.stacked.addWidget(self.chart_panel)

        panel = QFrame()
        panel.setStyleSheet(f"background-color: {Theme.BG_BASE}; border: none;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.top_bar)
        layout.addWidget(self.stacked, 1)
        return panel

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
            self.top_bar.max_btn.setText("□")
        else:
            self.showMaximized()
            self.top_bar.max_btn.setText("❐")

    def _exit_app(self):
        try:
            from app.core.network_guard import NetworkGuard
            NetworkGuard.unblock_internet()
        except: pass
        if _state.nachalo is not None:
            _state.nachalo.after(0, _state.nachalo.destroy)
        QApplication.quit()

    def _show_about(self):
        _AboutDialog(self).exec()

    def _update_top_bar_stats(self):
        from qapp.ui_qt.main_charts import _ChartData
        d = _ChartData()
        d.collect()
        ver = _state.vers or ""
        text = f"Заданий в тренажёре: {d.total_tasks}. Самый трудолюбивый: {d.top_student} ({d.top_tests} шт). Тестов пройдено: {d.total_tests}. {ver}".strip()
        self.top_bar.info_label.setText(text)
