import os
import sys
import threading
import time
from datetime import datetime

import qtawesome as qta

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFrame,
    QPushButton, QLabel, QStackedWidget, QApplication, QDialog,
    QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QMessageBox
)
from PySide6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve, QRect, QRectF, QPointF, QEvent,
    QObject, Signal
)
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPixmap,
    QLinearGradient,
)

from app import _state
from app.core import (
    eggs as egg_registry,
    presence,
    settings_repo,
    test_history_repo,
    theme_state,
    workspace,
    write_lease,
    write_lock,
    writer_lease,
)
from app.core.student_profile_repo import load_profile
from app.core.subject_profile import load_subject_profile
from app.version import APP_VERSION
from app.testing.practice_variant import (
    PRACTICE_TASK_COUNT,
    SKILL_PRACTICE_TASK_COUNT,
    build_practice_images,
    build_skill_practice,
    build_warmup_images,
)
from app.ui_qt.design.shell import Sidebar
from app.ui_qt.design.widgets import (
    available_geometry,
    fit_window_to_screen,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.theme import Theme
from app.ui_qt.student.cabinet import StudentProfilePage
from app.ui_qt.student.picker import StudentPickerDialog
from app.ui_qt.online_student import OnlineStudentSession
from app.ui_qt.lan_monitor_student import LanMonitorStudent
from app.ui_qt.remote_assist import RemoteAssistController
from app.ui_qt.testing_view import TestingView
from app.ui_qt import new_year as ui_new_year
from app.ui_qt.new_year_garland import GarlandOverlay


class _ChartLoadSignals(QObject):
    """Мост из фонового потока загрузки графиков в поток Qt."""

    ready = Signal(object)
    failed = Signal(str)


class _RollbackSignals(QObject):
    """Мост из фонового потока автоматического отката в поток Qt."""

    finished = Signal(object)
    failed = Signal(str)


class _PresenceWriter:
    """Фоновая запись отметки «кто сейчас работает с программой».

    Heartbeat — это ``makedirs`` + ``json.dump`` + ``os.replace`` в общей
    папке на сетевом диске. На отвалившейся шаре каждый вызов висит
    десятками секунд, поэтому в потоке Qt ему не место: окно замирало бы
    на каждом переключении страницы и раз в полминуты.

    События не копятся: хранится только последняя отметка, а ждущий поток
    всё равно пишет лишь её. Флаг ``_busy`` показывает, что запись идёт.
    """

    #: Как часто поток просыпается сам, если его не будили.
    IDLE_SECONDS = 5.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entry: tuple[str, presence.PresenceEntry] | None = None
        self._wake = threading.Event()
        self._stop_event = threading.Event()
        self._busy = False
        self._error_logged = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._loop,
            name="presence-beat",
            daemon=True,
        )
        self._thread.start()

    def submit(self, filepath: str, entry: presence.PresenceEntry) -> None:
        """Кладёт свежую отметку вместо старой: очередь не растёт."""
        if not filepath or self._stop_event.is_set():
            return
        with self._lock:
            self._entry = (filepath, entry)
        self._wake.set()

    @property
    def busy(self) -> bool:
        return self._busy

    def stop(self) -> None:
        self._stop_event.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            self._wake.wait(self.IDLE_SECONDS)
            self._wake.clear()
            if self._stop_event.is_set():
                return
            with self._lock:
                job = self._entry
                self._entry = None
            if job is None:
                continue
            filepath, entry = job
            self._busy = True
            try:
                ok = presence.write_entry(filepath, entry)
            except Exception as exc:  # noqa: BLE001 — фон не должен падать
                ok = False
                print(f"[presence] отметка активности: {exc}")
            finally:
                self._busy = False
            if not ok and not self._error_logged:
                self._error_logged = True
                print(
                    "[presence] счётчик онлайн недоступен: "
                    "нет записи в папку данных"
                )
            if self._stop_event.is_set():
                # Программу уже закрывают: запись могла лечь после того,
                # как её убрали, — снимаем отметку повторно.
                try:
                    presence.remove_entry(filepath, entry.instance_id)
                except Exception:  # noqa: BLE001 — выход из программы
                    pass
                return


def _cleanup_presence_async(filepath: str) -> None:
    """Уборка старых отметок в фоне: ``os.listdir`` сетевой папки."""
    if not filepath:
        return

    def worker() -> None:
        try:
            presence.cleanup_old(filepath)
        except Exception as exc:  # noqa: BLE001 — уборка необязательна
            print(f"[presence] очистка старых записей: {exc}")
        try:
            # Заявки «кто пишет» от давно закрытых копий: иначе админка
            # показывала бы их как вероятных держателей блокировки.
            write_lease.cleanup_old(filepath)
        except Exception as exc:  # noqa: BLE001 — уборка необязательна
            print(f"[write_lease] очистка старых заявок: {exc}")
        try:
            # Heartbeat и пробы замка записи от старых запусков.
            write_lock.cleanup_old(filepath)
        except Exception as exc:  # noqa: BLE001 — уборка необязательна
            print(f"[write_lock] очистка старых файлов замка: {exc}")
        try:
            # Аренды прежнего механизма «один писатель»: их никто не снимал
            # при аварийном завершении, и папка замков росла без предела.
            writer_lease.cleanup_old(filepath)
        except Exception as exc:  # noqa: BLE001 — уборка необязательна
            print(f"[writer_lease] очистка старых аренд: {exc}")

    threading.Thread(
        target=worker, name="presence-cleanup", daemon=True
    ).start()


class _ChartPlaceholder(QWidget):
    """Лёгкая заглушка главной страницы до фоновой загрузки графиков.

    Позволяет показать окно, не дожидаясь импорта matplotlib и построения
    диаграмм — именно они дают заметную задержку после запуска exe.
    """

    profile_requested = Signal()
    testing_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        page_background(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._hint = QLabel(
            "Загрузка графиков…\nМеню уже доступно: можно перейти в «Тестирование»."
        )
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet(
            f"color: {Theme.TEXT_MUTED}; font-size: {Theme.FONT_SIZE_BODY}px;"
            " background: transparent;"
        )
        layout.addWidget(self._hint)

    def refresh(self):
        return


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

        logo_path = workspace.logo_path_for(_state.filepath)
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

        ver = _state.vers or "Версия неизвестна"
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
                font-size: 11px;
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


class MainWindow(QMainWindow):
    CABINET_IDLE_SECONDS = 5 * 60

    def __init__(self):
        super().__init__()
        win_title = f"OfflineOGE — {_state.oge_title}" if _state.oge_title else "OfflineOGE"
        self.setWindowTitle(win_title)
        remove_window_close_button(self)

        screen = QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            w, h = int(available.width() * 0.92), int(available.height() * 0.88)
            self.setGeometry(
                available.x() + (available.width() - w) // 2,
                available.y() + (available.height() - h) // 2,
                w,
                h,
            )
        # 10-дюймовые ноутбуки часто работают в 1024×600. Крупный логотип
        # в сайдбаре съедает почти половину высоты, и нижний «Выход»
        # оказывается за краем экрана. На низких экранах включаем
        # компактное меню и уменьшаем стартовый размер.
        available = available_geometry(self)
        self._compact_layout = (
            available.width() < 1100 or available.height() < 720
        )
        fit_window_to_screen(
            self,
            min_size=(
                560 if self._compact_layout else 760,
                400 if self._compact_layout else 520,
            ),
        )
        self._auto_maximized = False

        self._stats_window = None
        self._admin_window = None
        self._active_test = None
        self._cabinet_open = False
        self._cabinet_student_id: int | None = None
        self._last_activity = time.monotonic()
        self._toast_label: QLabel | None = None
        self.stacked: QStackedWidget | None = None

        self._build_ui()
        self._build_garland()

        # Отметка «кто сейчас работает» для админ-панели. Запись в базу
        # откладываем до первого цикла событий, чтобы не задерживать показ окна.
        self._presence_instance = presence.new_instance_id()
        self._presence_started = time.time()
        # Имя компьютера и пользователя не меняются за запуск: спрашиваем
        # один раз, чтобы сборка heartbeat была дешёвой.
        self._presence_computer = presence.computer_name()
        self._presence_user = presence.current_user()
        self._presence_writer = _PresenceWriter()
        self._presence_timer = QTimer(self)
        self._presence_timer.setInterval(presence.HEARTBEAT_INTERVAL_MS)
        self._presence_timer.timeout.connect(self._presence_beat)
        QTimer.singleShot(0, self, self._start_presence)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._presence_stop)

        # Автоматический откат уровней и приоритетов к эталону. Проверяем
        # срок при запуске и затем раз в 15 минут: программа может работать
        # несколько дней, а дата отката наступает в полночь.
        self._auto_rollback_running = False
        self._auto_rollback_signals: _RollbackSignals | None = None
        self._auto_rollback_timer = QTimer(self)
        self._auto_rollback_timer.setInterval(15 * 60 * 1000)
        self._auto_rollback_timer.timeout.connect(self._check_auto_rollback)
        QTimer.singleShot(2500, self, self._start_auto_rollback)

        # Удалённый просмотр экрана: включается только по запросу администратора.
        self._remote_assist = RemoteAssistController(self)
        self._remote_assist.shutdown_requested.connect(self._on_remote_shutdown)
        # «Монитор класса» (аналог Veyon): ученик сам подключается к учителю,
        # когда тот открыл окно монитора и положил приглашение в общую папку.
        self._lan_monitor = LanMonitorStudent(self)
        self._lan_monitor.shutdown_requested.connect(self._on_remote_shutdown)
        # Онлайн-помощь через интернет по 6-значному коду (включается учеником).
        self._online_assist = OnlineStudentSession(self)

    # ----------------------------------------------------- автооткат уровней
    def _start_auto_rollback(self) -> None:
        self._auto_rollback_timer.start()
        self._check_auto_rollback()

    def _check_auto_rollback(self) -> None:
        """Запускает откат в фоне, если включённое расписание наступило."""
        if self._auto_rollback_running or not _state.filepath:
            return
        try:
            from app.core import level_rollback

            if not level_rollback.load_config(_state.filepath).is_due():
                return
        except Exception as exc:  # noqa: BLE001 — расписание не важнее запуска
            print(f"[rollback] расписание не прочитано: {exc}")
            return

        self._auto_rollback_running = True
        signals = _RollbackSignals()
        self._auto_rollback_signals = signals
        signals.finished.connect(self._on_auto_rollback_finished)
        signals.failed.connect(self._on_auto_rollback_failed)

        def worker() -> None:
            try:
                from app.core import level_rollback

                report = level_rollback.run_if_due(_state.filepath)
                signals.finished.emit(report)
            except BaseException as exc:  # noqa: BLE001 — сигнал обязан уйти
                try:
                    signals.failed.emit(str(exc))
                except RuntimeError:
                    pass
            finally:
                try:
                    from app.core.db_pool import close_thread_resources

                    close_thread_resources()
                except Exception:
                    pass

        threading.Thread(
            target=worker, name="auto-rollback", daemon=True
        ).start()

    def _on_auto_rollback_finished(self, report) -> None:
        self._auto_rollback_running = False
        if report is None:
            return
        changed = int(report.levels_changed) + int(report.priorities_changed)
        if changed:
            self._show_toast(
                f"Автоматический откат: уровней {report.levels_changed}, "
                f"приоритетов {report.priorities_changed}. "
                "Отчёт — в «Сброс к эталону»."
            )

    def _on_auto_rollback_failed(self, error: str) -> None:
        self._auto_rollback_running = False
        print(f"[rollback] автоматический откат не выполнен: {error}")

    # ------------------------------------------------------------- украшения
    def _garland_egg_enabled(self) -> bool:
        """Пасхалка гирлянды активна только в открытом кабинете.

        На главном экране ученик не выбран, поэтому щелчки некому
        записать. Если разрешить их там, ``ClickEgg`` запомнит находку и
        в «Мой прогресс» уже не сработает.
        """
        return bool(getattr(self, "_cabinet_open", False)) and bool(
            egg_registry.load_enabled(
                getattr(_state, "filepath", ""), "garland"
            )
        )

    def _refresh_garland_egg(self) -> None:
        overlay = getattr(self, "_garland", None)
        if overlay is not None:
            overlay.set_egg_enabled(self._garland_egg_enabled())

    def _build_garland(self) -> None:
        """Гирлянда по верхнему краю окна (можно отключить в «Оформлении»)."""
        self._garland = GarlandOverlay(
            self,
            enabled=ui_new_year.load_garland(getattr(_state, "filepath", "")),
            sidebar=getattr(self, "sidebar", None),
            egg_enabled=self._garland_egg_enabled(),
        )
        self._garland.egg_found.connect(self._on_garland_egg)
        self._garland.place()

    def _on_garland_egg(self) -> None:
        """Пасхалка: ученик пощёлкал по лампочкам гирлянды.

        Гирлянда общая для окна, поэтому находка засчитывается только тому
        ученику, чей кабинет сейчас открыт. Без открытого кабинета щелчки
        просто мигают и ничего не записывают.
        """
        student_id = getattr(self, "_cabinet_student_id", None)
        egg = egg_registry.EGG_BY_KEY.get("garland")
        if student_id is None or egg is None:
            return
        if not egg_registry.mark_found(_state.filepath, int(student_id), "garland"):
            return
        self._show_toast(
            f"Пасхалка найдена: «{egg.title}»! Достижение — в «Мой прогресс»."
        )
        panel = getattr(self, "cabinet_panel", None)
        if panel is not None:
            # Обновляем только достижения: полная пересборка кабинета
            # сбросила бы прокрутку и оборвала анимацию.
            if hasattr(panel, "refresh_achievements"):
                panel.refresh_achievements()
            elif hasattr(panel, "refresh"):
                panel.refresh()

    def _reload_decorations(self) -> None:
        """Перечитывает настройки украшений окна (гирлянда)."""
        overlay = getattr(self, "_garland", None)
        if overlay is not None:
            overlay.set_enabled(
                ui_new_year.load_garland(getattr(_state, "filepath", ""))
            )
            overlay.set_egg_enabled(self._garland_egg_enabled())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        overlay = getattr(self, "_garland", None)
        if overlay is not None:
            overlay.place()

    def _build_ui(self) -> None:
        """Создаёт всё содержимое окна: сайдбар, страницы, графики, сигналы.

        Отдельный метод, потому что при смене темы виджеты приходится
        создавать заново: они подставляют цвета в свои стили в момент
        создания. Само окно при этом остаётся тем же — см. :meth:`rebuild_ui`.
        """
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.sidebar = self._build_sidebar()
        body.addWidget(self.sidebar)
        body.addWidget(self._build_content(), 1)
        outer.addLayout(body, 1)

        self.sidebar.set_current("home")
        self.stacked.setCurrentWidget(self.chart_panel)

        self.chart_panel.profile_requested.connect(self.open_cabinet)
        self.chart_panel.testing_requested.connect(self._open_testing)
        self.cabinet_panel.logout_requested.connect(self._on_cabinet_logout)
        self.cabinet_panel.login_requested.connect(self._on_cabinet_login)
        self.cabinet_panel.start_test_requested.connect(self._start_test_from_cabinet)
        self.cabinet_panel.teacher_test_requested.connect(
            self._start_teacher_test_from_cabinet
        )
        self.cabinet_panel.practice_requested.connect(self._start_practice)
        self.cabinet_panel.skill_practice_requested.connect(
            self._start_skill_practice
        )
        self.cabinet_panel.practice_mistakes_requested.connect(
            self._start_practice_types
        )
        self._setup_cabinet_idle()

        from app.ui_qt.bridge import app_bridge
        app_bridge.charts_refresh.connect(self._on_charts_refresh)
        app_bridge.effects_changed.connect(self._on_effects_changed)
        app_bridge.open_draft_review.connect(
            self._on_open_draft_review, Qt.QueuedConnection
        )

        # Графики грузим после первого кадра и в фоновом потоке: импорт
        # matplotlib и запросы к базе не должны задерживать показ окна и
        # блокировать кнопки меню, пока идёт построение диаграмм.
        self._chart_loaded = False
        self._chart_loading = False
        # Без parent: если окно закроется раньше фонового потока, объект-
        # отправитель доживёт до конца загрузки и не будет удалён из-под него.
        self._chart_signals = _ChartLoadSignals()
        self._chart_signals.ready.connect(self._on_chart_data_ready)
        self._chart_signals.failed.connect(self._on_chart_data_failed)
        QTimer.singleShot(120, self, self._load_chart_panel)

        self.stacked.currentChanged.connect(lambda _index: self._presence_beat())

        # Слой гирлянды создаётся один раз на окно: после пересборки
        # содержимого поднимаем его наверх, иначе он окажется под страницами.
        overlay = getattr(self, "_garland", None)
        if overlay is not None:
            overlay.set_sidebar(self.sidebar)
            overlay.place()

    def rebuild_ui(self) -> None:
        """Пересобирает содержимое окна под текущую тему.

        Окно остаётся тем же: рамка, размер, заголовок и панель задач не
        меняются, поэтому смена темы выглядит перерисовкой, а не перезапуском.
        Виджеты создаются заново — иначе они сохранили бы цвета прежней темы,
        зашитые в их ``setStyleSheet``.
        """
        if self._active_test is not None:
            return
        if self._cabinet_open:
            self.close_cabinet("theme")
        from app.ui_qt.bridge import app_bridge

        for signal, slot in (
            (app_bridge.charts_refresh, self._on_charts_refresh),
            (app_bridge.effects_changed, self._on_effects_changed),
            (app_bridge.open_draft_review, self._on_open_draft_review),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        idle = getattr(self, "_idle_timer", None)
        if idle is not None:
            idle.stop()
            idle.deleteLater()
        old = self.takeCentralWidget()
        if old is not None:
            old.setParent(None)
            old.deleteLater()
        self._toast_label = None
        self.stacked = None
        self._build_ui()
        self.sidebar.set_current("home")

    def showEvent(self, event) -> None:
        """Первый показ всегда разворачивает главное окно.

        Вызов из ``main_qt`` может прийти до того, как Windows применит
        рамку и панель задач; повторный showMaximized() после показа
        убирает эффект «открылось на 92% экрана» на маленьких мониторах.
        """
        super().showEvent(event)
        overlay = getattr(self, "_garland", None)
        if overlay is not None:
            overlay.place()
        if self._auto_maximized:
            return
        self._auto_maximized = True
        QTimer.singleShot(0, self, self.showMaximized)

    def _load_chart_panel(self) -> None:
        if self._chart_loaded or self._chart_loading:
            return
        self._chart_loading = True
        signals = self._chart_signals

        def worker() -> None:
            # Импорт matplotlib и чтение базы — самая тяжёлая часть запуска.
            # Держим её вне потока Qt, чтобы кнопки меню оставались живыми.
            from app.core import db_pool

            try:
                try:
                    from app.ui_qt.main_charts import _ChartData

                    data = _ChartData()
                    data.collect()
                except Exception as e:  # noqa: BLE001
                    try:
                        signals.failed.emit(str(e))
                    except RuntimeError:
                        pass
                    return
                try:
                    signals.ready.emit(data)
                except RuntimeError:
                    pass
            finally:
                db_pool.close_thread_resources()

        self._chart_thread = threading.Thread(
            target=worker, name="chart-loader", daemon=True
        )
        self._chart_thread.start()

    def _on_chart_data_ready(self, data) -> None:
        self._chart_loading = False
        if self._chart_loaded:
            return
        # Короткая запись соседней копии могла не уложиться в таймаут чтения.
        # Не оставляем «database is locked» на весь урок: пробуем снова сами.
        load_error = str(getattr(data, "load_error", "") or "")
        if "locked" in load_error.lower():
            placeholder = getattr(self, "chart_panel", None)
            if isinstance(placeholder, _ChartPlaceholder):
                placeholder._hint.setText(
                    "База занята другой копией — графики обновятся автоматически…"
                )
            QTimer.singleShot(3000, self, self._load_chart_panel)
            return
        try:
            from app.ui_qt.main_charts import ChartPanel

            panel = ChartPanel(data=data, incremental=True)
        except Exception as e:  # noqa: BLE001
            print(f"[MainWindow] Не удалось загрузить графики: {e}")
            placeholder = getattr(self, "chart_panel", None)
            if isinstance(placeholder, _ChartPlaceholder):
                placeholder._hint.setText("Не удалось загрузить графики")
            return
        self._chart_loaded = True
        panel.profile_requested.connect(self.open_cabinet)
        panel.testing_requested.connect(self._open_testing)
        panel.theme_toggle_requested.connect(self._toggle_theme)
        placeholder = self.chart_panel
        was_current = self.stacked.currentWidget() is placeholder
        self.stacked.insertWidget(0, panel)
        self.stacked.removeWidget(placeholder)
        placeholder.deleteLater()
        self.chart_panel = panel
        # Если учитель уже ушёл на «Тестирование», не возвращаем его
        # принудительно на главную: графики догрузятся в фоне.
        if was_current:
            self.stacked.setCurrentWidget(panel)

    def _on_chart_data_failed(self, message: str) -> None:
        self._chart_loading = False
        print(f"[MainWindow] Не удалось загрузить графики: {message}")
        placeholder = getattr(self, "chart_panel", None)
        if "locked" in str(message).lower():
            if isinstance(placeholder, _ChartPlaceholder):
                placeholder._hint.setText(
                    "База занята другой копией — графики обновятся автоматически…"
                )
            QTimer.singleShot(3000, self, self._load_chart_panel)
            return
        if isinstance(placeholder, _ChartPlaceholder):
            placeholder._hint.setText("Не удалось загрузить графики")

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
        if self._cabinet_open:
            try:
                self.cabinet_panel.refresh()
            except Exception:
                pass

    def _on_effects_changed(self):
        """Администратор сменил эффект — обновляем открытый дашборд сразу."""
        panel = getattr(self, "chart_panel", None)
        reload_effect = getattr(panel, "reload_effect", None)
        if callable(reload_effect):
            reload_effect()
        self._reload_decorations()

    def _build_sidebar(self):
        logo_path = workspace.logo_path_for(_state.filepath)
        org_name = (
            settings_repo.get_setting(_state.filepath, "organization_name", "")
            if _state.filepath
            else ""
        )
        sections = [
            ("home", "Главная", "fa5s.home"),
            ("profile", "Мой прогресс", "fa5s.user-graduate"),
            ("testing", "Тестирование", "fa5s.play-circle"),
            ("online_help", "Онлайн-помощь", "fa5s.headset"),
            ("stats", "Статистика", "fa5s.chart-bar"),
            ("admin", "Администратор", "fa5s.cog"),
        ]
        sidebar = Sidebar(
            sections,
            title="OfflineOGE",
            subtitle=_state.oge_title or "",
            logo_path=logo_path,
            footer_text=org_name,
            on_exit=self._exit_app,
            on_brand_click=self._show_about,
            width=232 if self._compact_layout else 280,
            brand="compact" if self._compact_layout else "large",
            item_height=38 if self._compact_layout else 46,
        )
        sidebar.selected.connect(self._nav_click)
        return sidebar

    def _open_testing(self) -> None:
        self.sidebar.set_current("testing")
        self._nav_click("testing")

    def _nav_click(self, key: str):
        if key == "home":
            if self._cabinet_open:
                self.close_cabinet("manual")
            self.stacked.setCurrentWidget(self.chart_panel)
            if isinstance(self.chart_panel, _ChartPlaceholder):
                # Первая загрузка ещё идёт или сорвалась — попробуем снова.
                self._load_chart_panel()
            else:
                self.chart_panel.refresh()
            return
        if key == "profile":
            self.open_cabinet()
            return
        if key == "testing":
            self.stacked.setCurrentWidget(self.testing_panel)
            self.testing_panel._load_students()
            return
        if key == "online_help":
            self.open_online_help()
            current = "home"
            if self._cabinet_open:
                current = "profile"
            elif self.stacked.currentWidget() is self.testing_panel:
                current = "testing"
            self.sidebar.set_current(current)
            return
        if key == "stats":
            self._open_stats_window()
            self.sidebar.set_current("home")
            return
        if key == "admin":
            self._open_admin_window()
            self.sidebar.set_current("home")
            return

    def _toggle_theme(self) -> None:
        """Переключает светлую и тёмную тему этого компьютера.

        Быстрая кнопка меняет только светлую и тёмную тему. Зимнюю и розовую
        назначает учитель в панели администратора: они остаются
        администраторскими. Тема хранится локально в профиле Windows,
        поэтому переключение не меняет оформление на других компьютерах
        сети. Если администратор назначил тему и запретил её менять, кнопка
        только объясняет причину.
        """
        if not _state.filepath:
            QMessageBox.warning(
                self,
                "Тема недоступна",
                "Папка данных не задана — сохранить выбор темы некуда.",
            )
            return
        try:
            state = theme_state.effective(_state.filepath)
        except Exception as exc:  # noqa: BLE001 — база может быть занята
            QMessageBox.warning(
                self,
                "Тема не прочитана",
                f"Не удалось прочитать настройку темы:\n{exc}",
            )
            return
        if state.locked:
            QMessageBox.information(
                self,
                "Тема заблокирована",
                "Администратор запретил изменение темы на этом компьютере.\n"
                f"Текущая тема: {theme_state.mode_label(state.mode)}.",
            )
            return
        if state.mode == "pink":
            # Розовую тему включает и выключает только администратор.
            if Theme.mode != "pink":
                QTimer.singleShot(
                    0, self, lambda: self._apply_theme_now("pink")
                )
            else:
                QMessageBox.information(
                    self,
                    "Розовая тема",
                    "Розовую тему может изменить только администратор:\n"
                    "«Администратор» → «Настройка» → «Оформление».",
                )
            return
        if state.mode in {"light", "dark"} and Theme.mode != state.mode:
            # Окно ещё не знает о назначении администратора — догоняем.
            QTimer.singleShot(
                0, self, lambda: self._apply_theme_now(state.mode)
            )
            return
        target = "dark" if Theme.mode == "light" else "light"
        # Если действует незаблокированное назначение, помечаем его как
        # увиденное: иначе при следующем старте тема администратора снова
        # перекрыла бы выбор пользователя.
        ack = state.updated_at if state.updated_at and not state.locked else ""
        if not theme_state.set_local_mode(target, ack=ack):
            QMessageBox.warning(
                self,
                "Тема не сохранена",
                "Не удалось сохранить выбор темы в профиле Windows.",
            )
            return
        # Окно пересобирается целиком: из обработчика кнопки этого делать
        # нельзя, оно удалится из-под собственного сигнала.
        QTimer.singleShot(0, self, lambda: self._apply_theme_now(target))

    def _apply_theme_now(self, target: str) -> None:
        """Пересобирает содержимое окна под уже сохранённую тему."""
        from app.ui_qt.theme_switch import switch_theme

        switch_theme(self, target)
        name = {
            "dark": "Тёмная",
            "pink": "Розовая",
            "winter": "Зимняя",
        }.get(target, "Светлая")
        self.show_toast(f"Тема: {name.lower()}", 3000)

    def maybe_open_students_setup(self) -> None:
        """Открывает добавление учеников, если база создана пустой.

        Школа может не отдать список учеников файлом — это нормальный
        вариант: тогда база создаётся с отметкой в настройках
        (:mod:`app.core.students_onboarding`). Окно показываем сразу после
        старта, чтобы список не искали по админке.
        """
        folder = str(getattr(_state, "filepath", "") or "")
        try:
            from app.core.students_onboarding import is_pending

            if not is_pending(folder):
                return
        except Exception as exc:  # noqa: BLE001 — окно не важнее запуска
            print(f"[MainWindow] отметка об учениках не прочитана: {exc}")
            return

        from app.ui_qt.admin.students import AddStudentsDialog

        dialog = AddStudentsDialog(self)
        dialog.setWindowTitle("Добавление учеников в новую базу")
        dialog.exec()
        if not dialog.inserted:
            # Окно закрыли или ничего не внесли: отметка остаётся, при
            # следующем запуске окно появится снова.
            return

        try:
            from app.core.students_onboarding import clear_pending

            clear_pending(folder)
        except Exception as exc:  # noqa: BLE001 — ученики уже в базе
            print(f"[MainWindow] отметка об учениках не снята: {exc}")
        try:
            self.testing_panel._load_students()
        except Exception as exc:  # noqa: BLE001 — список обновится и позже
            print(f"[MainWindow] не удалось обновить список учеников: {exc}")
        try:
            self.chart_panel.refresh()
        except Exception as exc:  # noqa: BLE001 — графики обновятся и позже
            print(f"[MainWindow] не удалось обновить графики: {exc}")
        self.show_toast(f"Ученики добавлены: {dialog.inserted}", 4000)

    def _open_admin_window(self):
        """Открыть Qt-админку."""
        from app.ui_qt.admin.window import open_admin_window

        if self._admin_window is not None:
            self._admin_window.showFullScreen()
            self._admin_window.raise_()
            self._admin_window.activateWindow()
            return

        window = open_admin_window(self)
        if window is None:
            return
        self._admin_window = window
        window.closed.connect(self._on_admin_closed)
        window.showFullScreen()
        window.raise_()
        window.activateWindow()
        self._presence_beat()

    def _on_admin_closed(self):
        self._admin_window = None
        self.sidebar.set_current("home")
        self.stacked.setCurrentWidget(self.chart_panel)
        self._presence_beat()
        self._reload_global_settings()
        self.chart_panel.refresh()
        try:
            self.testing_panel._load_students()
        except Exception as exc:
            print(f"[MainWindow] не удалось обновить список учеников: {exc}")
        if self._cabinet_open:
            try:
                self.cabinet_panel.refresh()
            except Exception as exc:
                print(f"[MainWindow] не удалось обновить кабинет: {exc}")
        self._sync_theme_after_admin()

    def _sync_theme_after_admin(self) -> None:
        """Применяет тему, выбранную в настройках, сразу после их закрытия.

        Пересборка окна идёт отдельным событием: сначала должны отработать
        обновления страниц, которые держат виджеты старой темы.
        """
        filepath = _state.filepath
        if not filepath:
            return
        try:
            state = theme_state.effective(filepath)
        except Exception as exc:  # noqa: BLE001 — тема не важнее закрытия
            print(f"[MainWindow] тема не прочитана: {exc}")
            return
        if state.mode != Theme.mode:
            target = state.mode
            QTimer.singleShot(0, self, lambda: self._apply_theme_now(target))

    def _reload_global_settings(self) -> None:
        """Перечитывает настройки из базы после работы админ-панели."""
        filepath = _state.filepath
        if not filepath:
            return
        try:
            settings_repo.preload_settings(filepath)
            try:
                start, end = settings_repo.get_date_range(
                    filepath,
                    default_start=_state.GRAPH_START_DATE or "2022-09-01",
                    default_end=_state.GRAPH_END_DATE or "2030-12-31",
                )
                _state.GRAPH_START_DATE, _state.GRAPH_END_DATE = start, end
                _state.current_academic_year = settings_repo.get_current_academic_year(
                    filepath
                )
                _state.current_school = settings_repo.get_current_school(filepath)
                _state.grade_thresholds = settings_repo.get_grade_thresholds(filepath)
                _state.subject_name = settings_repo.get_subject_name(filepath)
                _state.oge_title = settings_repo.get_oge_title(filepath)
                _state.max_tasks = settings_repo.get_task_count(filepath)
                _state.subject_profile = load_subject_profile(filepath)
            finally:
                settings_repo.clear_preloaded_settings()
        except Exception as exc:
            print(f"[MainWindow] не удалось перечитать настройки: {exc}")

    def _start_presence(self) -> None:
        """Запускает heartbeat и разовую уборку старых отметок."""
        filepath = _state.filepath
        # Чистим старые записи один раз за запуск и в фоне: listdir общей
        # папки на мёртвой шаре висит так же, как запись.
        _cleanup_presence_async(filepath)
        self._presence_writer.start()
        self._presence_beat()
        self._presence_timer.start()

    def _presence_beat(self) -> None:
        """Ставит отметку активности в фоновую запись.

        Ввод-вывод общей папки живёт в ``_PresenceWriter``: здесь только
        сборка записи и одно событие потоку, без единого обращения к диску.
        """
        filepath = _state.filepath
        if not filepath:
            return
        student = ""
        if self._active_test is not None:
            session = getattr(self._active_test, "session", None)
            if session is not None:
                student = f"{session.lname} {session.fname}".strip()
                if session.klass:
                    student = f"{student} ({session.klass})"
        elif self._cabinet_open:
            profile = getattr(self.cabinet_panel, "profile", None)
            if profile is not None:
                student = f"{profile.lname} {profile.fname}".strip()
                if profile.klass:
                    student = f"{student} ({profile.klass})"
        section = "home"
        if self._active_test is not None:
            section = "testing"
        elif self._cabinet_open:
            section = "profile"
        elif getattr(self, "_admin_window", None) is not None:
            section = "admin"
        elif getattr(self, "_stats_window", None) is not None:
            section = "stats"
        elif self.stacked.currentWidget() is self.testing_panel:
            section = "testing"
        entry = presence.PresenceEntry(
            instance_id=self._presence_instance,
            computer_name=self._presence_computer,
            username=self._presence_user,
            started_at=self._presence_started,
            updated_at=time.time(),
            student=student,
            section=section,
            version=APP_VERSION,
            remote_state=self._remote_state(),
        )
        self._presence_writer.submit(filepath, entry)

    def _remote_state(self) -> str:
        """Диагностика удалённого просмотра для отметки присутствия."""
        remote = getattr(self, "_remote_assist", None)
        try:
            return remote.state_text() if remote is not None else ""
        except Exception:  # noqa: BLE001 — диагностика не должна мешать работе
            return ""

    def _presence_stop(self) -> None:
        timer = getattr(self, "_presence_timer", None)
        if timer is not None:
            timer.stop()
        # Даём потоку дописать последнюю отметку, но не ждём сеть долго.
        writer = getattr(self, "_presence_writer", None)
        if writer is not None:
            writer.stop()
        remote = getattr(self, "_remote_assist", None)
        if remote is not None:
            try:
                remote.stop()
            except Exception:
                pass
        monitor = getattr(self, "_lan_monitor", None)
        if monitor is not None:
            try:
                monitor.shutdown()
            except Exception:
                pass
        online = getattr(self, "_online_assist", None)
        if online is not None:
            try:
                online.shutdown()
            except Exception:
                pass
        filepath = _state.filepath
        if filepath:
            presence.remove_entry(filepath, self._presence_instance)

    def open_online_help(self, parent: QWidget | None = None) -> None:
        """Открывает окно 6-значного кода онлайн-помощи через интернет."""
        online = getattr(self, "_online_assist", None)
        if online is not None:
            online.show_dialog(parent or self)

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
        self._presence_beat()

    def _on_stats_closed(self):
        self._stats_window = None
        self.sidebar.set_current("home")
        self.stacked.setCurrentWidget(self.chart_panel)
        self._presence_beat()

    def _build_content(self):
        self.stacked = QStackedWidget()
        self.chart_panel = _ChartPlaceholder()
        self.stacked.addWidget(self.chart_panel)
        self.testing_panel = TestingView()
        self.stacked.addWidget(self.testing_panel)
        self.cabinet_panel = StudentProfilePage()
        self.stacked.addWidget(self.cabinet_panel)

        panel = QWidget()
        page_background(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._db_banner = self._build_db_banner()
        layout.addWidget(self._db_banner)
        layout.addWidget(self.stacked, 1)
        self._set_db_busy(bool(getattr(_state, "db_busy", False)))
        return panel

    def _build_db_banner(self) -> QFrame:
        """Полоса «база занята» над страницами: видна и без чтения базы."""
        frame = QFrame()
        frame.setObjectName("db-busy-banner")
        frame.setStyleSheet(
            "QFrame#db-busy-banner {"
            f" background-color: {Theme.DANGER_LIGHT};"
            f" border-bottom: 1px solid {Theme.DANGER};"
            " }"
        )
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 8, 16, 8)
        row.setSpacing(10)

        icon = QLabel()
        icon.setPixmap(
            qta.icon("fa5s.exclamation-triangle", color=Theme.DANGER).pixmap(16, 16)
        )
        row.addWidget(icon)

        self._db_banner_text = QLabel()
        self._db_banner_text.setWordWrap(True)
        self._db_banner_text.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.DANGER};"
            "background: transparent;"
        )
        row.addWidget(self._db_banner_text, 1)

        self._db_banner_btn = QPushButton("Диагностика")
        self._db_banner_btn.setCursor(Qt.PointingHandCursor)
        self._db_banner_btn.setStyleSheet(
            f"QPushButton {{ background: {Theme.DANGER}; color: white;"
            "border: none; border-radius: 6px; padding: 5px 12px;"
            f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {Theme.DANGER_DARK}; }}"
        )
        self._db_banner_btn.clicked.connect(self._open_admin_window)
        row.addWidget(self._db_banner_btn)

        frame.setVisible(False)
        return frame

    def _set_db_busy(self, busy: bool) -> None:
        """Показывает/скрывает полосу «база занята»."""
        banner = getattr(self, "_db_banner", None)
        if banner is None:
            return
        if not busy:
            banner.setVisible(False)
            return
        text = (
            "База данных занята другой копией программы: изменения сейчас "
            "не сохраняются, графики могут быть неполными."
        )
        year = str(getattr(_state, "current_academic_year", "") or "").strip()
        if year:
            text += f" Показан учебный год {year}."
        text += (
            " Откройте «Диагностика» → «Здоровье базы», чтобы увидеть, "
            "кто держит базу."
        )
        self._db_banner_text.setText(text)
        banner.setVisible(True)

    def refresh_after_db_release(self) -> None:
        """Вызывается, когда база освободилась: снимает полосу и обновляет экран."""
        self._set_db_busy(False)
        if not self._chart_loaded:
            # Фоновая загрузка могла зависнуть на сетевом чтении. Даём ей
            # шанс завершиться и пробуем собрать графики заново.
            self._chart_loading = False
            self._load_chart_panel()
            return
        try:
            self.chart_panel.refresh()
        except Exception:  # noqa: BLE001 — база могла снова стать занятой
            pass

    # ------------------------------------------------------------- тестирование
    def embed_test_window(self, window):
        """Показывает окно теста внутри главного окна, без отдельного окна."""
        if not self.isMaximized():
            self.showMaximized()
        self._active_test = window
        if hasattr(window, "practice_mistakes_requested"):
            window.practice_mistakes_requested.connect(
                lambda payload: QTimer.singleShot(
                    0, lambda p=payload: self._start_practice_from_payload(p)
                )
            )
        self.sidebar.hide()
        window.embed_into(self.stacked)
        # Не ждём очередного heartbeat: админ должен сразу увидеть «Тестирование».
        self._presence_beat()

    def release_test_window(self, window):
        """Убирает встроенный тест и возвращает главную страницу."""
        if self._active_test is not window:
            if not self.isVisible():
                self.showMaximized()
            return
        self._active_test = None
        self._mark_teacher_test_completed(window)
        self.stacked.removeWidget(window)
        window.hide()
        window.setParent(None)
        # Удаляем окно после возврата в цикл событий: к этому моменту
        # closeEvent теста уже завершён, поэтому приложение не закрывается.
        QTimer.singleShot(0, window.deleteLater)
        self.sidebar.show()
        self.sidebar.set_current("home")
        self.stacked.setCurrentWidget(self.chart_panel)
        self._presence_beat()
        if not self.isVisible():
            self.showMaximized()
        try:
            self.chart_panel.refresh()
        except Exception:
            pass

    # ---------------------------------------------------------------- кабинет
    def open_cabinet(self, student: dict | None = None) -> None:
        """Открывает «Мой прогресс». Без пароля: класс + ФИО."""
        if self._active_test is not None:
            return
        if student is None and self._cabinet_open:
            # Уже открыт — просто возвращаемся на страницу.
            self.stacked.setCurrentWidget(self.cabinet_panel)
            self._last_activity = time.monotonic()
            return
        if student is None:
            student = self._ask_cabinet_student()
            if student is None:
                self._restore_sidebar_selection()
                return

        profile = load_profile(int(student.get("id") or 0), _state.filepath)
        if profile is None:
            QMessageBox.warning(
                self,
                "Не удалось открыть кабинет",
                "Ученик не найден в базе. Попробуйте выбрать его ещё раз.",
            )
            self._restore_sidebar_selection()
            return

        self._cabinet_student_id = profile.student_id
        self.cabinet_panel.set_profile(profile)
        self.sidebar.hide()
        self.stacked.setCurrentWidget(self.cabinet_panel)
        self._cabinet_open = True
        self._refresh_garland_egg()
        self._last_activity = time.monotonic()
        self._idle_timer.start()
        self._presence_beat()

    def close_cabinet(self, reason: str = "manual") -> None:
        """Закрывает кабинет и сбрасывает выбранного ученика."""
        if self._active_test is not None:
            return
        self._idle_timer.stop()
        self._cabinet_open = False
        self._cabinet_student_id = None
        self.cabinet_panel.clear_profile()
        self._refresh_garland_egg()
        self._presence_beat()
        self.sidebar.show()
        self.sidebar.set_current("home")
        self.stacked.setCurrentWidget(self.chart_panel)
        try:
            self.chart_panel.refresh()
        except Exception:
            pass
        if reason == "idle":
            self._show_toast("Вы вышли из кабинета: 5 минут бездействия.")

    def _ask_cabinet_student(self) -> dict | None:
        dialog = StudentPickerDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return None
        return dialog.selected_student()

    def _on_cabinet_login(self) -> None:
        student = self._ask_cabinet_student()
        if student is not None:
            self.open_cabinet(student)

    def _on_cabinet_logout(self) -> None:
        self.close_cabinet("manual")
        self._show_toast("Вы вышли из кабинета.")

    def _start_test_from_cabinet(self) -> None:
        """Переходит на «Тестирование» с уже выбранным учеником."""
        profile = self.cabinet_panel.profile
        if profile is None:
            return
        student = {
            "id": profile.student_id,
            "klass": profile.klass,
            "lname": profile.lname,
            "fname": profile.fname,
            "och": profile.och,
            "is_exam": 0,
        }
        self.close_cabinet("test")
        self.sidebar.set_current("testing")
        self.stacked.setCurrentWidget(self.testing_panel)
        self.testing_panel._load_students()
        self.testing_panel.select_student(student)

    def _start_teacher_test_from_cabinet(self, test: dict) -> None:
        """Запускает личный вариант учителя из «Мой прогресс».

        Результат сохраняется как у обычного теста: оценка, журнал и
        микронавыки обновляются. Номер варианта генерируется автоматически,
        чтобы запись не конфликтовала с адаптивными вариантами.
        """
        profile = self.cabinet_panel.profile
        if profile is None or self._active_test is not None:
            return
        if not isinstance(test, dict):
            return
        from app.core import teacher_tests_repo

        images = teacher_tests_repo.resolve_teacher_test_images(
            _state.filepath, test
        )
        if not images:
            QMessageBox.warning(
                self,
                "Файлы не найдены",
                "Для этого варианта не осталось файлов заданий на диске.",
            )
            return

        variant = str(self.testing_panel._generate_variant_number())
        _state.pending_test_data = {
            "student": [
                profile.klass,
                profile.lname,
                profile.fname,
                profile.och,
                variant,
                datetime.now().strftime("%Y-%m-%d"),
            ],
            "images": list(images),
            "teacher_test_id": str(test.get("id", "")),
            "teacher_test_title": str(test.get("title", "") or ""),
        }

        from app.ui_qt.testing.test_window import TestWindow

        try:
            window = TestWindow()
        except Exception as ex:  # noqa: BLE001
            _state.pending_test_data = None
            QMessageBox.critical(
                self, "Не удалось начать вариант", f"Ошибка запуска:\n{ex}"
            )
            return

        window.closed.connect(lambda: self.release_test_window(window))
        self.close_cabinet("teacher_test")
        self.embed_test_window(window)

    def _mark_teacher_test_completed(self, window) -> None:
        """Отмечает в файле вариантов, что ученик прошёл личный вариант."""
        session = getattr(window, "session", None)
        test_id = str(getattr(session, "teacher_test_id", "") or "")
        result = getattr(window, "_result", None)
        if not test_id or result is None:
            return
        student_id = int(getattr(result, "student_id", 0) or 0)
        if student_id <= 0:
            return
        try:
            from app.core import teacher_tests_repo

            teacher_tests_repo.mark_teacher_test_completed(
                _state.filepath,
                test_id,
                student_id,
                grade=int(getattr(result, "grade", 0) or 0),
                score=int(getattr(result, "total_score", 0) or 0),
                total=int(getattr(result, "total_tasks", 0) or 0),
                date=str(getattr(result, "test_date", "") or ""),
            )
        except Exception as ex:  # noqa: BLE001 — отметка не важнее теста
            from app.core.error_log import log_ui_error

            log_ui_error("Не удалось отметить прохождение варианта учителя", ex)

    def _start_practice(self, task_type: int = 0) -> None:
        """Запускает короткую тренировку из кабинета.

        ``task_type == 0`` — разминка: сначала задания на созревшие
        повторения по расписанию, затем добор по самым срочным номерам
        заданий (остаток до порога с поправкой на приоритет навыка), иначе —
        три задания выбранного номера. Результат пишется с ``blocked=1``: он
        не попадает в журнал и статистику, но навыки и растение обновляются.
        """
        profile = self.cabinet_panel.profile
        if profile is None or self._active_test is not None:
            return

        db_path = os.path.join(_state.filepath, "database.db")
        recent = test_history_repo.recent_task_filenames(
            db_path, profile.student_id
        )
        raw_skills = {str(key): value for key, value in profile.raw_skills.items()}

        if int(task_type) > 0:
            images = build_practice_images(
                _state.filepath,
                int(profile.task_level or 0),
                raw_skills,
                [int(task_type)],
                count=PRACTICE_TASK_COUNT,
                recent=recent,
            )
        else:
            # Самые срочные номера: остаток до порога с поправкой на
            # приоритет навыков. Номер с важным слабым навыком обгоняет
            # номер, у которого просто ниже средний процент.
            task_types = [
                group.task_type
                for group in sorted(
                    profile.skills,
                    key=lambda item: (-item.urgency, item.value, item.task_type),
                )[:PRACTICE_TASK_COUNT]
            ]
            if len(task_types) < PRACTICE_TASK_COUNT:
                subject = getattr(_state, "subject_profile", None)
                available: list[int] = []
                if subject is not None:
                    try:
                        available = list(subject.task_numbers())
                    except Exception:
                        available = []
                for number in available:
                    if number not in task_types:
                        task_types.append(number)
                    if len(task_types) >= PRACTICE_TASK_COUNT:
                        break
            images = build_warmup_images(
                _state.filepath,
                int(profile.task_level or 0),
                raw_skills,
                getattr(profile, "due_skills", None) or [],
                task_types,
                db_path=db_path,
                count=PRACTICE_TASK_COUNT,
                recent=recent,
            )
        if not images:
            QMessageBox.information(
                self,
                "Тренировка недоступна",
                "Не нашёл заданий для тренировки. Проверьте папки с заданиями "
                "в каталоге данных.",
            )
            return

        self._open_practice_window(profile, images)

    def _open_practice_window(self, profile, images: list[str]) -> None:
        """Открывает окно тренировки с уже подобранными заданиями."""
        variant = str(self.testing_panel._generate_variant_number())
        _state.pending_test_data = {
            "student": [
                profile.klass,
                profile.lname,
                profile.fname,
                profile.och,
                variant,
                datetime.now().strftime("%Y-%m-%d"),
            ],
            "images": list(images),
            "practice": True,
        }

        from app.ui_qt.testing.test_window import TestWindow

        try:
            window = TestWindow()
        except Exception as ex:  # noqa: BLE001
            _state.pending_test_data = None
            QMessageBox.critical(
                self, "Не удалось начать тренировку", f"Ошибка запуска:\n{ex}"
            )
            return

        window.closed.connect(lambda: self.release_test_window(window))
        self.close_cabinet("practice")
        self.embed_test_window(window)

    def _start_skill_practice(self, skill_id: int) -> None:
        """Тренирует один микронавык пятью заданиями его номера.

        Навык принадлежит одному номеру задания, поэтому вариант остаётся
        внутри позиции. Если заданий именно под навык мало, добираем
        остальные задания номера — тренировка не должна быть пустой.
        """
        profile = self.cabinet_panel.profile
        if profile is None or self._active_test is not None:
            return

        target = None
        for group in profile.skills:
            for item in group.items:
                if item.skill_id == int(skill_id):
                    target = (group, item)
                    break
            if target is not None:
                break
        if target is None:
            return
        group, item = target

        recent = test_history_repo.recent_task_filenames(
            os.path.join(_state.filepath, "database.db"), profile.student_id
        )
        images = build_skill_practice(
            _state.filepath,
            int(profile.task_level or 0),
            {str(key): value for key, value in profile.raw_skills.items()},
            group.task_type,
            item.skill_id,
            count=SKILL_PRACTICE_TASK_COUNT,
            recent=recent,
        )
        if not images:
            # Запасной путь: обычная тренировка номера задания.
            images = build_practice_images(
                _state.filepath,
                int(profile.task_level or 0),
                {str(key): value for key, value in profile.raw_skills.items()},
                [group.task_type],
                count=PRACTICE_TASK_COUNT,
                recent=recent,
            )
        if not images:
            QMessageBox.information(
                self,
                "Тренировка недоступна",
                "Не нашёл заданий для этого микронавыка. Проверьте папки с "
                "заданиями в каталоге данных.",
            )
            return

        self._open_practice_window(profile, images)

    def _start_practice_types(self, task_types: list[int]) -> None:
        """Запускает тренировку по списку ошибочных номеров из кабинета."""
        profile = self.cabinet_panel.profile
        if profile is None or self._active_test is not None:
            return
        cleaned = [int(n) for n in task_types if int(n) > 0]
        if not cleaned:
            self._start_practice(0)
            return
        self._launch_practice_variant(
            student_id=int(profile.student_id or 0),
            klass=profile.klass,
            lname=profile.lname,
            fname=profile.fname,
            och=profile.och,
            level=int(profile.task_level or 0),
            raw_skills={str(key): value for key, value in profile.raw_skills.items()},
            task_types=cleaned,
            close_cabinet=True,
        )

    def _start_practice_from_payload(self, payload: dict) -> None:
        """Запускает работу над ошибками сразу с экрана результата теста."""
        if self._active_test is not None or not isinstance(payload, dict):
            return
        cleaned = [int(n) for n in (payload.get("task_types") or []) if int(n) > 0]
        if not cleaned:
            return
        self._launch_practice_variant(
            student_id=int(payload.get("student_id") or 0),
            klass=str(payload.get("klass") or ""),
            lname=str(payload.get("lname") or ""),
            fname=str(payload.get("fname") or ""),
            och=str(payload.get("och") or ""),
            level=int(payload.get("level") or 0),
            raw_skills={},
            task_types=cleaned,
            close_cabinet=False,
        )

    def _launch_practice_variant(
        self,
        *,
        student_id: int,
        klass: str,
        lname: str,
        fname: str,
        och: str,
        level: int,
        raw_skills: dict,
        task_types: list[int],
        close_cabinet: bool,
    ) -> None:
        recent = (
            test_history_repo.recent_task_filenames(
                os.path.join(_state.filepath, "database.db"), student_id
            )
            if student_id > 0
            else set()
        )
        count = max(PRACTICE_TASK_COUNT, len(task_types))
        images = build_practice_images(
            _state.filepath,
            level,
            raw_skills,
            task_types,
            count=count,
            recent=recent,
        )
        if not images:
            QMessageBox.information(
                self,
                "Тренировка недоступна",
                "Не нашёл заданий для работы над ошибками. Проверьте папки с заданиями "
                "в каталоге данных.",
            )
            return

        variant = str(self.testing_panel._generate_variant_number())
        _state.pending_test_data = {
            "student": [
                klass,
                lname,
                fname,
                och,
                variant,
                datetime.now().strftime("%Y-%m-%d"),
            ],
            "images": list(images),
            "practice": True,
        }

        from app.ui_qt.testing.test_window import TestWindow

        try:
            window = TestWindow()
        except Exception as ex:  # noqa: BLE001
            _state.pending_test_data = None
            QMessageBox.critical(
                self, "Не удалось начать тренировку", f"Ошибка запуска:\n{ex}"
            )
            return

        window.closed.connect(lambda: self.release_test_window(window))
        if close_cabinet:
            self.close_cabinet("practice")
        self.embed_test_window(window)

    def _restore_sidebar_selection(self) -> None:
        current = self.stacked.currentWidget()
        if current is self.testing_panel:
            self.sidebar.set_current("testing")
        else:
            self.sidebar.set_current("home")

    # ------------------------------------------------------------ автовыход
    def _setup_cabinet_idle(self) -> None:
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(10_000)
        self._idle_timer.timeout.connect(self._check_cabinet_idle)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802
        if self._cabinet_open and event.type() in (
            QEvent.MouseButtonPress,
            QEvent.MouseButtonDblClick,
            QEvent.MouseMove,
            QEvent.Wheel,
            QEvent.KeyPress,
            QEvent.TouchBegin,
        ):
            self._last_activity = time.monotonic()
        return super().eventFilter(obj, event)

    def _check_cabinet_idle(self) -> None:
        if not self._cabinet_open:
            return
        # Диалог, чат или тест — не повод выкидывать ученика из кабинета.
        if (
            QApplication.activeModalWidget() is not None
            or self.cabinet_panel.has_open_dialog()
            or self._active_test is not None
        ):
            self._last_activity = time.monotonic()
            return
        if time.monotonic() - self._last_activity >= self.CABINET_IDLE_SECONDS:
            self.close_cabinet("idle")

    def _show_toast(self, text: str, timeout_ms: int = 4000) -> None:
        if self._toast_label is None:
            label = QLabel(self.centralWidget())
            label.setWordWrap(True)
            label.setMaximumWidth(520)
            label.setStyleSheet(
                f"background-color: {Theme.TOAST_BG}; color: {Theme.TOAST_TEXT};"
                f"border: 1px solid {Theme.BORDER}; border-radius: 10px;"
                "padding: 9px 16px; font-size: 13px;"
            )
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            label.hide()
            self._toast_label = label
            self._toast_timer = QTimer(self)
            self._toast_timer.setSingleShot(True)
            self._toast_timer.timeout.connect(label.hide)
        label = self._toast_label
        label.setText(text)
        label.adjustSize()
        parent = self.centralWidget()
        if parent is not None:
            x = max(8, (parent.width() - label.width()) // 2)
            y = max(8, parent.height() - label.height() - 26)
            label.move(x, y)
        label.show()
        label.raise_()
        self._toast_timer.start(timeout_ms)

    def show_toast(self, text: str, timeout_ms: int = 4000) -> None:
        """Показывает уведомление (публичный вход для других модулей)."""
        self._show_toast(text, timeout_ms)

    def closeEvent(self, event):  # noqa: N802
        # Пока идёт тест, главное окно не закрываем. Тест сначала спрашивает
        # подтверждение выхода, а после выхода нужно вернуться в главное меню,
        # а не завершить программу. Поэтому событие закрытия главного окна
        # всегда отменяем: выйти из приложения можно повторным закрытием уже
        # из главного меню.
        if self._active_test is not None:
            self._active_test.close()
            event.ignore()
            return
        if self._cabinet_open:
            self._idle_timer.stop()
            self.cabinet_panel.clear_profile()
        super().closeEvent(event)
        if event.isAccepted():
            QApplication.quit()

    def _on_remote_shutdown(self, viewer: str) -> None:
        """Администратор удалённо закрыл программу.

        Активный тест сначала тихо сохраняется в черновики: удалённое
        закрытие не должно терять ответы ученика. Диалогов нет — программа
        завершается сама.
        """
        window = self._active_test
        if window is not None:
            try:
                window.request_remote_shutdown()
            except Exception as exc:  # noqa: BLE001 — выход важнее уборки
                print(f"[remote] не удалось закрыть тест: {exc}", file=sys.stderr)
        try:
            from app.core.action_log import log_action

            who = viewer or "администратор"
            log_action(f"Программа закрыта удалённо ({who})")
        except Exception:  # noqa: BLE001 — журнал не должен мешать выходу
            pass
        self._exit_app()

    def _exit_app(self):
        try:
            from app.core.network_guard import NetworkGuard
            NetworkGuard.unblock_internet()
        except Exception as exc:
            print(f"[exit] не удалось вернуть интернет: {exc}")
        QApplication.quit()

    def _show_about(self):
        _AboutDialog(self).exec()
