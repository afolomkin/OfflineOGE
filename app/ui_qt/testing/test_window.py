"""Qt-окно прохождения теста и страница результата."""

from __future__ import annotations

import threading
import time
from functools import partial

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import anti_cheat
from app.core import eggs as egg_registry
from app.core import pending_sessions
from app.core import settings_repo
from app.core.error_log import log_ui_error
from app.core.student_profile_repo import load_quick_stats
from app.ui_qt.design.widgets import (
    Card,
    apply_card,
    make_button,
    page_background,
    remove_window_close_button,
    restyle_button,
    show_message,
    summary_chip,
    tint,
)
from app.ui_qt.theme import Theme
from app.ui_qt import new_year as ui_new_year
from app.ui_qt.eggs_ui import EggToast
from app.ui_qt.new_year_result import ConfettiOverlay, FestiveFigure
from app.ui_qt.bridge import app_bridge
from app.ui_qt.common import fit_message_buttons as _fit_message_buttons
from app.ui_qt.testing.canvas import PEN_COLORS, TaskCanvas
from app.ui_qt.testing.common import (
    ScaledImageLabel,
    ask_yes_no as _ask_yes_no,
)
from app.ui_qt.testing.draft_review import DraftReviewWindow
from app.ui_qt.testing.grinch import (
    GRINCH_BOTTOM_OVERHANG,
    GrinchThief,
    overlay_height,
)
from app.ui_qt.testing.image_cache import TaskImageCache
from app.ui_qt.testing.session import TestResult, TestSession
from app.core.offline_exchange import (
    export_result_to_file,
    export_test_to_file,
    PACKAGE_EXTENSION,
)

from app.ui_qt.testing.result_page import (
    ResultChart,
    ResultPage,
    TheoryDialog,
)

# --------------------------------------------------------------------- helpers
def _task_button_qss(state: str) -> str:
    flagged = state.endswith("_flagged")
    base = state[:-8] if flagged else state
    border_w = 2 if flagged else 1
    if base == "current":
        bg, hover, fg = Theme.PRIMARY, Theme.PRIMARY_HOVER, "#FFFFFF"
        border = Theme.WARNING if flagged else Theme.PRIMARY
    elif base == "filled":
        bg, hover, fg = (
            tint(Theme.SUCCESS, 0.14),
            tint(Theme.SUCCESS, 0.22),
            Theme.SUCCESS_DARK,
        )
        border = Theme.WARNING if flagged else tint(Theme.SUCCESS, 0.45)
    elif flagged:
        bg, hover, fg = (
            tint(Theme.WARNING, 0.16),
            tint(Theme.WARNING, 0.24),
            Theme.TEXT_PRIMARY,
        )
        border = Theme.WARNING
    else:
        bg, hover, fg = Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY
        border = Theme.BORDER
    return (
        f"QPushButton {{ background-color: {bg}; color: {fg};"
        f"border: {border_w}px solid {border}; border-radius: {Theme.RADIUS_SM}px;"
        "font-weight: 600; padding: 0; }"
        f"QPushButton:hover {{ background-color: {hover}; }}"
    )



# --------------------------------------------------------------------- test
class TestWindow(QMainWindow):
    """Полноэкранное окно теста: задания, ответы, теория, черновики, результат."""

    closed = Signal()
    practice_mistakes_requested = Signal(object)
    _autosave_finished = Signal(bool, float, str)

    #: Период фонового автосохранения и пауза после последней правки.
    #: Автосохранение пишет на локальный диск, поэтому частые записи дешевы,
    #: но и они не должны идти чаще минимального интервала.
    AUTOSAVE_INTERVAL_MS = 45_000
    AUTOSAVE_DEBOUNCE_MS = 6_000
    #: Минимальный интервал между записями автосохранения, секунды.
    AUTOSAVE_MIN_INTERVAL_S = 15.0

    def __init__(self, pending: dict | None = None) -> None:
        super().__init__()
        self.session = TestSession(pending)
        self._current_index: int | None = None
        self._image_cache = TaskImageCache(self)
        self._image_cache.decoded.connect(self._on_image_decoded)
        self._image_generation = 0
        self._image_request: tuple[int, int, int, str] | None = None
        self._image_displayed = False
        self._task_button_styles = {
            state: _task_button_qss(state)
            for state in (
                "current",
                "filled",
                "empty",
                "current_flagged",
                "filled_flagged",
                "empty_flagged",
            )
        }
        self._task_button_states: list[str | None] = [None] * self.session.total_tasks
        self._drawing = False
        self._tool = "pen"
        self._pen_index = 0
        self._pen_width = 4.0
        self._compact: set[int] = set()
        self._finished = False
        self._closing = False
        self._closed_emitted = False
        self._result: TestResult | None = None
        self._review_win: DraftReviewWindow | None = None
        self._chat_win = None
        self._calc_win = None
        #: Гринч-воришка: за сессию приходит один раз и уносит «Завершить».
        self._grinch_shown = False
        self._grinch: GrinchThief | None = None
        self._grinch_timer: QTimer | None = None
        self._grinch_delay_timer: QTimer | None = None
        #: Нажатия «Теории» и уходы из окна — условия прихода Гринча.
        self._theory_presses = 0
        self._grinch_focus_baseline = 0
        self._calculator_allowed = settings_repo.is_calculator_allowed(
            self.session.filepath,
            practice=bool(self.session.practice or self.session.no_save),
        )
        # Счётчики уходов из окна продолжают восстановленные значения:
        # иначе после «Продолжить» они обнулялись и затирали старые при сдаче.
        self._focus_lost_count = int(
            getattr(self.session, "focus_lost_count", 0) or 0
        )
        self._grinch_focus_baseline = self._focus_lost_count
        self._focus_away_seconds = float(
            getattr(self.session, "focus_away_seconds", 0.0) or 0.0
        )
        self._focus_away_since: float | None = None
        #: Задание, в котором ученик покинул окно (индекс с нуля).
        self._focus_task_index: int | None = None
        #: Уходы по заданиям: ``{номер: {"count": "seconds"}}``.
        self._focus_by_task: dict[int, dict] = {}
        for task, slot in (getattr(self.session, "focus_by_task", {}) or {}).items():
            try:
                number = int(task)
            except (TypeError, ValueError):
                continue
            if number <= 0 or not isinstance(slot, dict):
                continue
            self._focus_by_task[number] = {
                "count": int(slot.get("count", 0) or 0),
                "seconds": float(slot.get("seconds", 0.0) or 0.0),
            }
        self._suppress_focus = False
        self._app = QApplication.instance()
        #: Есть несохранённые изменения ответов или рисунков.
        self._dirty = False
        #: ``time.monotonic()`` последней записи автосохранения.
        self._last_autosave_at = 0.0
        #: Отложенный повтор автосохранения, если запись шла слишком часто.
        self._autosave_pending = False
        #: Фоновая запись автосейва уже выполняется.
        self._autosave_in_flight = False
        self._autosave_io_lock = threading.Lock()
        self._autosave_finished.connect(
            self._on_autosave_finished, Qt.QueuedConnection
        )
        #: Последнее сообщение о сбое сохранения: не показываем его повторно,
        #: пока проблема не исчезнет.
        self._save_problem = ""

        title = _state.oge_title or "Тестирование"
        if self.session.practice:
            title = f"Тренировка · {title}"
        if self.session.no_save:
            self.setWindowTitle(
                f"{self.session.mode_title or 'Тест'} · {self.session.klass}"
            )
        else:
            self.setWindowTitle(f"{title} | Вариант №{self.session.variant}")
        remove_window_close_button(self)
        self.setMinimumSize(1000, 650)
        self.resize(1400, 900)

        self._build_ui()
        #: После толчка украденная кнопка возвращается через 3 секунды.
        self._grinch_timer = QTimer(self)
        self._grinch_timer.setSingleShot(True)
        self._grinch_timer.setInterval(3000)
        self._grinch_timer.timeout.connect(self._restore_finish_button)
        #: После возвращения в окно Гринч выходит не сразу, а через 5 секунд.
        self._grinch_delay_timer = QTimer(self)
        self._grinch_delay_timer.setSingleShot(True)
        self._grinch_delay_timer.setInterval(5000)
        self._grinch_delay_timer.timeout.connect(self._summon_grinch)
        QShortcut(QKeySequence("Ctrl+Z"), self, self._undo_drawing)
        QShortcut(QKeySequence("Ctrl+Y"), self, self._redo_drawing)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self._redo_drawing)
        QShortcut(QKeySequence("Alt+Left"), self, self._prev_task)
        QShortcut(QKeySequence("Alt+Right"), self, self._next_task)
        QShortcut(QKeySequence("PgUp"), self, self._prev_task)
        QShortcut(QKeySequence("PgDown"), self, self._next_task)
        try:
            app_bridge.effects_changed.connect(self._reload_newyear)
        except Exception:  # noqa: BLE001 — украшение не важнее запуска
            pass
        if self.session.practice:
            # «Отложить» пишет черновик по ключу ученика и могло бы затереть
            # недоделанный полный тест — в тренировке эта кнопка не нужна.
            later_btn = getattr(self, "later_btn", None)
            if later_btn is not None:
                later_btn.hide()
        if self.session.no_save:
            # Разбор ничего не сохраняет: ни черновиков, ни пакета варианта.
            for name in ("later_btn", "export_variant_btn"):
                button = getattr(self, name, None)
                if button is not None:
                    button.hide()
        self._start_timer()
        self._start_autosave()

        # Уходы из окна только считаются: баннер-предупреждение двигал
        # раскладку и мешал ученику, поэтому на экран он не выводится.
        if self._app is not None:
            self._app.applicationStateChanged.connect(self._on_app_state_changed)

        QTimer.singleShot(0, self._initial_task)
        QTimer.singleShot(0, self._position_plant)

    def embed_into(self, container: QStackedWidget) -> None:
        """Показывает тест внутри главного окна, не создавая новое окно."""
        self.setMinimumSize(0, 0)
        self.setWindowFlags(Qt.Widget)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        container.addWidget(self)
        container.setCurrentWidget(self)
        self.show()
        # После добавления в QStackedWidget раскладка иногда остаётся от
        # исходного размера окна. Принудительно растягиваем тест на контейнер,
        # чтобы не приходилось «сворачивать/разворачивать» окно.
        self._fit_embedded(container)
        QTimer.singleShot(0, lambda: self._fit_embedded(container))
        self._update_toolbar_compact()
        QTimer.singleShot(0, self._position_plant)

    def _fit_embedded(self, container: QStackedWidget) -> None:
        if self.parentWidget() is not container:
            return
        try:
            self.resize(container.size())
            container.updateGeometry()
            self.updateGeometry()
        except Exception:
            pass

    def _initial_task(self) -> None:
        if self._current_index is None:
            self._prepare_fresh_coord()
            self._switch_task(0)

    def _prepare_fresh_coord(self) -> None:
        """Свежий тест: рисунок живёт в пикселях холста ученика.

        Размер окна у учеников разный, а просмотр черновика на другом
        компьютере должен показывать картинку и штрихи на тех же местах.
        Поэтому система координат — сам холст, а не постоянные 1000×700.
        Восстановленную сессию не трогаем: там размер уже записан.
        """
        session = self.session
        fresh = (
            not session.drawing_data
            and not session.backup_drafts
            and not any(session.answers)
            and session.canvas_size == (1000, 700)
        )
        if not fresh:
            return
        self.canvas.set_coord_auto(True)
        self.session.set_canvas_size(*self.canvas.coord_size)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        page_background(central)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_top_bar())

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        self.test_page = self._build_test_page()
        self.stack.addWidget(self.test_page)
        root.addWidget(self.stack, 1)

        # Новогоднее настроение: прозрачный слой с Дедом Морозом поверх
        # теста. Мышь он не ловит, поэтому ответы и кнопки работают как
        # обычно, а таймер крутится только пока окно видимо.
        self._newyear = ui_new_year.NewYearOverlay(
            central,
            enabled=ui_new_year.load_enabled(getattr(_state, "filepath", "")),
        )
        self._newyear.set_anchors(
            canvas_card=getattr(self, "canvas_card", None),
            sidebar=getattr(self, "_answers_sidebar", None),
            canvas=getattr(self, "canvas", None),
        )
        answers = getattr(self.session, "answers", None) or []
        answered = sum(1 for ans in answers if str(ans or "").strip())
        self._newyear.set_progress(answered, len(answers))
        self._newyear.santa_limit_reached.connect(self._on_santa_limit_reached)
        self._newyear.setGeometry(central.rect())
        self._newyear.show()
        self._newyear.raise_()
        self._egg_toast = EggToast(central, top_offset=72)
        central.installEventFilter(self)
        QTimer.singleShot(0, self._sync_newyear)

        self._update_toolbar_compact()

    def _build_top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("test-topbar")
        bar.setFixedHeight(58)
        bar.setStyleSheet(
            f"QFrame#test-topbar {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(12)
        self._topbar_layout = layout

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(0)
        if self.session.no_save:
            student_text = f"Класс {self.session.klass}"
            # Явно предупреждаем: это просмотр, результат никуда не пишется.
            meta_text = (
                f"{self.session.mode_title or 'Тест'} · результат не сохраняется"
                f" · {self.session.test_date}"
            )
        else:
            student_text = f"{self.session.lname} {self.session.fname}"
            meta_text = (
                f"{self.session.klass} · Вариант №{self.session.variant}"
                f" · {self.session.test_date}"
            )
        student = QLabel(student_text)
        student.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.addWidget(student)
        meta = QLabel(meta_text)
        meta_color = Theme.WARNING if self.session.no_save else Theme.TEXT_TERTIARY
        meta.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {meta_color};"
            "background: transparent;"
        )
        info.addWidget(meta)
        layout.addLayout(info)

        # Компактный прогресс ученика рядом с ФИО: тесты и освоенные навыки.
        # Для импортированного/разбора без ученика и для режима без
        # сохранения счётчик не нужен. Один лёгкий SELECT на окно.
        self.stats_label = QLabel("")
        self.stats_label.setVisible(False)
        self.stats_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.PRIMARY};"
            "background: transparent; font-weight: 600; padding-left: 8px;"
        )
        if self.session.student_id > 0:
            stats = load_quick_stats(self.session.student_id, self.session.filepath)
            self.stats_label.setText(
                f"Тестов: {int(stats.get('tests', 0))} · "
                f"Навыки: {int(stats.get('skills_percent', 0))}%"
            )
            self.stats_label.setToolTip(
                "Освоено микронавыков: "
                f"{int(stats.get('skills_mastered', 0))} из "
                f"{int(stats.get('skills_total', 0))}"
            )
            self.stats_label.setVisible(True)
        layout.addWidget(self.stats_label)
        layout.addStretch()

        self.timer_label = QLabel("00:00")
        self.timer_label.setFixedHeight(36)
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setStyleSheet(self._timer_qss(Theme.TEXT_PRIMARY))
        layout.addWidget(self.timer_label)

        self.online_help_btn = make_button(
            "Помощь", "secondary", "fa5s.headset", height=36
        )
        self.online_help_btn.setToolTip(
            "Показать 6-значный код для онлайн-помощи учителя через интернет"
        )
        self.online_help_btn.clicked.connect(self._open_online_help)
        layout.addWidget(self.online_help_btn)
        QTimer.singleShot(0, self._bind_online_help_badge)

        exit_btn = make_button("Выйти", "ghost", "fa5s.sign-out-alt", height=36)
        exit_btn.setToolTip("Выйти из теста без сохранения")
        exit_btn.clicked.connect(self.close)
        layout.addWidget(exit_btn)
        return bar

    def _find_online_session(self):
        win = self.window()
        session = getattr(win, "_online_assist", None)
        if session is not None:
            return session
        for top in QApplication.topLevelWidgets():
            session = getattr(top, "_online_assist", None)
            if session is not None:
                return session
        return None

    def _bind_online_help_badge(self) -> None:
        session = self._find_online_session()
        if session is None:
            return
        try:
            session.active_changed.connect(self._sync_online_help_badge)
            self._sync_online_help_badge(session.is_running)
        except Exception:
            pass

    def _sync_online_help_badge(self, active: bool) -> None:
        btn = getattr(self, "online_help_btn", None)
        if btn is None:
            return
        try:
            if active:
                btn.setText("Помощь • онлайн")
                restyle_button(btn, "primary")
            else:
                btn.setText("Помощь")
                restyle_button(btn, "secondary")
        except RuntimeError:
            pass

    def _open_online_help(self) -> None:
        session = self._find_online_session()
        if session is not None:
            session.show_dialog(self)

    def _timer_qss(self, color: str) -> str:
        return (
            f"background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 4px 18px;"
            "font-size: 19px;"
            f"font-weight: bold; color: {color};"
        )

    def _export_variant_for_student(self) -> None:
        """Экспортирует текущий вариант в .oge-файл для ученика.

        Не пишет ничего в базу. После сохранения закрывает окно теста.
        """
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        self._suppress_focus = True
        try:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Сохранить вариант для ученика",
                f"вариант_{self.session.variant}.oge",
                f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
            )
        finally:
            self._suppress_focus = False
        if not path:
            return
        if not path.endswith(PACKAGE_EXTENSION):
            path += PACKAGE_EXTENSION

        student = [
            self.session.klass,
            self.session.lname,
            self.session.fname,
            self.session.och,
            self.session.variant,
            self.session.test_date,
        ]

        try:
            export_test_to_file(
                self.session.filepath,
                student,
                self.session.variant,
                self.session.test_date,
                list(self.session.images),
                path,
            )
            show_message(
                self,
                QMessageBox.Information,
                "Готово",
                f"Вариант сохранён в файл:\n{path}\n\nОкно будет закрыто.",
            )
            self.close()
        except Exception as ex:  # noqa: BLE001
            show_message(self, QMessageBox.Critical, "Ошибка экспорта", str(ex))

    def _build_test_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        left = QWidget()
        left.setStyleSheet("background: transparent;")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)

        header = QFrame()
        apply_card(header, Theme.RADIUS_LG)
        header.setFixedHeight(56)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 8, 12, 8)
        hl.setSpacing(8)

        self.prev_task_btn = make_button("", "secondary", "fa5s.chevron-left", height=34)
        self.prev_task_btn.setFixedWidth(36)
        self.prev_task_btn.setToolTip("Предыдущее задание (Alt+← / PgUp)")
        self.prev_task_btn.clicked.connect(self._prev_task)
        hl.addWidget(self.prev_task_btn)

        self.task_title = QLabel("Задание № 1")
        self.task_title.setStyleSheet(
            f"font-size: 18px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        hl.addWidget(self.task_title)

        self.next_task_btn = make_button("", "secondary", "fa5s.chevron-right", height=34)
        self.next_task_btn.setFixedWidth(36)
        self.next_task_btn.setToolTip("Следующее задание (Alt+→ / PgDown)")
        self.next_task_btn.clicked.connect(self._next_task)
        hl.addWidget(self.next_task_btn)

        self.flag_btn = make_button("Вернуться позже", "secondary", "fa5s.flag")
        self.flag_btn.setToolTip(
            "Отметить задание флажком, чтобы не забыть перепроверить его перед сдачей"
        )
        self.flag_btn.clicked.connect(self._toggle_flag)
        hl.addWidget(self.flag_btn)

        hl.addStretch()

        if self._calculator_allowed:
            self.calc_btn = make_button("Калькулятор", "secondary", "fa5s.calculator")
            self.calc_btn.setToolTip(
                "Открыть встроенный калькулятор программиста (2 / 8 / 10 / 16 СС и степени 2ⁿ)"
            )
            self.calc_btn.clicked.connect(self._open_calculator)
            hl.addWidget(self.calc_btn)

        if self.session.theory_available:
            self.theory_btn = make_button("Теория", "primary", "fa5s.book-open")
            self.theory_btn.clicked.connect(self._open_theory)
            hl.addWidget(self.theory_btn)

        self.chat_btn = make_button("Почта", "primary", "fa5s.envelope")
        self.chat_btn.clicked.connect(self._open_chat)
        hl.addWidget(self.chat_btn)

        self.clear_btn = make_button("Очистить", "secondary", "fa5s.eraser")
        self.clear_btn.clicked.connect(self._clear_drawings)
        hl.addWidget(self.clear_btn)

        self.draw_btn = make_button("Черновик", "danger", "fa5s.pen")
        self.draw_btn.clicked.connect(self._toggle_drawing)
        hl.addWidget(self.draw_btn)

        self.zoom_btn = make_button("", "secondary", "fa5s.search-minus")
        self.zoom_btn.setFixedWidth(46)
        self.zoom_btn.setToolTip("Уменьшить изображение")
        self.zoom_btn.clicked.connect(self._toggle_compact)
        hl.addWidget(self.zoom_btn)

        ll.addWidget(header)
        ll.addWidget(self._build_draft_bar())

        # Полоса о сбое сохранения: автосохранение повторяется часто, поэтому
        # окно на каждый сбой не показываем — только этот баннер.
        self.save_banner = QLabel("")
        self.save_banner.setWordWrap(True)
        self.save_banner.setVisible(False)
        self.save_banner.setStyleSheet(
            f"background-color: {tint(Theme.DANGER, 0.16)};"
            f"color: {Theme.TEXT_PRIMARY};"
            f"border: 1px solid {tint(Theme.DANGER, 0.45)};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 8px 12px;"
            "font-size: 13px; font-weight: bold;"
        )
        ll.addWidget(self.save_banner)

        self.canvas_card = QFrame()
        apply_card(self.canvas_card, Theme.RADIUS_LG)
        canvas_layout = QVBoxLayout(self.canvas_card)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = TaskCanvas(self.canvas_card)
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        self.canvas.history_changed.connect(self._update_history_buttons)
        self.canvas.coord_size_changed.connect(self.session.set_canvas_size)
        self.canvas_card.installEventFilter(self)
        canvas_layout.addWidget(self.canvas, 1)
        ll.addWidget(self.canvas_card, 1)

        self.plant = QLabel(self.canvas_card)
        self.plant.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.plant.setStyleSheet("background: transparent;")
        self.plant.resize(80, 145)
        self.plant.hide()
        self._load_plant()

        layout.addWidget(left, 1)
        layout.addWidget(self._build_sidebar())
        return page

    def _build_draft_bar(self) -> QWidget:
        """Вторая строка инструментов: перо, фигуры, отмена, толщина, цвет."""
        bar = QFrame()
        apply_card(bar, Theme.RADIUS_MD)
        bar.setFixedHeight(46)
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(10, 4, 10, 4)
        hl.setSpacing(4)

        self.pen_btn = make_button("", "primary", "fa5s.pen", height=32)
        self.line_btn = make_button("", "secondary", "fa5s.slash", height=32)
        self.rect_btn = make_button("", "secondary", "fa5s.square", height=32)
        self.ellipse_btn = make_button("", "secondary", "fa5s.circle", height=32)
        self.arrow_btn = make_button("", "secondary", "fa5s.arrow-right", height=32)
        self.eraser_btn = make_button("", "secondary", "fa5s.eraser", height=32)
        self._tool_buttons = (
            (self.pen_btn, "pen", "Перо — свободное рисование"),
            (self.line_btn, "line", "Линия (Shift — угол 45°)"),
            (self.rect_btn, "rect", "Прямоугольник (Shift — квадрат)"),
            (self.ellipse_btn, "ellipse", "Окружность (Shift — круг)"),
            (self.arrow_btn, "arrow", "Стрелка (Shift — угол 45°)"),
            (self.eraser_btn, "eraser", "Ластик — стирать штрихи"),
        )
        for button, tool, tip in self._tool_buttons:
            button.setFixedWidth(34)
            button.setToolTip(tip)
            button.clicked.connect(partial(self._set_tool, tool))
            hl.addWidget(button)

        hl.addWidget(self._draft_separator())

        self.undo_btn = make_button("", "secondary", "fa5s.undo", height=32)
        self.undo_btn.setFixedWidth(34)
        self.undo_btn.setToolTip("Отменить (Ctrl+Z)")
        self.undo_btn.clicked.connect(self._undo_drawing)
        hl.addWidget(self.undo_btn)

        self.redo_btn = make_button("", "secondary", "fa5s.redo", height=32)
        self.redo_btn.setFixedWidth(34)
        self.redo_btn.setToolTip("Повторить (Ctrl+Y)")
        self.redo_btn.clicked.connect(self._redo_drawing)
        hl.addWidget(self.redo_btn)

        self.reset_view_btn = make_button(
            "", "secondary", "fa5s.expand-arrows-alt", height=32
        )
        self.reset_view_btn.setFixedWidth(34)
        self.reset_view_btn.setToolTip("Сбросить масштаб")
        self.reset_view_btn.clicked.connect(self._reset_view)
        hl.addWidget(self.reset_view_btn)

        hl.addWidget(self._draft_separator())

        self.width_buttons: list[tuple[QPushButton, float]] = []
        for width, label, tip in (
            (2.0, "·", "Тонкое перо"),
            (4.0, "•", "Среднее перо"),
            (7.0, "●", "Толстое перо"),
        ):
            button = make_button(label, "secondary", None, height=32)
            button.setFixedWidth(30)
            button.setToolTip(tip)
            button.clicked.connect(partial(self._set_pen_width, width))
            self.width_buttons.append((button, width))
            hl.addWidget(button)

        hl.addWidget(self._draft_separator())

        self.color_buttons: list[tuple[QPushButton, int]] = []
        for index, color in enumerate(PEN_COLORS):
            button = QPushButton()
            button.setFixedSize(22, 22)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip("Цвет пера")
            button.clicked.connect(partial(self._set_pen_color, index))
            self.color_buttons.append((button, index))
            hl.addWidget(button)

        hl.addStretch()
        self.draft_hint = QLabel("Рисуйте в любом месте поля")
        self.draft_hint.setToolTip(
            "Рисовать можно по всему полю, не только по картинке.\n"
            "Колесо — масштаб, СКМ — двигать картинку."
        )
        self.draft_hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        hl.addWidget(self.draft_hint)

        bar.setVisible(False)
        self.draft_bar = bar
        self._restyle_pen_width()
        self._restyle_pen_color()
        self._update_history_buttons()
        return bar

    @staticmethod
    def _draft_separator() -> QWidget:
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFixedHeight(22)
        line.setStyleSheet(f"color: {Theme.BORDER};")
        return line

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        self._answers_sidebar = sidebar
        sidebar.setFixedWidth(340)
        sidebar.setObjectName("answers-sidebar")
        sidebar.setStyleSheet(
            f"QFrame#answers-sidebar {{ background-color: {Theme.BG_CARD};"
            f"border-left: 1px solid {Theme.BORDER}; }}\n"
            "QLabel { background: transparent; }"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        info = Card(margins=(14, 10, 14, 10), spacing=2)
        if self.session.no_save:
            name_text = f"Класс {self.session.klass}"
            info_meta_text = (
                f"{self.session.mode_title or 'Тест'} · {self.session.test_date}"
            )
        else:
            name_text = f"{self.session.lname} {self.session.fname}"
            info_meta_text = (
                f"Класс: {self.session.klass}  |  Вариант: {self.session.variant}"
            )
        name = QLabel(name_text)
        name.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.body.addWidget(name)

        meta = QLabel(info_meta_text)
        meta.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        info.body.addWidget(meta)
        layout.addWidget(info)

        self.flagged_summary_btn = QPushButton("")
        self.flagged_summary_btn.setCursor(Qt.PointingHandCursor)
        self.flagged_summary_btn.setVisible(False)
        self.flagged_summary_btn.setToolTip(
            "Нажмите, чтобы перейти к следующему отмеченному заданию"
        )
        self.flagged_summary_btn.setStyleSheet(
            f"QPushButton {{ background-color: {tint(Theme.WARNING, 0.16)};"
            f"color: {Theme.TEXT_PRIMARY};"
            f"border: 1px solid {Theme.WARNING};"
            f"border-radius: {Theme.RADIUS_SM}px;"
            f"padding: 7px 10px; font-size: {Theme.FONT_SIZE_CAPTION}px;"
            "font-weight: 600; text-align: left; }}"
            f"QPushButton:hover {{ background-color: {tint(Theme.WARNING, 0.25)}; }}"
        )
        self.flagged_summary_btn.clicked.connect(self._jump_next_flagged)
        layout.addWidget(self.flagged_summary_btn)

        scroll = QScrollArea()
        self._answers_scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 2, 0)
        rows.setSpacing(4)

        self.entries: list[QLineEdit] = []
        self.task_buttons: list[QPushButton] = []

        for i in range(self.session.total_tasks):
            row = QFrame()
            apply_card(row, Theme.RADIUS_SM)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(5, 4, 5, 4)
            rl.setSpacing(6)

            btn = QPushButton(str(self.session.task_number(i)))
            btn.setFixedSize(46, 38)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=i: self._switch_task(i))
            rl.addWidget(btn)
            self.task_buttons.append(btn)

            entry = QLineEdit()
            entry.setPlaceholderText("Ответ")
            entry.setMinimumHeight(Theme.CONTROL_HEIGHT)
            entry.setText(self.session.answers[i])
            entry.setStyleSheet(
                f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
                f"border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_SM}px;"
                "padding: 5px 9px; font-size: 14px;"
                f"color: {Theme.TEXT_PRIMARY}; }}"
                f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
            )
            entry.textChanged.connect(partial(self._on_answer_changed, i))
            entry.returnPressed.connect(partial(self._focus_next, i))
            entry.installEventFilter(self)
            rl.addWidget(entry, 1)
            self.entries.append(entry)

            rows.addWidget(row)

        rows.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        self.export_variant_btn = make_button(
            "Экспортировать вариант",
            "ghost",
            "fa5s.file-export",
            height=36,
        )
        self.export_variant_btn.setToolTip(
            "Сформировать пакет .oge для ученика и закрыть окно (не сохранять в базу)"
        )
        self.export_variant_btn.clicked.connect(self._export_variant_for_student)
        layout.addWidget(self.export_variant_btn)

        self.later_btn = make_button(
            "Отложить", "warning", "fa5s.clock", height=42
        )
        self.later_btn.clicked.connect(self._save_for_later)
        layout.addWidget(self.later_btn)

        self.finish_btn = make_button(
            "Завершить" if self.session.no_save else "Сдать работу",
            "success",
            "fa5s.check-circle",
            height=50,
        )
        self.finish_btn.setStyleSheet(
            self.finish_btn.styleSheet() + "QPushButton { font-size: 16px; }"
        )
        self.finish_btn.clicked.connect(self._finish)
        layout.addWidget(self.finish_btn)

        self._update_task_buttons()
        self._update_badge()
        return sidebar

    # ------------------------------------------------------------------ plant
    def _load_plant(self) -> None:
        total = int(getattr(_state, "plant_stage", 0) or 0)
        try:
            from app.core import plant_progress
            from app.ui_qt import plant_art, plant_images

            active = plant_progress.active_index(total)
            if active is None:
                self.plant.hide()
                return
            stage = plant_progress.current_stage(total)
            pix = plant_art.pixmap(active, stage)
            if not pix.isNull():
                self.plant.setPixmap(
                    pix.scaled(80, 145, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                species = plant_images.species_for(active)
                self.plant.setToolTip(
                    f"{species.title} · "
                    f"{plant_images.get_stage_name(stage, active)} · "
                    f"{stage}/{plant_progress.STAGES_PER_PLANT}"
                )
                self.plant.show()
                self.plant.raise_()
        except Exception:
            self.plant.hide()

    def _position_plant(self) -> None:
        if self.plant.isVisible():
            self.plant.move(10, max(0, self.canvas_card.height() - self.plant.height() - 10))
            self.plant.raise_()

    # --------------------------------------------------------------- new year
    def _sync_newyear(self) -> None:
        """Растягивает слой с Дедом Морозом на всё окно теста."""
        overlay = getattr(self, "_newyear", None)
        central = self.centralWidget()
        if overlay is None or central is None:
            return
        overlay.setGeometry(central.rect())
        overlay.raise_()
        toast = getattr(self, "_egg_toast", None)
        if toast is not None and toast.isVisible():
            toast.reposition()
            toast.raise_()

    def _reload_newyear(self) -> None:
        """Администратор переключил режим — применяем без перезапуска."""
        overlay = getattr(self, "_newyear", None)
        if overlay is None:
            return
        overlay.set_enabled(ui_new_year.load_enabled(getattr(_state, "filepath", "")))

    def _on_santa_limit_reached(self) -> None:
        """20 щелчков по Деду Морозу: он исчезает, а Гринч уносит кнопку."""
        overlay = getattr(self, "_newyear", None)
        if overlay is not None:
            overlay.dismiss_santa()
        self._summon_grinch()

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.canvas_card and event.type() == QEvent.Resize:
            self._position_plant()
        if obj is self.centralWidget() and event.type() == QEvent.Resize:
            self._sync_newyear()
            self._position_grinch()
        if event.type() == QEvent.FocusIn and obj in self.entries:
            idx = self.entries.index(obj)
            if idx != self._current_index:
                self._switch_task(idx, focus_entry=False)
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------ tasks
    def _prev_task(self) -> None:
        if self._current_index is not None and self._current_index > 0:
            self._switch_task(self._current_index - 1)

    def _next_task(self) -> None:
        if (
            self._current_index is not None
            and self._current_index + 1 < self.session.total_tasks
        ):
            self._switch_task(self._current_index + 1)

    def _switch_task(self, index: int, *, focus_entry: bool = True) -> None:
        if not (0 <= index < self.session.total_tasks):
            return
        if self._current_index is not None:
            self._persist_canvas()

        self.session.switch_to(index)
        self._current_index = index
        self._image_generation += 1
        self._image_displayed = False

        compact = index in self._compact
        image_path = self.session.images[index]
        task_num = self.session.task_number(index)
        self.canvas.set_placeholder("Загрузка изображения…")
        # Не оставляем прежнее задание на экране, пока worker читает новое.
        self.canvas.set_pixmap(None, compact=compact)
        request_id, image = self._image_cache.request(image_path)
        request = (request_id, self._image_generation, index, image_path)
        self._image_request = request
        if image is not None:
            self._display_task_image(*request, image)
        self.canvas.set_pen_index(self._pen_index)
        self.canvas.set_pen_width(self._pen_width)
        self.canvas.set_tool(self._tool)
        self.canvas.set_drawing_enabled(self._drawing)

        strokes = self.session.drawing_data.get(index, [])
        self.session.note_strokes(index, strokes)
        self.canvas.set_strokes(strokes, self.session.canvas_size)

        self.task_title.setText(f"Задание № {task_num}")
        if hasattr(self, "prev_task_btn"):
            self.prev_task_btn.setEnabled(index > 0)
        if hasattr(self, "next_task_btn"):
            self.next_task_btn.setEnabled(index + 1 < self.session.total_tasks)
        self._update_zoom_button(compact)
        self._update_flag_button()
        self._update_task_buttons()
        if focus_entry and 0 <= index < len(self.entries):
            entry = self.entries[index]
            if not entry.hasFocus():
                entry.setFocus()
            scroll = getattr(self, "_answers_scroll", None)
            if scroll is not None:
                scroll.ensureWidgetVisible(entry)

    def _on_image_decoded(self, request_id: int, path: str, image: QImage) -> None:
        request = self._image_request
        if request is None or request[0] != request_id or request[3] != path:
            return
        self._display_task_image(*request, image)

    def _display_task_image(
        self,
        request_id: int,
        generation: int,
        index: int,
        path: str,
        image: QImage,
    ) -> None:
        request = (request_id, generation, index, path)
        if (
            self._closing
            or generation != self._image_generation
            or index != self._current_index
            or self._image_request != request
            or not (0 <= index < len(self.session.images))
            or self.session.images[index] != path
        ):
            return
        if image.isNull():
            self.canvas.set_placeholder(
                f"Не удалось открыть изображение задания №{self.session.task_number(index)}"
            )
            return
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            self.canvas.set_placeholder(
                f"Не удалось открыть изображение задания №{self.session.task_number(index)}"
            )
            return
        self.canvas.set_pixmap(pixmap, compact=index in self._compact)
        if not self._image_displayed:
            self._image_displayed = True
            self._prefetch_adjacent(index)

    def _prefetch_adjacent(self, index: int) -> None:
        for neighbor in (index - 1, index + 1):
            if 0 <= neighbor < self.session.total_tasks:
                self._image_cache.prefetch(self.session.images[neighbor])

    def _persist_canvas(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        new = self.canvas.strokes()
        self.session.note_strokes(index, new)
        self.session.drawing_data[index] = new
        self.session.set_canvas_size(*self.canvas.coord_size)
        self._lock_coord()

    def _lock_coord(self) -> None:
        """После первого штриха сетку координат больше не меняем.

        Иначе на пустом задании можно было бы раздвинуть окно, и уже
        нарисованные черновики соседних заданий «поехали» бы в просмотре.
        """
        if not self.canvas.coord_auto:
            return
        if any(self.session.drawing_data.values()):
            self.canvas.set_coord_auto(False)

    def _on_strokes_changed(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        new = self.canvas.strokes()
        self.session.note_strokes(index, new)
        self.session.drawing_data[index] = new
        self.session.set_canvas_size(*self.canvas.coord_size)
        self._lock_coord()
        self._mark_dirty()

    def _update_task_buttons(self) -> None:
        for i, btn in enumerate(self.task_buttons):
            flagged = i in self.session.flagged_tasks
            filled = self.session.answer_is_filled(i)
            if i == self._current_index:
                base = "current"
            elif filled:
                base = "filled"
            else:
                base = "empty"
            state = f"{base}_flagged" if flagged else base
            number = self.session.task_number(i)
            label = f"{number} ⚑" if flagged else str(number)
            if btn.text() != label:
                btn.setText(label)
            if flagged:
                status = "ответ вписан" if filled else "без ответа"
                btn.setToolTip(
                    f"Задание №{number} · отмечено «вернуться позже» ({status})"
                )
            else:
                btn.setToolTip(f"Перейти к заданию №{number}")
            if self._task_button_states[i] == state:
                continue
            btn.setStyleSheet(self._task_button_styles[state])
            self._task_button_states[i] = state
        self._update_flagged_summary()

    def _update_flag_button(self) -> None:
        btn = getattr(self, "flag_btn", None)
        if btn is None:
            return
        flagged = (
            self._current_index is not None
            and self._current_index in self.session.flagged_tasks
        )
        compact = self.width() < 1180
        restyle_button(
            btn,
            "warning" if flagged else "secondary",
            "fa5s.flag",
        )
        text = "Отмечено" if flagged else "Вернуться позже"
        btn.setText("" if compact else text)
        btn.setToolTip(
            "Снять флажок «вернуться позже»"
            if flagged
            else "Отметить задание флажком, чтобы не забыть перепроверить его перед сдачей"
        )

    def _update_flagged_summary(self) -> None:
        banner = getattr(self, "flagged_summary_btn", None)
        if banner is None:
            return
        flagged = sorted(self.session.flagged_tasks)
        if not flagged:
            banner.setVisible(False)
            return
        nums = ", ".join(
            f"№{self.session.task_number(i)}" for i in flagged[:6]
        )
        if len(flagged) > 6:
            nums += "…"
        banner.setText(f"⚑ Вернуться позже ({len(flagged)}): {nums}")
        banner.setVisible(True)

    def _toggle_flag(self) -> None:
        if self._current_index is None:
            return
        idx = self._current_index
        if idx in self.session.flagged_tasks:
            self.session.flagged_tasks.discard(idx)
        else:
            self.session.flagged_tasks.add(idx)
        self._update_flag_button()
        self._update_task_buttons()
        self._mark_dirty()

    def _jump_next_flagged(self) -> None:
        flagged = sorted(self.session.flagged_tasks)
        if not flagged:
            return
        cur = -1 if self._current_index is None else self._current_index
        for idx in flagged:
            if idx > cur:
                self._switch_task(idx)
                return
        self._switch_task(flagged[0])

    def _open_calculator(self) -> None:
        if not self._calculator_allowed:
            return
        if self._calc_win is not None:
            self._calc_win.show()
            self._calc_win.raise_()
            self._calc_win.activateWindow()
            return
        from app.ui_qt.testing.calculator import ProgrammerCalculatorDialog

        self._calc_win = ProgrammerCalculatorDialog(
            self,
            on_insert_answer=self._insert_calc_answer,
        )
        self._calc_win.show()
        self._calc_win.raise_()
        self._calc_win.activateWindow()

    def _insert_calc_answer(self, text: str) -> None:
        if self._current_index is None or not text:
            return
        if 0 <= self._current_index < len(self.entries):
            self.entries[self._current_index].setText(text)

    def _update_toolbar_compact(self) -> None:
        """На узком окне оставляет у второстепенных кнопок только иконки."""
        compact = self.width() < 1180
        for button, text in (
            (getattr(self, "calc_btn", None), "Калькулятор"),
            (getattr(self, "theory_btn", None), "Теория"),
            (getattr(self, "clear_btn", None), "Очистить"),
        ):
            if button is None:
                continue
            button.setText("" if compact else text)
            button.setToolTip(text)
        self._update_flag_button()
        hint = getattr(self, "draft_hint", None)
        if hint is not None:
            hint.setVisible(not compact)

    def _update_zoom_button(self, compact: bool) -> None:
        restyle_button(
            self.zoom_btn,
            "primary" if compact else "secondary",
            "fa5s.search-plus" if compact else "fa5s.search-minus",
        )
        self.zoom_btn.setToolTip(
            "Увеличить изображение" if compact else "Уменьшить изображение"
        )

    def _on_answer_changed(self, index: int, text: str) -> None:
        self.session.set_answer(index, text)
        self._update_task_buttons()
        self._mark_dirty()
        overlay = getattr(self, "_newyear", None)
        if overlay is not None and self.session.answers:
            answered = sum(1 for ans in self.session.answers if str(ans or "").strip())
            total = len(self.session.answers)
            overlay.set_progress(answered, total)
            if answered >= total:
                overlay.notify_all_answered()

    def _focus_next(self, index: int) -> None:
        if index + 1 < len(self.entries):
            self._switch_task(index + 1, focus_entry=True)

    def _toggle_drawing(self) -> None:
        self._drawing = not self._drawing
        self.canvas.set_drawing_enabled(self._drawing)
        self.draft_bar.setVisible(self._drawing)
        if self._drawing:
            self.draw_btn.setText("Рисование")
            restyle_button(self.draw_btn, "success")
            self.canvas.set_pen_index(self._pen_index)
            self.canvas.set_pen_width(self._pen_width)
            self._set_tool(self._tool)
            self._restyle_pen_width()
            self._restyle_pen_color()
        else:
            self.draw_btn.setText("Черновик")
            restyle_button(self.draw_btn, "danger")

    def _set_tool(self, tool: str, *_args) -> None:
        allowed = {"pen", "line", "eraser", "rect", "ellipse", "arrow"}
        self._tool = tool if tool in allowed else "pen"
        self.canvas.set_tool(self._tool)
        for button, name, _tip in self._tool_buttons:
            restyle_button(
                button, "primary" if name == self._tool else "secondary"
            )

    def _set_pen_width(self, width: float) -> None:
        self._pen_width = float(width)
        if hasattr(self, "canvas"):
            self.canvas.set_pen_width(self._pen_width)
        self._restyle_pen_width()

    def _restyle_pen_width(self) -> None:
        for button, value in getattr(self, "width_buttons", ()):
            restyle_button(
                button,
                "primary" if abs(value - self._pen_width) < 0.1 else "secondary",
            )
            # У узкой кнопки штатные боковые отступы съедают весь текст.
            button.setStyleSheet(
                button.styleSheet() + "QPushButton { padding: 0; font-size: 15px; }"
            )

    def _set_pen_color(self, index: int) -> None:
        self._pen_index = max(0, min(int(index), len(PEN_COLORS) - 1))
        if hasattr(self, "canvas"):
            self.canvas.set_pen_index(self._pen_index)
        self._restyle_pen_color()

    def _restyle_pen_color(self) -> None:
        for button, value in getattr(self, "color_buttons", ()):
            selected = value == self._pen_index
            border = Theme.TEXT_PRIMARY if selected else Theme.BORDER
            border_width = 3 if selected else 1
            button.setStyleSheet(
                f"QPushButton {{ background-color: {PEN_COLORS[value]};"
                f"border: {border_width}px solid {border};"
                "border-radius: 11px; padding: 0; }"
            )

    def _undo_drawing(self) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            focused.undo()
            return
        self.canvas.undo()

    def _redo_drawing(self) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            focused.redo()
            return
        self.canvas.redo()

    def _reset_view(self) -> None:
        self.canvas.reset_view()

    def _update_history_buttons(self) -> None:
        canvas = getattr(self, "canvas", None)
        if canvas is None:
            return
        self.undo_btn.setEnabled(canvas.can_undo())
        self.redo_btn.setEnabled(canvas.can_redo())

    def _clear_drawings(self) -> None:
        if self._current_index is None:
            return
        current = self.canvas.strokes()
        if current:
            # backup_drafts — архив «всё, что когда-либо было нарисовано».
            # Никогда не перезаписываем его: иначе вторая очистка затрёт
            # первый рисунок, и учитель не увидит, что именно стёрли.
            self.session.note_strokes(self._current_index, current)
        self.canvas.clear_strokes()
        self.session.drawing_data[self._current_index] = []
        self._mark_dirty()

    def _toggle_compact(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        compact = index not in self._compact
        if compact:
            self._compact.add(index)
        else:
            self._compact.discard(index)
        self.canvas.set_compact(compact)
        self._update_zoom_button(compact)

    # ------------------------------------------------------------------ timer
    def _start_timer(self) -> None:
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._tick()

    def _tick(self) -> None:
        elapsed = self.session.elapsed_total()
        self.timer_label.setText(self.session.elapsed_text())
        total = max(1, int(self.session.duration_minutes) * 60)
        remaining = max(0, int(total - elapsed))
        rem_m, rem_s = divmod(remaining, 60)
        self.timer_label.setToolTip(
            f"Прошло: {self.session.elapsed_text()} · Осталось: {rem_m:02d}:{rem_s:02d}"
        )
        if elapsed >= total * 0.85:
            color = Theme.DANGER
        elif elapsed >= total * 0.70:
            color = Theme.WARNING
        else:
            color = Theme.TEXT_PRIMARY
        if color != getattr(self, "_timer_color", None):
            self._timer_color = color
            self.timer_label.setStyleSheet(self._timer_qss(color))

    # -------------------------------------------------------------- autosave
    def _start_autosave(self) -> None:
        """Запускает автосохранение: раз в 45 с и через 6 с после правки.

        Без него ответы и рисунки жили только в памяти до «Сдать работу»:
        закрытие окна или обрыв питания терял всю попытку. Файл пишется на
        локальный диск, общая папка получает его только при «Отложить»
        и при сдаче.
        """
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(self.AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._autosave)
        if self._can_autosave():
            self._autosave_timer.start()

        self._autosave_debounce = QTimer(self)
        self._autosave_debounce.setSingleShot(True)
        self._autosave_debounce.setInterval(self.AUTOSAVE_DEBOUNCE_MS)
        self._autosave_debounce.timeout.connect(self._autosave)

    def _can_autosave(self) -> bool:
        """Тренировка и разбор ничего не пишут в черновики ученика."""
        return not (self.session.no_save or self.session.practice)

    def _mark_dirty(self) -> None:
        """Помечает попытку изменённой и взводит отложенное автосохранение."""
        if self._finished:
            return
        self._dirty = True
        debounce = getattr(self, "_autosave_debounce", None)
        if debounce is not None and self._can_autosave():
            debounce.start()

    def _autosave(self) -> None:
        """Тихо пишет ответы и рисунки в локальное автосохранение ученика (в фоне)."""
        if self._finished or self._closing or not self._dirty:
            return
        if not self._can_autosave():
            return
        if self._autosave_in_flight:
            return

        # Если ученик прямо сейчас ведёт линию пером — не дёргаем холст и диск
        # посреди штриха, а откладываем запись до отпускания пера.
        canvas = getattr(self, "canvas", None)
        if canvas is not None and canvas.is_actively_drawing():
            if not self._autosave_pending:
                self._autosave_pending = True
                QTimer.singleShot(1500, self._autosave_deferred)
            return

        # Не чаще одного раза в AUTOSAVE_MIN_INTERVAL_S: правка каждого поля
        # взводит debounce, и без ограничения запись шла бы пачками.
        elapsed = time.monotonic() - self._last_autosave_at
        remaining = self.AUTOSAVE_MIN_INTERVAL_S - elapsed
        if self._last_autosave_at and remaining > 0:
            if not self._autosave_pending:
                self._autosave_pending = True
                QTimer.singleShot(
                    int(remaining * 1000) + 50, self._autosave_deferred
                )
            return

        self._persist_canvas()
        lost, away = self._focus_stats()
        snapshot = self.session.prepare_autosave_snapshot(
            focus_lost_count=lost,
            focus_away_seconds=away,
            focus_by_task=self._focus_stats_by_task(),
        )
        if snapshot is None:
            return

        student_key, payload, total_spent = snapshot
        self._dirty = False
        self._autosave_in_flight = True
        lock = self._autosave_io_lock
        sig = self._autosave_finished

        def _worker() -> None:
            err_msg = ""
            saved = False
            with lock:
                if not (self._finished or self._closing):
                    try:
                        saved = pending_sessions.save_autosave(
                            student_key, payload
                        )
                    except Exception as ex:  # noqa: BLE001
                        err_msg = str(ex)
            try:
                sig.emit(bool(saved), float(total_spent), err_msg)
            except RuntimeError:
                pass

        threading.Thread(
            target=_worker, name="test-autosave", daemon=True
        ).start()

    def _on_autosave_finished(
        self, saved: bool, total_spent: float, err_msg: str
    ) -> None:
        self._autosave_in_flight = False
        if self._finished or self._closing:
            return
        if err_msg:
            self._dirty = True
            message = log_ui_error(
                "Не удалось автосохранить ответы ученика",
                RuntimeError(err_msg),
                show=True,
            )
            self._notify_save_problem(message)
            return
        if saved:
            self.session.commit_autosave_time(total_spent)
            self._last_autosave_at = time.monotonic()
            self._clear_save_problem()
        else:
            self._dirty = True

    def _autosave_deferred(self) -> None:
        """Повтор автосохранения, отложенный из-за минимального интервала."""
        self._autosave_pending = False
        try:
            self._autosave()
        except RuntimeError:
            # Окно уже закрыто и уничтожено — отложенная запись не нужна.
            pass

    def _stop_autosave(self) -> None:
        self._autosave_pending = False
        for name in ("_autosave_timer", "_autosave_debounce"):
            timer = getattr(self, name, None)
            if timer is not None:
                timer.stop()
        # Дожидаемся окончания текущей фоновой записи, чтобы она не перезаписала
        # или не воскресила файл после сдачи / отложения теста.
        with self._autosave_io_lock:
            pass

    def _notify_save_problem(self, text: str) -> None:
        """Показывает сбой сохранения без модального окна.

        Автосохранение повторяется каждые несколько секунд: окно на каждый
        сбой сделало бы тест невыносимым. Поэтому — баннер в окне теста и
        уведомление главного окна, один раз до устранения проблемы.
        """
        if not text or self._save_problem == text:
            return
        self._save_problem = text
        banner = getattr(self, "save_banner", None)
        if banner is not None:
            banner.setText(text)
            banner.show()
        main = self.window()
        toast = getattr(main, "show_toast", None)
        if callable(toast):
            try:
                toast(text, 8000)
            except Exception:  # noqa: BLE001 — уведомление не главное
                pass

    def _clear_save_problem(self) -> None:
        """Убирает сообщение о сбое сохранения после успешной записи."""
        if not self._save_problem:
            return
        self._save_problem = ""
        banner = getattr(self, "save_banner", None)
        if banner is not None:
            banner.hide()

    # ------------------------------------------------------------------ theory
    def _open_theory(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        # В разминке и тренировке позиция не равна номеру задания: теорию
        # открываем по настоящему номеру, как и путь к материалу.
        task_num = self.session.task_number(index)
        path = self.session.theory_path(index)
        if not path:
            QMessageBox.information(
                self,
                "Теория",
                f"Теоретический материал для задания №{task_num} пока отсутствует.",
            )
            return
        self._theory_presses += 1
        self.session.count_theory_open(index)
        self._mark_dirty()
        dialog = TheoryDialog(path, task_num, self)
        dialog.finished.connect(self._maybe_summon_grinch)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    # ------------------------------------------------------------------ chat
    def _open_chat(self) -> None:
        if not self.session.student_id:
            QMessageBox.showerror("Ошибка", "Не удалось определить ученика")
            return

        if self._chat_win is not None:
            self._chat_win.show()
            self._chat_win.raise_()
            self._chat_win.activateWindow()
            return

        try:
            from app.ui_qt.testing.chat_window import StudentChatWindow

            student_info = [
                self.session.klass,
                self.session.lname,
                self.session.fname,
                self.session.och,
                self.session.variant,
                self.session.test_date,
            ]
            self._chat_win = StudentChatWindow(
                self.session.student_id,
                student_info,
                self.session.filepath,
                parent=self,
            )
            self._chat_win.closed.connect(self._on_chat_closed)
            self._chat_win.show()
            self._chat_win.raise_()
            self._chat_win.activateWindow()
        except Exception as ex:
            log_ui_error("Не удалось открыть окно чата", ex)
            QMessageBox.warning(
                self,
                "Почта",
                "Не удалось открыть окно чата. Попробуйте позже.",
            )
            return
        QTimer.singleShot(700, self._update_badge)

    def _on_chat_closed(self) -> None:
        self._chat_win = None
        self._update_badge()

    def _update_badge(self) -> None:
        try:
            from app.core.messaging import MessageManager

            manager = MessageManager(self.session.db_path)
            unread = manager.get_unread_count(self.session.student_id, for_student=True)
            self.chat_btn.setText(f"Почта ({unread})" if unread else "Почта")
        except Exception as ex:
            log_ui_error("Не удалось обновить счётчик непрочитанных сообщений", ex)

    # ------------------------------------------------------------------ focus
    def _on_app_state_changed(self, state) -> None:
        """Считает уходы из окна теста (Alt+Tab, сворачивание) и их задания."""
        if self._finished or self._closing or self._suppress_focus:
            return
        if state == Qt.ApplicationActive:
            if self._focus_away_since is not None:
                away = time.monotonic() - self._focus_away_since
                self._focus_away_seconds += away
                self._account_focus_away(away)
                self._focus_away_since = None
                # Гринч появляется, когда ученик вернулся, а не пока его нет.
                self._maybe_summon_grinch()
            return
        # Ушёл из окна — отложенный выход Гринча отменяем: после возвращения
        # он снова должен подождать несколько секунд.
        if self._grinch_delay_timer is not None and self._grinch_delay_timer.isActive():
            self._grinch_delay_timer.stop()
        if self._focus_away_since is None:
            self._focus_away_since = time.monotonic()
            self._focus_lost_count += 1
            # Запоминаем задание, в котором ученик ушёл из окна: по возвращении
            # время и счётчик уйдут именно ему, даже если потом он переключится.
            self._focus_task_index = self._current_index
            # Намеренно не пишем в базу на каждый Alt+Tab: на сетевой
            # папке такие случайные записи сталкиваются со сдачей работ.
            # Счётчик попадёт в результат и в итоговую запись журнала.

    def _account_focus_away(self, seconds: float) -> None:
        """Добавляет завершившийся уход в копилку задания, где он случился."""
        index = self._focus_task_index
        self._focus_task_index = None
        if index is None or index < 0:
            return
        task = index + 1
        slot = self._focus_by_task.setdefault(task, {"count": 0, "seconds": 0.0})
        slot["count"] = int(slot.get("count", 0) or 0) + 1
        slot["seconds"] = float(slot.get("seconds", 0.0) or 0.0) + max(0.0, seconds)

    def _focus_stats(self) -> tuple[int, float]:
        away = self._focus_away_seconds
        if self._focus_away_since is not None:
            away += time.monotonic() - self._focus_away_since
        return self._focus_lost_count, max(0.0, away)

    def _focus_stats_by_task(self) -> dict[int, dict]:
        """Уходы по заданиям с учётом ещё не завершённого отсутствия."""
        stats = {
            int(task): {
                "count": int(slot.get("count", 0) or 0),
                "seconds": float(slot.get("seconds", 0.0) or 0.0),
            }
            for task, slot in self._focus_by_task.items()
            if int(slot.get("count", 0) or 0) > 0
            or float(slot.get("seconds", 0.0) or 0.0) > 0
        }
        if self._focus_away_since is not None and self._focus_task_index is not None:
            task = self._focus_task_index + 1
            slot = stats.setdefault(task, {"count": 0, "seconds": 0.0})
            slot["count"] += 1
            slot["seconds"] += max(
                0.0, time.monotonic() - self._focus_away_since
            )
        return stats

    # ------------------------------------------------------------------ grinch
    def _maybe_summon_grinch(self) -> None:
        """Раз за сессию заказывает выход Гринча после «Теории» или уходов."""
        if self._grinch_shown or self._finished or self._closing:
            return
        if self.stack.currentWidget() is not self.test_page:
            return
        delay = getattr(self, "_grinch_delay_timer", None)
        if delay is not None and delay.isActive():
            return
        away = self._focus_lost_count - self._grinch_focus_baseline
        if self._theory_presses < 3 and away < 2:
            return
        if delay is not None:
            # Даём ученику вернуться и осмотреться, прежде чем Гринч выйдет.
            delay.start()
        else:
            self._summon_grinch()

    def _summon_grinch(self) -> None:
        """Прячет «Завершить» и пускает Гринча поверх неё до края окна."""
        if self._grinch_shown or self._finished or self._closing:
            return
        if self.stack.currentWidget() is not self.test_page:
            return
        button = getattr(self, "finish_btn", None)
        central = self.centralWidget()
        if (
            button is None
            or central is None
            or not button.isVisible()
            or not button.isEnabled()
        ):
            return
        # Гринч выходит — все Деды Морозы (ходящий, ползущий, с лестницей)
        # сразу исчезают, чтобы на экране остался только он.
        overlay = getattr(self, "_newyear", None)
        if overlay is not None:
            overlay.dismiss_santa()
        grinch = GrinchThief(
            central,
            text=button.text(),
            base_width=float(button.width()),
            base_height=float(button.height()),
        )
        grinch.setToolTip(
            f"Гринч украл кнопку «{button.text()}». Нажмите на него, чтобы вернуть."
        )
        grinch.clicked.connect(self._restore_finish_button)
        grinch.pushed_off.connect(self._on_grinch_pushed_off)
        # Кнопка остаётся в раскладке, чтобы соседние элементы не прыгали.
        policy = button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        button.setSizePolicy(policy)
        button.hide()
        self._grinch = grinch
        self._position_grinch()
        grinch.show()
        grinch.raise_()
        self._grinch_shown = True

    def _position_grinch(self) -> None:
        """Растягивает Гринча от кнопки до правого края и вверх во весь рост."""
        grinch = self._grinch
        button = getattr(self, "finish_btn", None)
        central = self.centralWidget()
        if grinch is None or button is None or central is None:
            return
        try:
            top_left = button.mapTo(central, button.rect().topLeft())
        except RuntimeError:  # окно уже закрыто
            return
        width = max(button.width(), central.width() - top_left.x())
        desired_h = max(float(button.height()), overlay_height(button.height()))
        bottom = min(
            float(central.height()),
            float(top_left.y()) + button.height() + GRINCH_BOTTOM_OVERHANG,
        )
        top = max(0.0, bottom - desired_h)
        height = max(float(button.height()), bottom - top)
        grinch.setGeometry(
            int(top_left.x()), int(round(top)), int(round(width)), int(round(height))
        )
        if grinch.isVisible():
            grinch.raise_()

    def _on_grinch_pushed_off(self) -> None:
        """Кнопка улетела за экран — запускаем таймер её возвращения."""
        if self._grinch is None or self._finished or self._closing:
            return
        if self._grinch_timer is not None:
            self._grinch_timer.start()

    def _restore_finish_button(self) -> None:
        """Возвращает «Завершить»: по щелчку на Гринче или через 3 секунды."""
        if self._grinch_timer is not None and self._grinch_timer.isActive():
            self._grinch_timer.stop()
        grinch = self._grinch
        self._grinch = None
        button = getattr(self, "finish_btn", None)
        if grinch is not None:
            try:
                grinch.hide()
                grinch.deleteLater()
            except RuntimeError:  # окно уже закрыто
                pass
        if button is not None:
            button.show()
            # Возвращаем обычное поведение скрытия (без резерва места).
            policy = button.sizePolicy()
            policy.setRetainSizeWhenHidden(False)
            button.setSizePolicy(policy)

    # ------------------------------------------------------------------ finish
    def _store_for_later(self) -> bool:
        """Сохраняет попытку в черновики. Возвращает ``False`` при ошибке."""
        self._persist_canvas()
        lost, away = self._focus_stats()
        try:
            self.session.save_for_later(
                focus_lost_count=lost,
                focus_away_seconds=away,
                focus_by_task=self._focus_stats_by_task(),
            )
        except Exception as ex:  # noqa: BLE001 — показываем ученику
            log_ui_error("Не удалось сохранить тест в черновики", ex)
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить тест:\n{ex}"
            )
            return False
        self._dirty = False
        return True

    def request_remote_shutdown(self) -> None:
        """Тихо закрывает тест по команде администратора.

        В отличие от кнопки закрытия, ничего не спрашивает: удалённое
        выключение некому подтверждать. Ответы по возможности уходят в
        черновики, чтобы ученик мог продолжить после запуска.
        """
        if self._finished or self._closing:
            self._closing = True
            self.close()
            return
        if self._can_autosave():
            self._persist_canvas()
            lost, away = self._focus_stats()
            try:
                self.session.save_for_later(
                    focus_lost_count=lost,
                    focus_away_seconds=away,
                    focus_by_task=self._focus_stats_by_task(),
                )
                self._dirty = False
            except Exception as ex:  # noqa: BLE001 — выход важнее сохранения
                log_ui_error(
                    "Не удалось сохранить тест перед удалённым закрытием", ex
                )
        self._closing = True
        self.close()

    def _save_for_later(self) -> None:
        if not self._store_for_later():
            return
        QMessageBox.information(
            self,
            "Тест отложен",
            "Ответы сохранены. Продолжить тест можно на экране «Тестирование».",
        )
        self._closing = True
        self.close()

    def _finish(self) -> None:
        if self._finished:
            return
        if self.session.no_save:
            dialog_title = "Завершение теста"
            question = "Завершить? Результат не будет сохранён."
            yes_text = "Завершить"
        else:
            dialog_title = "Завершение теста"
            question = "Сдать работу? После сдачи изменить ответы будет нельзя."
            yes_text = "Сдать"
        flagged = sorted(self.session.flagged_tasks)
        if flagged:
            nums = ", ".join(
                f"№{self.session.task_number(i)}" for i in flagged
            )
            question += f"\n\n⚑ Отмечены «вернуться позже»: {nums}."
        if not _ask_yes_no(
            self,
            dialog_title,
            question,
            yes_text=yes_text,
            no_text="Вернуться",
        ):
            return

        self._persist_canvas()
        # С этого момента автосохранение не нужно: результат уходит в базу.
        self._stop_autosave()
        self._set_busy(True)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        lost, away = self._focus_stats()
        try:
            result = self.session.finish(
                focus_lost_count=lost,
                focus_away_seconds=away,
                focus_by_task=self._focus_stats_by_task(),
            )
        except Exception as ex:
            log_ui_error("Не удалось сдать работу (записать результат)", ex)
            QApplication.restoreOverrideCursor()
            self._set_busy(False)
            # Сдача не удалась — продолжаем страховать ответы автосохранением.
            if self._can_autosave():
                self._autosave_timer.start()
            if self.session.no_save:
                title_text = "Не удалось завершить тест"
            else:
                title_text = "Не удалось сохранить результат"
            QMessageBox.critical(
                self,
                title_text,
                f"{ex}\n\nОтветы не потеряны: тест можно сдать ещё раз.",
            )
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

        self._result = result
        self._finished = True
        self._timer.stop()
        self.timer_label.setText(result.time_str)
        self.timer_label.setStyleSheet(self._timer_qss(Theme.TEXT_PRIMARY))

        page = ResultPage(
            result,
            self,
            sack_enabled=(
                not bool(getattr(result, "practice", False))
                and not bool(getattr(result, "no_save", False))
                and egg_registry.load_enabled(
                    getattr(_state, "filepath", ""), "grinch"
                )
            ),
        )
        page.back_requested.connect(self._back_to_menu)
        page.review_requested.connect(self._open_review)
        page.retry_mistakes_requested.connect(self._on_retry_mistakes)
        page.egg_found.connect(self._on_sack_egg)
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        self._start_deferred_analytics()

    # ------------------------------------------------------------ пасхалки
    def _award_egg(self, key: str) -> None:
        """Записывает пасхалку ученику текущего теста и показывает подсказку.

        Запись идёт в фоновом потоке: ``settings`` может лежать на сетевой
        папке, а щелчок по пасхалке не должен подвешивать таймер и ответы.
        """
        egg = egg_registry.EGG_BY_KEY.get(key)
        try:
            student_id = int(self.session.student_id or 0)
        except (TypeError, ValueError):
            student_id = 0
        if egg is None or student_id <= 0:
            return
        awarded = getattr(self, "_awarded_eggs", None)
        if awarded is None:
            awarded = set()
            self._awarded_eggs = awarded
        if key in awarded:
            return
        awarded.add(key)
        filepath = getattr(_state, "filepath", "")
        toast = getattr(self, "_egg_toast", None)
        if toast is not None:
            toast.show_message(
                f"Пасхалка найдена: «{egg.title}»",
                "Достижение уже в кабинете «Мой прогресс».",
            )

        def worker() -> None:
            from app.core import db_pool

            try:
                egg_registry.mark_found(filepath, student_id, key)
            finally:
                db_pool.close_thread_resources()

        threading.Thread(
            target=worker, name=f"egg-{key}", daemon=True
        ).start()

    def _on_sack_egg(self) -> None:
        """Ученик заглянул в мешок Гринча на экране результата."""
        self._award_egg("grinch")

    def _on_retry_mistakes(self, wrong_types: list[int]) -> None:
        if not wrong_types:
            return
        payload = {
            "task_types": [int(n) for n in wrong_types if int(n) > 0],
            "student_id": int(self.session.student_id or 0),
            "klass": str(self.session.klass or ""),
            "lname": str(self.session.lname or ""),
            "fname": str(self.session.fname or ""),
            "och": str(self.session.och or ""),
            "level": int(self.session.level or 0),
        }
        self._back_to_menu()
        self.practice_mistakes_requested.emit(payload)

    def _start_deferred_analytics(self) -> None:
        """Пересчёт уровней заданий — в фоне, не задерживая сдачу работы."""
        if not getattr(self.session, "_pending_analytics", None):
            return

        def worker() -> None:
            from app.core import db_pool

            try:
                self.session.run_deferred_analytics()
            finally:
                db_pool.close_thread_resources()

        self._analytics_thread = threading.Thread(
            target=worker,
            name="test-analytics",
            daemon=True,
        )
        self._analytics_thread.start()

    def _set_busy(self, busy: bool) -> None:
        self.finish_btn.setEnabled(not busy)
        self.later_btn.setEnabled(not busy)
        for entry in self.entries:
            entry.setEnabled(not busy)
        for btn in self.task_buttons:
            btn.setEnabled(not busy)
        for name in ("draw_btn", "clear_btn", "zoom_btn", "chat_btn", "theory_btn"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setEnabled(not busy)
        bar = getattr(self, "draft_bar", None)
        if bar is not None:
            bar.setEnabled(not busy)
        if busy:
            self.finish_btn.setText(
                "Подсчёт…" if self.session.no_save else "Сохранение…"
            )
        else:
            self.finish_btn.setText(
                "Завершить" if self.session.no_save else "Сдать работу"
            )

    def _back_to_menu(self) -> None:
        self._closing = True
        self.close()

    def _open_review(self, task_index: int) -> None:
        if self._result is None:
            return
        if self._review_win is not None:
            try:
                self._review_win.close()
            except Exception:
                pass
        self._review_win = DraftReviewWindow(
            test_info=self._result.draft_review_payload(),
            initial_task_idx=task_index,
            parent=self,
        )
        self._review_win.showMaximized()
        self._review_win.raise_()
        self._review_win.activateWindow()

    # ------------------------------------------------------------------ window
    def _ask_close_choice(self) -> str:
        """Что делать с незавершённым тестом: later / exit / cancel.

        Первым идёт безопасный вариант — «Отложить и выйти»: он единственный,
        при котором ответы ученика сохранятся.
        """
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Выход")
        box.setText("Тест не завершён. Что сделать с ответами?")
        box.setStandardButtons(
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel
        )
        yes = box.button(QMessageBox.Yes)
        no = box.button(QMessageBox.No)
        cancel = box.button(QMessageBox.Cancel)
        if yes is not None:
            yes.setText("Отложить и выйти")
        if no is not None:
            no.setText("Выйти без сохранения")
        if cancel is not None:
            cancel.setText("Отмена")
        _fit_message_buttons(box)
        box.setDefaultButton(QMessageBox.Yes)
        box.setEscapeButton(QMessageBox.Cancel)
        answer = box.exec()
        if answer == QMessageBox.Yes:
            return "later"
        if answer == QMessageBox.No:
            return "exit"
        return "cancel"

    def _discard_saved_session(self) -> None:
        """Убирает черновик и автосохранение попытки (выход без сохранения).

        Иначе следующий запуск теста снова нашёл бы автосейв и предложил
        продолжить вариант, от которого ученик отказался.
        """
        try:
            pending_sessions.delete_session_anywhere(
                self.session.filepath, self.session.student_key
            )
        except Exception as ex:  # noqa: BLE001 — выход важнее уборки
            log_ui_error("Не удалось удалить черновик попытки", ex)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._finished and not self._closing:
            if self._can_autosave():
                choice = self._ask_close_choice()
                if choice == "cancel":
                    event.ignore()
                    return
                if choice == "later" and not self._store_for_later():
                    # Сохранить не удалось — окно остаётся открытым.
                    event.ignore()
                    return
                if choice == "exit":
                    # «Выйти без сохранения» — ответы не нужны, значит и
                    # автосохранение с отложенной сессией тоже.
                    self._stop_autosave()
                    self._discard_saved_session()
            elif not _ask_yes_no(
                self,
                "Выход",
                "Завершить тестирование без сохранения?",
                yes_text="Выйти",
                no_text="Продолжить",
            ):
                event.ignore()
                return
            self._closing = True

        self._image_generation += 1
        self._image_request = None
        self._image_cache.close()
        self._stop_autosave()
        self._timer.stop()
        self._persist_canvas()
        if self._grinch_delay_timer is not None:
            self._grinch_delay_timer.stop()
        if self._grinch_timer is not None:
            self._grinch_timer.stop()
        if self._grinch is not None:
            self._grinch.hide()
            self._grinch.deleteLater()
            self._grinch = None
        if self._app is not None:
            try:
                self._app.applicationStateChanged.disconnect(
                    self._on_app_state_changed
                )
            except Exception:
                pass
        if self._review_win is not None:
            try:
                self._review_win.close()
            except Exception:
                pass
            self._review_win = None
        if self._chat_win is not None:
            try:
                self._chat_win.close()
            except Exception:
                pass
            self._chat_win = None
        if self._calc_win is not None:
            try:
                self._calc_win.close()
            except Exception:
                pass
            self._calc_win = None
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit()
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_plant()
        self._sync_newyear()
        self._position_grinch()
        self._update_toolbar_compact()
