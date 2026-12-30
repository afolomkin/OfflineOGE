"""«Решить вместе с классом»: живой пульт урока.

Окно открывается из «Монитора класса» и использует его же прямой канал:
учитель выбирает задание, пишет на общем холсте, а ученики видят доску на
своих экранах. Кнопка «Замри» разворачивает её во весь экран и блокирует
ввод, пока идёт объяснение; «Отпустить» возвращает окно-подсказку.

Показ живёт внутри монитора: когда тот закрывается, ученики получают
команду спрятать доску. Для старых версий ученика пакет неизвестен и просто
игнорируется — они продолжают работать как раньше.
"""

from __future__ import annotations

import os
from functools import partial

from PySide6.QtCore import QRectF, QTimer, Qt
from PySide6.QtGui import QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import lan_monitor
from app.core.action_log import log_action
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import list_tasks
from app.ui_qt.class_board import (
    BoardStage,
    image_payload,
    page_for_image,
    strokes_meta,
    task_number_for_path,
    task_short_name,
)
from app.ui_qt.design.widgets import (
    apply_card,
    fit_window_to_screen,
    make_button,
    remove_window_close_button,
    restyle_button,
)
from app.ui_qt.testing.canvas import PEN_COLORS
from app.ui_qt.theme import Theme

#: Как часто отправлять новые штрихи. Чаще — лишний трафик, реже — перо
#: отстаёт от руки учителя.
SYNC_DELAY_MS = 120

#: Пока идёт показ, хвост штриха отправляем по таймеру: иначе ученики видят
#: линию только после того, как учитель поднял перо.
LIVE_INTERVAL_MS = 140

#: Как часто обновлять счётчик подключённых учеников.
STATUS_INTERVAL_MS = 1500


class ClassBroadcastWindow(QDialog):
    """Доска учителя, которую видят все ученики класса."""

    def __init__(self, server, base_path: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.server = server
        self.base_path = str(
            base_path or getattr(_state, "filepath", "") or ""
        )
        self._closing = False
        self._tasks: list[dict] = []
        self._task_index = -1
        self._current_task: dict = {}
        self._image_path = ""
        self._image_bytes = b""
        self._pixmap = QPixmap()
        self._page = QRectF(0.0, 0.0, 1000.0, 700.0)
        self._image_rect = QRectF()
        self._live = False
        self._frozen = False
        self._last_sent: list[tuple] = []
        self._pen_width = 3.0
        self._pen_index = 0
        self._tool = "pen"

        self.setWindowTitle("Решить вместе с классом — OfflineOGE")
        remove_window_close_button(self)
        self.setMinimumSize(1000, 640)
        self.resize(1420, 900)
        fit_window_to_screen(self, min_size=(900, 580))
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(SYNC_DELAY_MS)
        self._sync_timer.timeout.connect(self._flush_sync)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(STATUS_INTERVAL_MS)
        self._status_timer.timeout.connect(self._refresh_status)

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(LIVE_INTERVAL_MS)
        self._live_timer.timeout.connect(self._flush_live)

        self._build_ui()
        self._load_tasks()

        self.server.student_connected.connect(self._on_student_connected)
        self.server.student_disconnected.connect(self._on_student_disconnected)
        self.server.packet_received.connect(self._on_server_packet)
        self.server.state_changed.connect(self._on_server_state)
        self._status_timer.start()
        self._refresh_status()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(8)
        layout.addWidget(self._build_toolbar())

        stage_card = QFrame()
        apply_card(stage_card, Theme.RADIUS_LG)
        stage_layout = QVBoxLayout(stage_card)
        stage_layout.setContentsMargins(0, 0, 0, 0)
        self.stage = BoardStage(stage_card)
        self.canvas = self.stage.canvas
        self.canvas.set_drawing_enabled(True)
        self.canvas.set_field_style(True)
        self.canvas.set_pen_index(self._pen_index)
        self.canvas.set_pen_width(self._pen_width)
        self.canvas.set_tool(self._tool)
        self.canvas.set_placeholder("Выберите задание")
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        self.canvas.history_changed.connect(self._on_history_changed)
        stage_layout.addWidget(self.stage, 1)
        layout.addWidget(stage_card, 1)

        self.footer_label = QLabel("")
        self.footer_label.setWordWrap(True)
        self.footer_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(self.footer_label)
        root.addWidget(body, 1)
        self.setStyleSheet(
            f"QDialog {{ background-color: {Theme.BG_BASE}; }}"
        )

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("class-broadcast-header")
        bar.setFixedHeight(64)
        bar.setStyleSheet(
            f"QFrame#class-broadcast-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 16, 0)
        layout.setSpacing(10)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(1)
        title = QLabel("Решить вместе с классом")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        titles.addWidget(title)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        titles.addWidget(self.status_label)
        layout.addLayout(titles, 1)

        self.show_btn = make_button("Показать классу", "primary", "fa5s.eye", 36)
        self.show_btn.setToolTip(
            "Показать доску на экранах всех учеников класса"
        )
        self.show_btn.clicked.connect(self._toggle_show)
        layout.addWidget(self.show_btn)

        self.freeze_btn = make_button("Замри", "secondary", "fa5s.snowflake", 36)
        self.freeze_btn.setToolTip(
            "Развернуть доску во весь экран и заблокировать компьютеры учеников, "
            "пока идёт объяснение"
        )
        self.freeze_btn.clicked.connect(self._toggle_freeze)
        layout.addWidget(self.freeze_btn)

        close_btn = make_button("Закрыть", "secondary", "fa5s.times", 36)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return bar

    def _build_toolbar(self) -> QWidget:
        bar = QFrame()
        apply_card(bar, Theme.RADIUS_MD)
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(10, 6, 10, 6)
        outer.setSpacing(4)

        # Задание: выбор, соседние задания и подсказка.
        top = QHBoxLayout()
        top.setSpacing(6)
        task_label = QLabel("Задание:")
        task_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: 700;"
            f"color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        top.addWidget(task_label)

        prev_btn = make_button("", "secondary", "fa5s.arrow-left", 32)
        prev_btn.setFixedWidth(34)
        prev_btn.setToolTip("Предыдущее задание")
        prev_btn.clicked.connect(lambda: self._step_task(-1))
        top.addWidget(prev_btn)

        self.task_combo = QComboBox()
        self.task_combo.setEditable(True)
        self.task_combo.setInsertPolicy(QComboBox.NoInsert)
        self.task_combo.setMinimumWidth(380)
        self.task_combo.setToolTip(
            "Выберите задание (можно напечатать номер или часть имени файла)"
        )
        self.task_combo.currentIndexChanged.connect(self._on_combo_changed)
        self.task_combo.lineEdit().returnPressed.connect(self._on_combo_enter)
        completer = QCompleter(self.task_combo.model(), self.task_combo)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        self.task_combo.setCompleter(completer)
        top.addWidget(self.task_combo, 1)

        next_btn = make_button("", "secondary", "fa5s.arrow-right", 32)
        next_btn.setFixedWidth(34)
        next_btn.setToolTip("Следующее задание")
        next_btn.clicked.connect(lambda: self._step_task(1))
        top.addWidget(next_btn)

        self.task_hint = QLabel("")
        self.task_hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        top.addWidget(self.task_hint)

        top.addWidget(self._separator())
        hint = QLabel("ЛКМ — писать · ПКМ — стирать")
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        top.addWidget(hint)
        outer.addLayout(top)

        # Инструменты рисования.
        tools = QHBoxLayout()
        tools.setSpacing(4)
        self._tool_buttons: list[tuple[QPushButton, str, str]] = []
        for icon, tool, tip in (
            ("fa5s.pen", "pen", "Перо — свободное рисование"),
            ("fa5s.slash", "line", "Линия (Shift — угол 45°)"),
            ("fa5s.square", "rect", "Прямоугольник (Shift — квадрат)"),
            ("fa5s.circle", "ellipse", "Окружность (Shift — круг)"),
            ("fa5s.arrow-right", "arrow", "Стрелка (Shift — угол 45°)"),
            ("fa5s.eraser", "eraser", "Ластик — стирать штрихи"),
        ):
            button = make_button("", "secondary", icon, 32)
            button.setFixedWidth(34)
            button.setToolTip(tip)
            button.clicked.connect(partial(self._set_tool, tool))
            tools.addWidget(button)
            self._tool_buttons.append((button, tool, tip))

        tools.addWidget(self._separator())
        self.undo_btn = make_button("", "secondary", "fa5s.undo", 32)
        self.undo_btn.setFixedWidth(34)
        self.undo_btn.setToolTip("Отменить (Ctrl+Z)")
        self.undo_btn.clicked.connect(self._undo)
        tools.addWidget(self.undo_btn)

        self.redo_btn = make_button("", "secondary", "fa5s.redo", 32)
        self.redo_btn.setFixedWidth(34)
        self.redo_btn.setToolTip("Повторить (Ctrl+Y)")
        self.redo_btn.clicked.connect(self._redo)
        tools.addWidget(self.redo_btn)

        self.clear_btn = make_button("", "secondary", "fa5s.trash", 32)
        self.clear_btn.setFixedWidth(34)
        self.clear_btn.setToolTip("Очистить доску")
        self.clear_btn.clicked.connect(self._clear)
        tools.addWidget(self.clear_btn)

        tools.addWidget(self._separator())
        self.width_buttons: list[tuple[QPushButton, float]] = []
        for width, label, tip in (
            (2.0, "·", "Тонкое перо"),
            (4.0, "•", "Среднее перо"),
            (7.0, "●", "Толстое перо"),
        ):
            button = make_button(label, "secondary", None, 32)
            button.setFixedWidth(30)
            button.setToolTip(tip)
            button.clicked.connect(partial(self._set_pen_width, width))
            tools.addWidget(button)
            self.width_buttons.append((button, width))

        tools.addWidget(self._separator())
        self.color_buttons: list[tuple[QPushButton, int]] = []
        for index, _color in enumerate(PEN_COLORS):
            button = QPushButton()
            button.setFixedSize(22, 22)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip("Цвет пера")
            button.clicked.connect(partial(self._set_pen_color, index))
            tools.addWidget(button)
            self.color_buttons.append((button, index))

        tools.addStretch()
        self.pen_hint = QLabel("")
        self.pen_hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        tools.addWidget(self.pen_hint)
        outer.addLayout(tools)

        self._restyle_tools()
        self._restyle_pen_width()
        self._restyle_pen_color()
        return bar

    @staticmethod
    def _separator() -> QWidget:
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFixedHeight(22)
        line.setStyleSheet(f"color: {Theme.BORDER};")
        return line

    # ------------------------------------------------------------------ data
    def _load_tasks(self) -> None:
        tasks: list[dict] = []
        try:
            tasks = list_tasks(self.base_path)
        except Exception as exc:  # noqa: BLE001 — окно должно открыться и без банка
            print(f"[class-board] не удалось прочитать задания: {exc}")
        tasks.sort(
            key=lambda task: (
                task_number_for_path(task.get("image_path")),
                str(task.get("image_path") or "").casefold(),
            )
        )
        self._tasks = tasks
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        for task in tasks:
            number = task_number_for_path(task.get("image_path"))
            name = task_short_name(task.get("image_path"))
            level = task.get("level")
            prefix = f"№{number}" if number else "№?"
            self.task_combo.addItem(f"{prefix} · {name} · ур. {level}")
        self.task_combo.blockSignals(False)
        if tasks:
            self.task_combo.setCurrentIndex(0)
            self._apply_task(0)
        else:
            self.task_combo.setEnabled(False)
            self.task_hint.setText("В базе нет заданий")
            self.show_btn.setEnabled(False)
        self._refresh_status()

    def _on_combo_changed(self, index: int) -> None:
        if index < 0 or index >= len(self._tasks):
            return
        self._apply_task(index)

    def _on_combo_enter(self) -> None:
        wanted = self.task_combo.currentText().strip().casefold()
        if not wanted:
            return
        for index in range(self.task_combo.count()):
            if wanted in self.task_combo.itemText(index).casefold():
                self.task_combo.setCurrentIndex(index)
                return

    def _step_task(self, delta: int) -> None:
        if not self._tasks:
            return
        index = self.task_combo.currentIndex()
        if index < 0:
            index = 0
        self.task_combo.setCurrentIndex(
            max(0, min(len(self._tasks) - 1, index + int(delta)))
        )

    def _apply_task(self, index: int) -> None:
        if index < 0 or index >= len(self._tasks):
            return
        task = self._tasks[index]
        self._task_index = index
        self._current_task = dict(task)
        relative = str(task.get("image_path") or "")
        path = ""
        try:
            path = TaskStorage(self.base_path).resolve_abs(relative) or ""
        except Exception as exc:  # noqa: BLE001 — битый путь не должен ронять окно
            print(f"[class-board] не удалось найти задание: {exc}")
            path = ""
        if not path and relative and os.path.isfile(relative):
            path = os.path.abspath(relative)

        pixmap = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
        if pixmap.isNull():
            self._image_path = ""
            self._image_bytes = b""
            self._pixmap = QPixmap()
            self._page = QRectF(0.0, 0.0, 1000.0, 700.0)
            self._image_rect = QRectF()
            self.canvas.set_pixmap(None)
            self.canvas.set_page(None)
            self.canvas.set_strokes([], (1000, 700))
            self.canvas.set_placeholder(
                "Изображение задания не найдено.\n"
                "Проверьте папку данных и файл задания."
            )
            self.task_hint.setText("файл не найден")
            self.show_btn.setEnabled(False)
            if self._live:
                # Нельзя оставить у класса старую доску, пока учитель видит
                # другое задание: снимаем показ и блокировку.
                self._stop_show(log=False)
        else:
            self._image_path = path
            self._pixmap = pixmap
            self._page, self._image_rect = page_for_image(pixmap.size())
            self._image_bytes = image_payload(path, pixmap)
            self.canvas.set_placeholder("Изображение задания не найдено")
            self.canvas.set_pixmap(pixmap, compact=False)
            self.canvas.set_page(self._page, self._image_rect)
            self.canvas.set_strokes(
                [], (int(self._page.width()), int(self._page.height()))
            )
            self.canvas.set_pen_index(self._pen_index)
            self.canvas.set_pen_width(self._pen_width)
            self.canvas.set_tool(self._tool)
            self.canvas.reset_view()
            self.stage.set_aspect(self._page.width(), self._page.height())
            self.task_hint.setText(
                f"файл {task_short_name(relative)} · {pixmap.width()}×{pixmap.height()}"
            )
            self.show_btn.setEnabled(True)
        self._last_sent = []
        self._update_buttons()
        if self._live:
            # Смена задания — это новое полное состояние, ученики получают
            # и картинку, и пустую доску.
            self._send_show()
        self._refresh_status()

    # -------------------------------------------------------------- drawing
    def _set_tool(self, tool: str, *_args) -> None:
        allowed = {"pen", "line", "eraser", "rect", "ellipse", "arrow"}
        self._tool = tool if tool in allowed else "pen"
        self.canvas.set_tool(self._tool)
        self._restyle_tools()

    def _restyle_tools(self) -> None:
        for button, tool, _tip in self._tool_buttons:
            restyle_button(button, "primary" if tool == self._tool else "secondary")

    def _set_pen_width(self, width: float) -> None:
        self._pen_width = float(width)
        self.canvas.set_pen_width(self._pen_width)
        self._restyle_pen_width()

    def _restyle_pen_width(self) -> None:
        for button, value in self.width_buttons:
            restyle_button(
                button,
                "primary" if abs(value - self._pen_width) < 0.1 else "secondary",
            )
            button.setStyleSheet(
                button.styleSheet() + "QPushButton { padding: 0; font-size: 15px; }"
            )

    def _set_pen_color(self, index: int) -> None:
        self._pen_index = max(0, min(int(index), len(PEN_COLORS) - 1))
        self.canvas.set_pen_index(self._pen_index)
        self._restyle_pen_color()

    def _restyle_pen_color(self) -> None:
        for button, value in self.color_buttons:
            selected = value == self._pen_index
            border = Theme.TEXT_PRIMARY if selected else Theme.BORDER
            border_width = 3 if selected else 1
            button.setStyleSheet(
                f"QPushButton {{ background-color: {PEN_COLORS[value]};"
                f"border: {border_width}px solid {border};"
                "border-radius: 11px; padding: 0; }"
            )

    def _undo(self) -> None:
        self.canvas.undo()
        self._update_buttons()

    def _redo(self) -> None:
        self.canvas.redo()
        self._update_buttons()

    def _clear(self) -> None:
        self.canvas.clear_strokes()
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.undo_btn.setEnabled(self.canvas.can_undo())
        self.redo_btn.setEnabled(self.canvas.can_redo())
        self.clear_btn.setEnabled(bool(self.canvas.strokes()))

    def _on_strokes_changed(self) -> None:
        self._update_buttons()
        if self._live and not self._closing:
            if not self._sync_timer.isActive():
                self._sync_timer.start()

    def _on_history_changed(self) -> None:
        self._update_buttons()
        if self._live and not self._closing:
            if not self._sync_timer.isActive():
                self._sync_timer.start()

    # ------------------------------------------------------------- broadcast
    def _task_title(self) -> str:
        number = task_number_for_path(self._current_task.get("image_path"))
        return f"Решить вместе · Задание №{number}" if number else "Решить вместе"

    def _show_meta(self) -> dict:
        page = self._page
        rect = self._image_rect
        return {
            "action": "show",
            "task": task_number_for_path(self._current_task.get("image_path")),
            "title": self._task_title(),
            "page": [round(page.width(), 1), round(page.height(), 1)],
            "image_rect": [
                round(rect.x(), 1),
                round(rect.y(), 1),
                round(rect.width(), 1),
                round(rect.height(), 1),
            ],
            "strokes": strokes_meta(self.canvas.strokes()),
            "frozen": bool(self._frozen),
        }

    def _send_show(self) -> None:
        if not self._live or self._closing:
            return
        meta = self._show_meta()
        self.server.broadcast("board", meta, self._image_bytes)
        self._last_sent = list(self.canvas.strokes())
        self._refresh_status()

    def _flush_live(self) -> None:
        """Живой хвост штриха: учитель ведёт перо — ученики видят сразу."""
        if not self._live or self._closing:
            return
        if not self.canvas.is_actively_drawing():
            # Всё, что нарисовано, уже ушло на отпускании пера.
            return
        self._flush_sync()

    def _flush_sync(self) -> None:
        if not self._live or self._closing:
            return
        current = list(self.canvas.strokes())
        last = self._last_sent
        append = (
            len(current) >= len(last)
            and current[: len(last)] == last
            and len(current) > len(last)
        )
        if not append and current == last:
            return
        meta = {
            "action": "update",
            "task": task_number_for_path(self._current_task.get("image_path")),
            "page": [round(self._page.width(), 1), round(self._page.height(), 1)],
            "image_rect": [
                round(self._image_rect.x(), 1),
                round(self._image_rect.y(), 1),
                round(self._image_rect.width(), 1),
                round(self._image_rect.height(), 1),
            ],
            "frozen": bool(self._frozen),
            "append": bool(append),
            "base": len(last),
        }
        if append:
            meta["strokes"] = strokes_meta(current[len(last) :])
        else:
            meta["strokes"] = strokes_meta(current)
        self.server.broadcast("board", meta)
        self._last_sent = current

    def _toggle_show(self) -> None:
        if self._live:
            self._stop_show(log=True)
            return
        if not self._image_bytes:
            QMessageBox.information(
                self,
                "Решить вместе с классом",
                "Сначала выберите задание, у которого есть картинка.",
            )
            return
        self._live = True
        self._frozen = False
        self._last_sent = []
        self._send_show()
        self._live_timer.start()
        log_action(f"Решить вместе с классом: показ начат — {self._task_title()}")
        self._refresh_status()

    def _stop_show(self, *, log: bool = True) -> None:
        if not self._live:
            return
        self._live = False
        self._frozen = False
        self._last_sent = []
        self._live_timer.stop()
        self.server.broadcast("board", {"action": "hide"})
        if log:
            log_action("Решить вместе с классом: показ остановлен")
        self._refresh_status()

    def _toggle_freeze(self) -> None:
        if not self._live:
            return
        self._frozen = not self._frozen
        self.server.broadcast(
            "board", {"action": "freeze", "frozen": bool(self._frozen)}
        )
        log_action(
            "Решить вместе с классом: "
            + ("экраны учеников заблокированы («Замри»)" if self._frozen
               else "блокировка снята")
        )
        self._refresh_status()

    # ---------------------------------------------------------------- status
    def _online_count(self) -> int:
        try:
            return len(self.server.connected_ids())
        except Exception:  # noqa: BLE001 — сервер мог остановиться
            return 0

    def _refresh_status(self) -> None:
        if self._closing:
            return
        running = bool(getattr(self.server, "is_running", False))
        online = self._online_count()
        if not running:
            self.status_label.setText(
                "Канал «Монитора класса» закрыт — показ недоступен"
            )
            self.show_btn.setEnabled(False)
            self.freeze_btn.setEnabled(False)
        else:
            if self._live:
                state = (
                    "Замри: экраны учеников заблокированы"
                    if self._frozen
                    else "Показ идёт"
                )
                self.status_label.setText(
                    f"{state} · учеников на связи: {online}"
                )
            else:
                self.status_label.setText(
                    f"Показ не начат · учеников на связи: {online}"
                )
            self.show_btn.setEnabled(
                bool(self._image_bytes) or self._live
            )
            self.freeze_btn.setEnabled(self._live)

        if self._live:
            restyle_button(self.show_btn, "danger")
            self.show_btn.setText("Скрыть у класса")
            self.show_btn.setToolTip("Убрать доску с экранов учеников")
        else:
            restyle_button(self.show_btn, "primary")
            self.show_btn.setText("Показать классу")
            self.show_btn.setToolTip("Показать доску на экранах всех учеников")
        if self._frozen:
            restyle_button(self.freeze_btn, "danger")
            self.freeze_btn.setText("Отпустить")
            self.freeze_btn.setToolTip(
                "Снять блокировку: ученики снова смогут работать за компьютерами"
            )
        else:
            restyle_button(self.freeze_btn, "secondary")
            self.freeze_btn.setText("Замри")
            self.freeze_btn.setToolTip(
                "Развернуть доску во весь экран и заблокировать компьютеры "
                "учеников, пока идёт объяснение"
            )

        if self._live:
            self.footer_label.setText(
                "Доска видна всем подключённым ученикам. «Замри» — полный экран "
                "и блокировка, «Отпустить» — снова окно, за которым можно работать."
            )
        else:
            self.footer_label.setText(
                "Выберите задание и нажмите «Показать классу». Ученики увидят "
                "доску и ваши записи в реальном времени."
            )

    def _on_student_connected(self, instance_id: str, _meta: dict) -> None:
        if self._closing or not self._live:
            self._refresh_status()
            return
        # Подключившийся во время показа сразу получает актуальную доску.
        self.server.send(str(instance_id), "board", self._show_meta(), self._image_bytes)
        self._refresh_status()

    def _on_student_disconnected(self, _instance_id: str) -> None:
        self._refresh_status()

    def _on_server_packet(
        self, instance_id: str, msg_type: str, _meta: dict, _binary: bytes
    ) -> None:
        """Ученик потерял счёт штрихов и просит полное состояние доски."""
        if msg_type != "board_sync" or not self._live or self._closing:
            return
        self.server.send(
            str(instance_id), "board", self._show_meta(), self._image_bytes
        )

    def _on_server_state(self, _text: str) -> None:
        if self._closing:
            return
        if not getattr(self.server, "is_running", False) and self._live:
            self._live = False
            self._frozen = False
            self._last_sent = []
            self._live_timer.stop()
        self._refresh_status()

    # ---------------------------------------------------------------- events
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Undo):
            self._undo()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.Redo):
            self._redo()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._closing:
            super().closeEvent(event)
            return
        self._closing = True
        self._sync_timer.stop()
        self._status_timer.stop()
        self._live_timer.stop()
        if self._live:
            # Пока сервер монитора ещё жив, успеваем спрятать доску у всех.
            self._stop_show(log=True)
        super().closeEvent(event)


__all__ = ["ClassBroadcastWindow"]
