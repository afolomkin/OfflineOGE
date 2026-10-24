import os
import sys

import qtawesome as qta

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFrame,
    QPushButton, QLabel, QStackedWidget, QApplication, QDialog,
    QGraphicsDropShadowEffect, QGraphicsOpacityEffect
)
from PySide6.QtCore import Qt, QPoint, QTimer, QSize, QPropertyAnimation, QEasingCurve, QRect, QRectF, QPointF, Property
from PySide6.QtGui import QMouseEvent, QIcon, QFont, QColor, QPainter, QPainterPath, QPixmap, QLinearGradient

from app import _state
from app.core import settings_repo
from app.admin.panel import AdminPanelWindow
from app.ui_qt.theme import Theme
from app.ui_qt.main_charts import ChartPanel
from app.ui_qt.testing_view import TestingView


class _GradientHeader(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue = 145.0
        self._dir = 1.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._shift)
        self._timer.start(80)

    def _shift(self):
        self._hue += self._dir * 0.3
        if self._hue >= 175.0:
            self._hue = 175.0
            self._dir = -1.0
        elif self._hue <= 145.0:
            self._hue = 145.0
            self._dir = 1.0
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        path = QPainterPath()
        path.addRoundedRect(QRectF(r), 16, 16)
        clip = QPainterPath()
        clip.addRect(QRectF(r))
        clip_path = clip.intersected(path)
        p.setClipPath(clip_path)

        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        h = self._hue
        grad.setColorAt(0, QColor.fromHsv(int(h), 185, 225))
        grad.setColorAt(0.5, QColor.fromHsv(int(h + 15), 170, 205))
        grad.setColorAt(1, QColor.fromHsv(int(h + 30), 155, 185))
        p.fillRect(r, grad)

        shimmer = QLinearGradient(r.topLeft(), r.topRight())
        shimmer.setColorAt(0, QColor(255, 255, 255, 0))
        shimmer.setColorAt(0.45, QColor(255, 255, 255, 18))
        shimmer.setColorAt(0.55, QColor(255, 255, 255, 18))
        shimmer.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillRect(r, shimmer)

        p.setPen(Qt.NoPen)
        for cx, cy, rad, alpha in [(30, 30, 60, 8), (r.width()-60, r.height()-20, 40, 6), (r.width()//2, -10, 50, 5)]:
            p.setBrush(QColor(255, 255, 255, alpha))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        p.end()


class _AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("О программе")
        self.setFixedSize(620, 560)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - 620) // 2, (screen.height() - 560) // 2)

        outer = QFrame(self)
        outer.setObjectName("about-outer")
        outer.setGeometry(10, 10, 600, 540)
        outer.setStyleSheet(f"""
            QFrame#about-outer {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 16px;
            }}
        """)
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(50)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor("#60000000"))
        outer.setGraphicsEffect(shadow)

        lo = QVBoxLayout(outer)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(0)

        header = _GradientHeader()
        header.setFixedHeight(150)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(36, 0, 36, 0)
        hl.setSpacing(24)

        logo_path = os.path.join(_state.filepath, "logo.png") if _state.filepath else ""
        logo_label = QLabel()
        logo_label.setFixedSize(100, 100)
        logo_label.setAlignment(Qt.AlignCenter)
        if logo_path and os.path.exists(logo_path):
            pix = QPixmap(logo_path).scaled(100, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if not pix.isNull():
                rounded = QPixmap(100, 100)
                rounded.fill(QColor("transparent"))
                p = QPainter(rounded)
                p.setRenderHint(QPainter.Antialiasing)
                path = QPainterPath()
                path.addEllipse(0, 0, 100, 100)
                p.setClipPath(path)
                p.drawPixmap(0, 0, pix)
                p.end()
                logo_label.setPixmap(rounded)
            else:
                logo_label.setText("📘")
                logo_label.setStyleSheet("font-size: 48px; color: white; background: transparent;")
        else:
            logo_label.setText("📘")
            logo_label.setStyleSheet("font-size: 48px; color: white; background: transparent;")

        logo_shadow = QGraphicsDropShadowEffect()
        logo_shadow.setBlurRadius(12)
        logo_shadow.setOffset(0, 3)
        logo_shadow.setColor(QColor("#60000000"))
        logo_label.setGraphicsEffect(logo_shadow)
        hl.addWidget(logo_label, alignment=Qt.AlignVCenter)

        text_block = QWidget()
        text_block.setStyleSheet("background: transparent;")
        tbl = QVBoxLayout(text_block)
        tbl.setContentsMargins(0, 0, 0, 0)
        tbl.setSpacing(4)

        title = QLabel("OfflineOGE")
        title.setStyleSheet("color: white; font-size: 28px; font-weight: bold; background: transparent; letter-spacing: 1px;")
        tbl.addWidget(title)

        ver = _state.vers or "Версия 3.5.9_210526"
        vlabel = QLabel(ver)
        vlabel.setStyleSheet("color: rgba(255,255,255,0.85); font-size: 14px; background: transparent; letter-spacing: 0.5px;")
        tbl.addWidget(vlabel)

        subtitle = QLabel(f"Персонализированная подготовка к {_state.oge_title}")
        subtitle.setStyleSheet(f"color: {Theme.TEXT_PRIMARY}; font-size: 11px; background: transparent;")
        tbl.addWidget(subtitle)

        hl.addWidget(text_block, alignment=Qt.AlignVCenter)
        hl.addStretch()
        lo.addWidget(header)

        body = QVBoxLayout()
        body.setContentsMargins(32, 24, 32, 24)
        body.setSpacing(20)

        desc_bg = QLabel(f"Адаптивная система персонализированной\nподготовки к {_state.oge_title}")
        desc_bg.setAlignment(Qt.AlignCenter)
        desc_bg.setStyleSheet(f"font-size: 14px; color: {Theme.TEXT_SECONDARY}; font-weight: 500; padding: 8px 0;")
        body.addWidget(desc_bg)

        info_card = QFrame()
        info_card.setObjectName("about-card")
        info_card.setStyleSheet(f"""
            QFrame#about-card {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 16px;
            }}
        """)
        card_shadow = QGraphicsDropShadowEffect()
        card_shadow.setBlurRadius(20)
        card_shadow.setOffset(0, 4)
        card_shadow.setColor(QColor("#10000000"))
        info_card.setGraphicsEffect(card_shadow)
        icl = QVBoxLayout(info_card)
        icl.setContentsMargins(24, 18, 24, 18)
        icl.setSpacing(10)

        authors_title = QLabel("Авторский коллектив")
        authors_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; background: transparent; letter-spacing: 0.3px;")
        icl.addWidget(authors_title)

        for name, role in [
            ("Фоломкин А.И.", "Руководитель проекта"),
            ("Сарычев Семён", "Разработчик"),
            ("Синицын Владислав", "Разработчик"),
        ]:
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(10)
            dot = QLabel("◆")
            dot.setStyleSheet(f"color: {Theme.PRIMARY}; font-size: 7px; background: transparent;")
            rl.addWidget(dot)
            nl = QLabel(name)
            nl.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_PRIMARY}; background: transparent;")
            rl.addWidget(nl)
            rl.addStretch()
            role_badge = QLabel(role)
            role_badge.setStyleSheet(f"""
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                font-size: 10px;
                font-weight: bold;
                padding: 2px 10px;
                border-radius: 8px;
            """)
            rl.addWidget(role_badge)
            icl.addWidget(row)

        body.addWidget(info_card)

        btn = QPushButton("Закрыть")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none;
                border-radius: 12px; padding: 14px 48px;
                font-size: 15px; font-weight: bold; letter-spacing: 0.5px;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
        """)
        btn_shadow = QGraphicsDropShadowEffect()
        btn_shadow.setBlurRadius(16)
        btn_shadow.setOffset(0, 4)
        btn_shadow.setColor(QColor("#302563EB"))
        btn.setGraphicsEffect(btn_shadow)
        btn.clicked.connect(self.accept)
        body.addWidget(btn, alignment=Qt.AlignCenter)

        lo.addLayout(body)

        self._outer = outer
        self._pop_in()

    def _pop_in(self):
        self._fade_eff = QGraphicsOpacityEffect()
        self._fade_eff.setOpacity(0.0)
        self._outer.setGraphicsEffect(self._fade_eff)

        self._fade_anim = QPropertyAnimation(self._fade_eff, b"opacity")
        self._fade_anim.setDuration(300)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._pop_anim = QPropertyAnimation(self, b"geometry")
        r = self.geometry()
        margin = int(r.width() * 0.06)
        small = QRect(r.x() + margin, r.y() + margin,
                      r.width() - margin * 2, r.height() - margin * 2)
        self._pop_anim.setDuration(400)
        self._pop_anim.setStartValue(small)
        self._pop_anim.setEndValue(r)
        self._pop_anim.setEasingCurve(QEasingCurve.OutBack)

        self._fade_anim.start()
        self._pop_anim.start()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.accept()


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
        win_title = f"OfflineOGE — {_state.oge_title}" if _state.oge_title else "OfflineOGE"
        if _state.vers:
            win_title += f" {_state.vers}"
        self.setWindowTitle(win_title)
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
        self._stats_window = None
        self._admin_window = None

        from app.ui_qt.bridge import app_bridge
        app_bridge.charts_refresh.connect(self._on_charts_refresh)
        app_bridge.open_draft_review.connect(
            self._on_open_draft_review, Qt.QueuedConnection
        )

    def _on_open_draft_review(self, test_info, initial_task_idx):
        """Открывает Qt-окно черновиков по сигналу из Tk-админки (мост)."""
        try:
            from app.ui_qt.testing.draft_review import DraftReviewWindow

            window = DraftReviewWindow(
                None,
                test_info=dict(test_info or {}),
                initial_task_idx=int(initial_task_idx or 0),
            )
            window.showMaximized()
            window.raise_()
            window.activateWindow()
        except Exception as e:
            print(f"[MainWindow] ошибка открытия черновика: {e}")

    def _on_charts_refresh(self):
        self.chart_panel.refresh()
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
        self.logo_btn.setFocusPolicy(Qt.NoFocus)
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
        if idx == 0:
            self.stacked.setCurrentWidget(self.testing_panel)
            self.testing_panel._load_students()
            return
        if idx == 1:
            self._open_stats_window()
            return
        if idx == 2 and os.environ.get("OGE_TK_ADMIN") != "1":
            self._open_admin_window()
            return
        if _state.nachalo is None:
            print("[Qt] _state.nachalo not set — skipping")
            return
        def _create():
            try:
                AdminPanelWindow()
            except Exception as ex:
                print(f"[Qt] Tk window error: {ex}")
        _state.nachalo.after(0, _create)

    def _open_admin_window(self):
        """Открыть Qt-админку (основной вход; OGE_TK_ADMIN=1 — легаси Tk)."""
        from app.ui_qt.admin.window import open_admin_window

        if self._admin_window is not None:
            self._admin_window.showMaximized()
            self._admin_window.raise_()
            self._admin_window.activateWindow()
            return

        window = open_admin_window(self)
        if window is None:
            return
        self._admin_window = window
        window.closed.connect(self._on_admin_closed)
        window.exit_requested.connect(self._exit_app)
        window.showMaximized()
        window.raise_()
        window.activateWindow()

    def _on_admin_closed(self):
        self._admin_window = None

    def _open_stats_window(self):
        """Открыть Qt-статистику (основной вход по клику на вкладку)."""
        from app.ui_qt.stats.window import StatisticsWindow

        if self._stats_window is not None:
            self._stats_window.showMaximized()
            self._stats_window.raise_()
            self._stats_window.activateWindow()
            return

        window = StatisticsWindow()
        self._stats_window = window
        window.closed.connect(self._on_stats_closed)
        window.showMaximized()
        window.raise_()
        window.activateWindow()

    def _on_stats_closed(self):
        self._stats_window = None

    def _build_right_panel(self):
        self.top_bar = _TopBar()
        self.top_bar.min_btn.clicked.connect(self.showMinimized)
        self.top_bar.max_btn.clicked.connect(self._toggle_max)
        self.top_bar.close_btn.clicked.connect(self._exit_app)

        self.stacked = QStackedWidget()
        self.chart_panel = ChartPanel()
        self.stacked.addWidget(self.chart_panel)
        self.testing_panel = TestingView()
        self.stacked.addWidget(self.testing_panel)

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
        from app.ui_qt.main_charts import _ChartData
        d = _ChartData()
        d.collect()
        ver = _state.vers or ""
        text = f"Заданий в тренажёре: {d.total_tasks}. Самый трудолюбивый: {d.top_student} ({d.top_tests} шт). Тестов пройдено: {d.total_tests}. {ver}".strip()
        self.top_bar.info_label.setText(text)
