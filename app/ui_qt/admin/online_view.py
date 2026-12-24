"""Удалённая помощь через интернет: окно учителя (по 6-значному коду).

Позволяет подключиться к домашнему компьютеру ученика через интернет:
* видеть живой экран программы ученика и его пометки на черновике;
* рисовать свои пометки поверх окна ученика (режим «Перо»);
* показывать элементы лазерной указкой без следов (режим «Указка»);
* управлять программой ученика мышью, колесом и клавиатурой (режим «Управление»).
"""

from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QPoint, QPointF, QRect, QTimer, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from app.core import online_assist, presence
from app.core.action_log import log_action
from app.ui_qt.design.widgets import make_button, restyle_button
from app.ui_qt.online_transport import OnlinePeerChannel
from app.ui_qt.theme import Theme
from app.version import APP_VERSION

PEN_COLORS = (
    ("Красный", "#EF4444"),
    ("Синий", "#2563EB"),
    ("Зелёный", "#16A34A"),
    ("Оранжевый", "#F97316"),
)


def _button_name(btn: Qt.MouseButton) -> str:
    if btn == Qt.RightButton:
        return "right"
    if btn == Qt.MiddleButton:
        return "middle"
    return "left"


def _modifiers_mask(mods: Qt.KeyboardModifiers) -> int:
    mask = 0
    if mods & Qt.ShiftModifier:
        mask |= 1
    if mods & Qt.ControlModifier:
        mask |= 2
    if mods & Qt.AltModifier:
        mask |= 4
    return mask


class _OnlineTeacherCanvas(QWidget):
    """Интерактивный холст учителя: кадр ученика + перо / указка / управление."""

    strokes_changed = Signal(bool)
    laser_moved = Signal(object)  # (nx, ny) или None
    remote_mouse = Signal(dict)
    remote_wheel = Signal(dict)
    remote_key = Signal(dict)

    MIN_POINT_STEP_PX = 4
    STROKES_THROTTLE_S = 0.08
    LASER_THROTTLE_S = 0.055
    MOVE_THROTTLE_S = 0.045

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(680, 400)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._mode = "pen"  # pen | laser | control
        self._color = PEN_COLORS[0][1]
        self._image = QImage()
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None

        self._strokes: list[dict] = []
        self._drawing = False
        self._last_point_px: QPoint | None = None
        self._laser_pos: tuple[float, float] | None = None
        self._control_dragging = False

        self._last_strokes_emit = 0.0
        self._last_laser_emit = 0.0
        self._last_move_emit = 0.0
        self._placeholder = (
            "Введите 6-значный код ученика сверху и нажмите «Подключиться»"
        )

    # --------------------------------------------------------------- state API
    def set_mode(self, mode: str) -> None:
        if mode not in ("pen", "laser", "control"):
            return
        if self._mode == "laser" and mode != "laser" and self._laser_pos is not None:
            self._laser_pos = None
            self.laser_moved.emit(None)
        self._mode = mode
        self._drawing = False
        self._control_dragging = False
        if mode == "pen":
            self.setCursor(Qt.CrossCursor)
        elif mode == "laser":
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        self.update()

    def mode(self) -> str:
        return self._mode

    def set_color(self, color: str) -> None:
        self._color = color

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def set_image(self, image: QImage) -> None:
        self._image = image
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        self.update()

    def clear_image(self) -> None:
        self._image = QImage()
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        self.update()

    def clear_strokes(self) -> None:
        self._strokes = []
        self._drawing = False
        self._last_point_px = None
        self.update()
        self.strokes_changed.emit(True)

    def strokes_snapshot(self) -> list[dict]:
        return [
            {
                "color": s.get("color", "#EF4444"),
                "width": s.get("width", 3.2),
                "points": [list(pt) for pt in (s.get("points") or ())],
            }
            for s in self._strokes
        ]

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        super().resizeEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._laser_pos is not None:
            self._laser_pos = None
            self.laser_moved.emit(None)
            self.update()
        super().leaveEvent(event)

    def _image_rect(self) -> QRect:
        if self._image.isNull():
            return QRect()
        size = self._image.size().scaled(self.size(), Qt.KeepAspectRatio)
        x = (self.width() - size.width()) // 2
        y = (self.height() - size.height()) // 2
        return QRect(x, y, size.width(), size.height())

    def _normalized(self, point: QPoint, *, clamp: bool = False) -> tuple[float, float] | None:
        rect = self._image_rect()
        if rect.isEmpty():
            return None
        if not clamp and not rect.contains(point):
            return None
        nx = (point.x() - rect.x()) / max(1, rect.width())
        ny = (point.y() - rect.y()) / max(1, rect.height())
        if clamp:
            nx = max(0.0, min(1.0, nx))
            ny = max(0.0, min(1.0, ny))
        return (round(nx, 4), round(ny, 4))

    def _emit_strokes(self, force: bool = False) -> None:
        now = time.monotonic()
        if force or now - self._last_strokes_emit >= self.STROKES_THROTTLE_S:
            self._last_strokes_emit = now
            self.strokes_changed.emit(force)

    # --------------------------------------------------------------- mouse/key
    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus(Qt.MouseFocusReason)
        pos = event.position().toPoint()

        if self._mode == "control":
            pt = self._normalized(pos)
            if pt is None:
                return
            self._control_dragging = True
            self.remote_mouse.emit(
                {
                    "action": "press",
                    "x": pt[0],
                    "y": pt[1],
                    "btn": _button_name(event.button()),
                    "mods": _modifiers_mask(event.modifiers()),
                }
            )
            return

        if self._mode == "laser":
            pt = self._normalized(pos)
            if pt is not None:
                self._laser_pos = pt
                self.laser_moved.emit(pt)
                self.update()
            return

        # Режим «Перо»
        if event.button() != Qt.LeftButton:
            return
        pt = self._normalized(pos)
        if pt is None:
            return
        self._strokes.append(
            {
                "color": self._color,
                "width": 3.2,
                "points": [[round(pt[0], 3), round(pt[1], 3)]],
            }
        )
        self._drawing = True
        self._last_point_px = pos
        self.update()
        self._emit_strokes(force=True)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._mode != "control":
            super().mouseDoubleClickEvent(event)
            return
        pt = self._normalized(event.position().toPoint())
        if pt is None:
            return
        self._control_dragging = True
        self.remote_mouse.emit(
            {
                "action": "dblclick",
                "x": pt[0],
                "y": pt[1],
                "btn": _button_name(event.button()),
                "mods": _modifiers_mask(event.modifiers()),
            }
        )

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        now = time.monotonic()

        if self._mode == "laser":
            pt = self._normalized(pos)
            self._laser_pos = pt
            self.update()
            if pt is not None and now - self._last_laser_emit >= self.LASER_THROTTLE_S:
                self._last_laser_emit = now
                self.laser_moved.emit(pt)
            elif pt is None:
                self.laser_moved.emit(None)
            return

        if self._mode == "control":
            if not self._control_dragging:
                return
            if now - self._last_move_emit < self.MOVE_THROTTLE_S:
                return
            pt = self._normalized(pos, clamp=True)
            if pt is None:
                return
            self._last_move_emit = now
            self.remote_mouse.emit(
                {
                    "action": "move",
                    "x": pt[0],
                    "y": pt[1],
                    "btn": "left",
                    "mods": _modifiers_mask(event.modifiers()),
                }
            )
            return

        if not self._drawing or not self._strokes:
            return
        if (
            self._last_point_px is not None
            and (pos - self._last_point_px).manhattanLength()
            < self.MIN_POINT_STEP_PX
        ):
            return
        pt = self._normalized(pos)
        if pt is None:
            return
        rounded = [round(pt[0], 3), round(pt[1], 3)]
        pts = self._strokes[-1]["points"]
        if not pts or pts[-1] != rounded:
            pts.append(rounded)
            self._last_point_px = pos
            self.update()
            self._emit_strokes()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()

        if self._mode == "control":
            if not self._control_dragging:
                return
            self._control_dragging = False
            pt = self._normalized(pos, clamp=True)
            if pt is None:
                return
            self.remote_mouse.emit(
                {
                    "action": "release",
                    "x": pt[0],
                    "y": pt[1],
                    "btn": _button_name(event.button()),
                    "mods": _modifiers_mask(event.modifiers()),
                }
            )
            return

        if self._mode != "pen" or event.button() != Qt.LeftButton or not self._drawing:
            return
        pt = self._normalized(pos)
        if pt is not None and self._strokes:
            rounded = [round(pt[0], 3), round(pt[1], 3)]
            pts = self._strokes[-1]["points"]
            if not pts or pts[-1] != rounded:
                pts.append(rounded)
        self._drawing = False
        self._last_point_px = None
        self.update()
        self._emit_strokes(force=True)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._mode != "control":
            super().wheelEvent(event)
            return
        pt = self._normalized(event.position().toPoint())
        if pt is None:
            return
        delta = event.angleDelta()
        self.remote_wheel.emit(
            {
                "x": pt[0],
                "y": pt[1],
                "dx": int(delta.x()),
                "dy": int(delta.y()),
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._mode != "control":
            super().keyPressEvent(event)
            return
        self.remote_key.emit(
            {
                "action": "press",
                "key": int(event.key()),
                "text": event.text(),
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if self._mode != "control":
            super().keyReleaseEvent(event)
            return
        event.accept()

    # ------------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0F172A"))
        rect = self._image_rect()
        if self._image.isNull() or rect.isEmpty():
            painter.setPen(QColor("#CBD5E1"))
            painter.drawText(self.rect(), Qt.AlignCenter, self._placeholder)
            return

        target_size = rect.size()
        if self._scaled_pixmap.isNull() or self._scaled_size != target_size:
            scaled = self._image.scaled(
                target_size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )
            self._scaled_pixmap = QPixmap.fromImage(scaled)
            self._scaled_size = target_size
        painter.drawPixmap(rect.topLeft(), self._scaled_pixmap)

        painter.setRenderHint(QPainter.Antialiasing, True)
        width_scale = max(0.6, rect.width() / 1280.0)
        for stroke in self._strokes:
            points = stroke.get("points") or []
            if not points:
                continue
            color = QColor(str(stroke.get("color") or "#EF4444"))
            pen = QPen(color)
            pen.setWidthF(
                max(1.8, float(stroke.get("width") or 3.2) * width_scale)
            )
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)

            if len(points) == 1:
                px = rect.x() + float(points[0][0]) * rect.width()
                py = rect.y() + float(points[0][1]) * rect.height()
                painter.drawPoint(QPointF(px, py))
                continue

            path = QPainterPath()
            first = True
            for pt in points:
                x = rect.x() + float(pt[0]) * rect.width()
                y = rect.y() + float(pt[1]) * rect.height()
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
            if not first:
                painter.drawPath(path)

        if self._laser_pos is not None:
            lx = rect.x() + self._laser_pos[0] * rect.width()
            ly = rect.y() + self._laser_pos[1] * rect.height()
            radius = max(12.0, 18.0 * width_scale)
            grad = QRadialGradient(QPointF(lx, ly), radius)
            grad.setColorAt(0.0, QColor(239, 68, 68, 240))
            grad.setColorAt(0.4, QColor(239, 68, 68, 160))
            grad.setColorAt(1.0, QColor(239, 68, 68, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(lx, ly), radius, radius)


class OnlineTeacherWindow(QDialog):
    """Окно учителя для удалённой помощи и управления через интернет."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("_oge_online_ignore", True)
        self.setWindowTitle("Онлайн-помощь по коду (через интернет)")
        self.resize(1180, 790)
        self.setMinimumSize(860, 560)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        self._viewer_name = f"{presence.computer_name()} / {presence.current_user()}"
        self._peer_info: dict = {}
        self._peer_allows_control = True
        self._frames_received = 0

        self._channel = OnlinePeerChannel("teacher", self)
        self._channel.state_changed.connect(self._on_state_changed)
        self._channel.peer_connected.connect(self._on_peer_connected)
        self._channel.peer_disconnected.connect(self._on_peer_disconnected)
        self._channel.packet_received.connect(self._on_packet)

        self._strokes_flush_timer = QTimer(self)
        self._strokes_flush_timer.setSingleShot(True)
        self._strokes_flush_timer.setInterval(95)
        self._strokes_flush_timer.timeout.connect(self._flush_strokes)

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        # Строка 1: подключение по 6-значному коду + выбор транспорта
        top = QHBoxLayout()
        top.setSpacing(8)

        code_lbl = QLabel("Код ученика:")
        code_lbl.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: 600;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        top.addWidget(code_lbl)

        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("Например: 482-915")
        self.code_input.setFixedWidth(165)
        self.code_input.setFixedHeight(36)
        self.code_input.setStyleSheet(
            f"QLineEdit {{ font-size: 17px; font-weight: 700; letter-spacing: 2px;"
            f"padding: 4px 10px; background: {Theme.BG_CARD};"
            f"color: {Theme.TEXT_PRIMARY}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_SM}px; }}"
            f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.code_input.returnPressed.connect(self._toggle_connect)
        top.addWidget(self.code_input)

        self.transport_combo = QComboBox()
        self.transport_combo.setFixedHeight(36)
        self.transport_combo.addItem("Через интернет (авто)", "relay")
        self.transport_combo.addItem("Прямой адрес ученика", "direct_client")
        self.transport_combo.addItem("Мой прямой сервер (белый IP)", "direct_server")
        self.transport_combo.currentIndexChanged.connect(self._on_transport_changed)
        top.addWidget(self.transport_combo)

        self.addr_input = QLineEdit()
        self.addr_input.setPlaceholderText("IP:порт (или порт сервера)")
        self.addr_input.setFixedWidth(175)
        self.addr_input.setFixedHeight(36)
        self.addr_input.setVisible(False)
        top.addWidget(self.addr_input)

        self.connect_btn = make_button(
            "Подключиться", "primary", "fa5s.plug", height=36
        )
        self.connect_btn.clicked.connect(self._toggle_connect)
        top.addWidget(self.connect_btn)

        top.addStretch(1)

        close_btn = make_button("Закрыть", "secondary", "fa5s.times", height=36)
        close_btn.clicked.connect(self.close)
        top.addWidget(close_btn)
        layout.addLayout(top)

        # Строка 2: режимы взаимодействия (Перо / Указка / Управление) + цвета
        tools = QHBoxLayout()
        tools.setSpacing(8)

        mode_lbl = QLabel("Режим мыши:")
        mode_lbl.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
        )
        tools.addWidget(mode_lbl)

        self.pen_mode_btn = make_button("Перо (пометки)", "primary", "fa5s.pen", height=34)
        self.pen_mode_btn.clicked.connect(lambda: self._set_mode("pen"))
        tools.addWidget(self.pen_mode_btn)

        self.laser_mode_btn = make_button("Указка", "secondary", "fa5s.bullseye", height=34)
        self.laser_mode_btn.clicked.connect(lambda: self._set_mode("laser"))
        tools.addWidget(self.laser_mode_btn)

        self.ctrl_mode_btn = make_button(
            "Управление программой", "secondary", "fa5s.mouse-pointer", height=34
        )
        self.ctrl_mode_btn.setToolTip(
            "Клики, перетаскивание, прокрутка и ввод с клавиатуры в окне OfflineOGE ученика"
        )
        self.ctrl_mode_btn.clicked.connect(lambda: self._set_mode("control"))
        tools.addWidget(self.ctrl_mode_btn)

        self.color_combo = QComboBox()
        for name, value in PEN_COLORS:
            self.color_combo.addItem(name, value)
        self.color_combo.setFixedWidth(120)
        self.color_combo.setFixedHeight(34)
        self.color_combo.currentIndexChanged.connect(self._on_color_changed)
        tools.addWidget(self.color_combo)

        self.clear_btn = make_button(
            "Очистить пометки", "secondary", "fa5s.eraser", height=34
        )
        self.clear_btn.clicked.connect(self._clear_strokes)
        tools.addWidget(self.clear_btn)

        tools.addStretch(1)
        self.peer_label = QLabel("Ученик не подключён")
        self.peer_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
            f"color: {Theme.TEXT_SECONDARY};"
        )
        tools.addWidget(self.peer_label)
        layout.addLayout(tools)

        # Холст экрана
        self.canvas = _OnlineTeacherCanvas(self)
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        self.canvas.laser_moved.connect(self._on_laser_moved)
        self.canvas.remote_mouse.connect(self._on_remote_mouse)
        self.canvas.remote_wheel.connect(self._on_remote_wheel)
        self.canvas.remote_key.connect(self._on_remote_key)
        layout.addWidget(self.canvas, 1)

        self.status = QLabel(
            "Попросите ученика открыть «Онлайн-помощь» и назвать 6-значный код."
        )
        self.status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        layout.addWidget(self.status)

    # ------------------------------------------------------------ UI callbacks
    def _on_transport_changed(self) -> None:
        mode = str(self.transport_combo.currentData() or "relay")
        self.addr_input.setVisible(mode != "relay")
        if mode == "direct_client":
            self.addr_input.setPlaceholderText("IP:порт ученика")
        elif mode == "direct_server":
            self.addr_input.setPlaceholderText("Порт (пусто = авто)")

    def _set_mode(self, mode: str) -> None:
        self.canvas.set_mode(mode)
        for btn, key in (
            (self.pen_mode_btn, "pen"),
            (self.laser_mode_btn, "laser"),
            (self.ctrl_mode_btn, "control"),
        ):
            restyle_button(btn, "primary" if key == mode else "secondary")
        if mode == "control":
            self.canvas.setFocus(Qt.OtherFocusReason)
            if self._channel.is_paired and not self._peer_allows_control:
                self.status.setText(
                    "Внимание: ученик снял галочку «Разрешить управление» — "
                    "доступны только просмотр, перо и указка."
                )

    def _on_color_changed(self) -> None:
        val = self.color_combo.currentData()
        if val:
            self.canvas.set_color(str(val))

    def _toggle_connect(self) -> None:
        if self._channel.is_running:
            self._channel.stop()
            restyle_button(self.connect_btn, "primary")
            self.connect_btn.setText("Подключиться")
            self.code_input.setEnabled(True)
            self.transport_combo.setEnabled(True)
            self.addr_input.setEnabled(True)
            self.peer_label.setText("Ученик не подключён")
            self.canvas.clear_image()
            self.canvas.set_placeholder("Сеанс остановлен. Введите код для нового подключения.")
            return

        mode = str(self.transport_combo.currentData() or "relay")
        code = online_assist.normalize_code(self.code_input.text())
        if not code:
            if mode == "direct_server":
                code = online_assist.generate_code()
                self.code_input.setText(online_assist.format_code(code))
            else:
                QMessageBox.warning(
                    self,
                    "Код сессии",
                    "Введите 6 цифр кода, который показан на экране ученика.",
                )
                self.code_input.setFocus()
                return

        self.code_input.setText(online_assist.format_code(code))
        info = {"viewer": self._viewer_name, "version": APP_VERSION}
        self._frames_received = 0
        self.canvas.clear_image()
        self.canvas.set_placeholder("Подключение к ученику…")

        if mode == "direct_client":
            host = self.addr_input.text().strip()
            if not host:
                QMessageBox.warning(
                    self, "Адрес", "Укажите IP:порт для прямого подключения."
                )
                return
            self._channel.start_direct_client(code, host, info)
        elif mode == "direct_server":
            raw_port = self.addr_input.text().strip()
            port = int(raw_port) if raw_port.isdigit() else 0
            opened = self._channel.start_direct_server(code, port, info)
            if not opened:
                return
        else:
            self._channel.start_relay(code, info)

        restyle_button(self.connect_btn, "danger")
        self.connect_btn.setText("Отключиться")
        self.code_input.setEnabled(False)
        self.transport_combo.setEnabled(False)
        self.addr_input.setEnabled(False)
        log_action(f"Онлайн-помощь: запрос подключения по коду {online_assist.format_code(code)}")

    # ---------------------------------------------------------- channel events
    def _on_state_changed(self, state: str, text: str) -> None:
        self.status.setText(text)
        if state in ("waiting", "connecting") and self._frames_received == 0:
            self.canvas.set_placeholder(text)

    def _on_peer_connected(self, meta: dict) -> None:
        self._apply_peer_meta(meta)
        # Начинаем сеанс с чистого слоя пометок и сразу запрашиваем кадр.
        self._channel.send_packet("strokes", {"strokes": self.canvas.strokes_snapshot()})
        self._channel.send_packet("request_frame", {})

    def _on_peer_disconnected(self) -> None:
        self.peer_label.setText("Связь с учеником прервана — ожидание…")

    def _apply_peer_meta(self, meta: dict) -> None:
        if not isinstance(meta, dict):
            return
        self._peer_info.update(meta)
        if "allow_control" in meta:
            self._peer_allows_control = bool(meta.get("allow_control"))
        parts = [
            str(self._peer_info.get("student") or "").strip(),
            str(self._peer_info.get("computer") or "").strip(),
            str(self._peer_info.get("user") or "").strip(),
        ]
        label = " • ".join(p for p in parts if p) or "Ученик онлайн"
        ctrl = "управление разрешено" if self._peer_allows_control else "только просмотр и пометки"
        self.peer_label.setText(f"{label} ({ctrl})")

    def _on_packet(self, msg_type: str, meta: dict, binary: bytes) -> None:
        if msg_type == "meta":
            self._apply_peer_meta(meta)
            return
        if msg_type != "frame" or not binary:
            return
        if "allow_control" in meta:
            prev = self._peer_allows_control
            self._peer_allows_control = bool(meta.get("allow_control"))
            if prev != self._peer_allows_control:
                self._apply_peer_meta({})

        image = QImage.fromData(binary)
        if image.isNull():
            return
        self._frames_received += 1
        self.canvas.set_image(image)
        stamp = datetime.now().strftime("%H:%M:%S")
        kb = max(1, len(binary) // 1024)
        mode_names = {
            "pen": "Перо",
            "laser": "Указка",
            "control": "Управление",
        }
        via = self._channel.active_relay_name
        via_txt = f" • Канал: {via}" if via else ""
        self.status.setText(
            f"Кадр #{self._frames_received} ({stamp}, {kb} КБ){via_txt} • "
            f"Режим: {mode_names.get(self.canvas.mode(), 'Перо')}"
        )

    # ---------------------------------------------------- outgoing interaction
    def _on_strokes_changed(self, force: bool) -> None:
        if not self._channel.is_paired:
            return
        if force:
            self._strokes_flush_timer.stop()
            self._flush_strokes()
        elif not self._strokes_flush_timer.isActive():
            self._strokes_flush_timer.start()

    def _flush_strokes(self) -> None:
        if self._channel.is_paired:
            self._channel.send_packet(
                "strokes", {"strokes": self.canvas.strokes_snapshot()}
            )

    def _clear_strokes(self) -> None:
        self.canvas.clear_strokes()

    def _on_laser_moved(self, point) -> None:
        if not self._channel.is_paired:
            return
        self._channel.send_packet(
            "laser", {"point": list(point) if point is not None else None}
        )

    def _on_remote_mouse(self, payload: dict) -> None:
        if not self._channel.is_paired:
            return
        if not self._peer_allows_control:
            self.status.setText(
                "Ученик отключил удалённое управление — переключитесь на «Перо» или «Указку»."
            )
            return
        self._channel.send_packet("mouse", payload)

    def _on_remote_wheel(self, payload: dict) -> None:
        if self._channel.is_paired and self._peer_allows_control:
            self._channel.send_packet("wheel", payload)

    def _on_remote_key(self, payload: dict) -> None:
        if self._channel.is_paired and self._peer_allows_control:
            self._channel.send_packet("key", payload)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        # Не даём клавише Esc или Enter случайно закрыть окно во время сеанса.
        if self._channel.is_running and event.key() in (
            Qt.Key_Escape,
            Qt.Key_Return,
            Qt.Key_Enter,
        ):
            if self.canvas.mode() == "control" and self._channel.is_paired:
                self.canvas.keyPressEvent(event)
                return
            if event.key() == Qt.Key_Escape:
                event.ignore()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._strokes_flush_timer.stop()
        if self._channel.is_running:
            self._channel.stop()
            log_action("Онлайн-помощь: окно учителя закрыто")
        super().closeEvent(event)


__all__ = ["OnlineTeacherWindow"]
