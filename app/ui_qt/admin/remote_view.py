"""Удалённый просмотр экрана: сторона администратора.

Окно показывает уменьшенный кадр выбранного компьютера (не чаще одного
раза в секунду) и позволяет рисовать поверх него. Рисунок передаётся
ученику и появляется у него прямо над окном теста.
"""

from __future__ import annotations

import atexit
import os
import time
from datetime import datetime

from PySide6.QtCore import QObject, QPoint, QRect, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from app.core import computer_names, presence, remote_assist
from app.core.action_log import log_action
from app.ui_qt.design.widgets import make_button
from app.ui_qt.theme import Theme

PEN_COLORS = (
    ("Красный", "#EF4444"),
    ("Синий", "#2563EB"),
    ("Зелёный", "#16A34A"),
    ("Оранжевый", "#F97316"),
)


def _version_parts(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in str(value or "").replace(",", ".").split("."):
        try:
            parts.append(int(chunk.strip()))
        except ValueError:
            break
    return tuple(parts)


def _supports_shutdown(entry: presence.PresenceEntry) -> bool:
    """Умеет ли сборка ученика читать команду удалённого закрытия."""
    return _version_parts(entry.version) >= _version_parts(
        remote_assist.COMMAND_MIN_VERSION
    )


_DETACHED_VIEWER_THREADS: list[tuple[QThread, QObject]] = []


def _terminate_detached_viewers() -> None:
    for thread, _worker in _DETACHED_VIEWER_THREADS:
        try:
            if thread.isRunning():
                thread.terminate()
                thread.wait(300)
        except RuntimeError:
            pass
    _DETACHED_VIEWER_THREADS.clear()


atexit.register(_terminate_detached_viewers)


class _RemoteCanvas(QWidget):
    """Кадр экрана ученика с рисунком администратора поверх."""

    strokes_changed = Signal(bool)
    MIN_POINT_STEP_PX = 4
    EMIT_THROTTLE_S = 0.25

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)
        self._image = QImage()
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        self._strokes: list[dict] = []
        self._drawing = False
        self._last_point_px: QPoint | None = None
        self._color = PEN_COLORS[0][1]
        self._last_emit = 0.0

    def set_image(self, image: QImage) -> None:
        self._image = image
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        self.update()

    def set_color(self, color: str) -> None:
        self._color = color

    def clear_strokes(self) -> None:
        self._strokes = []
        self._drawing = False
        self._last_point_px = None
        self.update()
        self.strokes_changed.emit(True)

    def strokes_snapshot(self) -> list[dict]:
        """Независимая копия штрихов для передачи в фоновый поток."""
        return [
            {
                "color": s.get("color", "#EF4444"),
                "width": s.get("width", 3.0),
                "points": [list(pt) for pt in (s.get("points") or ())],
            }
            for s in self._strokes
        ]

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        super().resizeEvent(event)

    def _image_rect(self) -> QRect:
        if self._image.isNull():
            return QRect()
        size = self._image.size().scaled(self.size(), Qt.KeepAspectRatio)
        x = (self.width() - size.width()) // 2
        y = (self.height() - size.height()) // 2
        return QRect(x, y, size.width(), size.height())

    def _normalized(self, point: QPoint) -> tuple[float, float] | None:
        rect = self._image_rect()
        if rect.isEmpty() or not rect.contains(point):
            return None
        return (
            round((point.x() - rect.x()) / max(1, rect.width()), 3),
            round((point.y() - rect.y()) / max(1, rect.height()), 3),
        )

    def _emit_changed(self, force: bool = False) -> None:
        now = time.monotonic()
        if force or now - self._last_emit >= self.EMIT_THROTTLE_S:
            self._last_emit = now
            # force передаём дальше: последний штрих нельзя терять из-за
            # ограничения частоты записи на общую папку.
            self.strokes_changed.emit(force)

    # --------------------------------------------------------------- mouse
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position().toPoint()
        point = self._normalized(pos)
        if point is None:
            return
        self._strokes.append(
            {
                "color": self._color,
                "width": 3.0,
                "points": [[point[0], point[1]]],
            }
        )
        self._drawing = True
        self._last_point_px = pos
        self.update()
        self._emit_changed(force=True)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._drawing or not self._strokes:
            return
        pos = event.position().toPoint()
        if (
            self._last_point_px is not None
            and (pos - self._last_point_px).manhattanLength()
            < self.MIN_POINT_STEP_PX
        ):
            return
        point = self._normalized(pos)
        if point is None:
            return
        pts = self._strokes[-1]["points"]
        if not pts or pts[-1][0] != point[0] or pts[-1][1] != point[1]:
            pts.append([point[0], point[1]])
            self._last_point_px = pos
            self.update()
            self._emit_changed()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton or not self._drawing:
            return
        pos = event.position().toPoint()
        point = self._normalized(pos)
        if point is not None and self._strokes:
            pts = self._strokes[-1]["points"]
            if not pts or pts[-1][0] != point[0] or pts[-1][1] != point[1]:
                pts.append([point[0], point[1]])
        self._drawing = False
        self._last_point_px = None
        self.update()
        self._emit_changed(force=True)

    # --------------------------------------------------------------- paint
    @staticmethod
    def _draw_strokes(painter: QPainter, strokes: list[dict], rect: QRect) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)
        width_scale = max(0.6, rect.width() / 1280.0)
        for stroke in strokes:
            if not isinstance(stroke, dict):
                continue
            points = stroke.get("points") or []
            if len(points) < 2:
                continue
            color = QColor(str(stroke.get("color") or "#EF4444"))
            if not color.isValid():
                color = QColor("#EF4444")
            pen = QPen(color)
            try:
                pen.setWidthF(
                    max(1.5, float(stroke.get("width") or 3.0) * width_scale)
                )
            except (TypeError, ValueError):
                pen.setWidthF(3.0)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)

            path = QPainterPath()
            first = True
            for point in points:
                try:
                    x = rect.x() + float(point[0]) * rect.width()
                    y = rect.y() + float(point[1]) * rect.height()
                except (TypeError, ValueError, IndexError):
                    continue
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
            if not first:
                painter.drawPath(path)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0F172A"))
        rect = self._image_rect()
        if self._image.isNull() or rect.isEmpty():
            painter.setPen(QColor("#CBD5E1"))
            painter.drawText(
                self.rect(),
                Qt.AlignCenter,
                "Ожидание кадра с компьютера ученика…",
            )
            return
        target_size = rect.size()
        if self._scaled_pixmap.isNull() or self._scaled_size != target_size:
            scaled = self._image.scaled(
                target_size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )
            self._scaled_pixmap = QPixmap.fromImage(scaled)
            self._scaled_size = target_size
        painter.drawPixmap(rect.topLeft(), self._scaled_pixmap)
        self._draw_strokes(painter, self._strokes, rect)


class _ViewerWorker(QObject):
    """Файловый обмен окна наблюдения в отдельном потоке."""

    frame_polled = Signal(object)
    strokes_written = Signal()
    command_written = Signal(bool)

    @Slot(str, str, str)
    def write_session(self, base_path: str, instance_id: str, viewer: str) -> None:
        try:
            remote_assist.write_session(base_path, instance_id, viewer=viewer)
        except Exception:  # noqa: BLE001 — сеть не должна ронять воркер
            pass

    @Slot(str, str, float, bool)
    def poll_frame(
        self,
        base_path: str,
        instance_id: str,
        last_mtime: float,
        need_diag: bool,
    ) -> None:
        path = remote_assist.frame_path(base_path, instance_id)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            diag = (
                self._collect_diag(base_path, instance_id) if need_diag else None
            )
            self.frame_polled.emit({"status": "missing", "diag": diag})
            return
        if mtime == last_mtime:
            self.frame_polled.emit({"status": "unchanged"})
            return

        # Читаем кадр байтами и декодируем из памяти: файл на общей папке
        # не остаётся открытым, пока идёт разбор картинки.
        image = QImage()
        try:
            with open(path, "rb") as stream:
                image = QImage.fromData(stream.read())
        except OSError:
            image = QImage()
        self.frame_polled.emit(
            {"status": "frame", "mtime": mtime, "image": image}
        )

    @staticmethod
    def _collect_diag(base_path: str, instance_id: str) -> dict:
        client = remote_assist.read_client(base_path, instance_id)
        if client:
            return {"kind": "client", "data": client}
        ack = remote_assist.read_ack(base_path, instance_id)
        if ack:
            return {"kind": "ack", "data": ack}
        state = ""
        try:
            for item in presence.read_entries(base_path, include_stale=True):
                if item.instance_id == instance_id:
                    state = item.remote_state
                    break
        except Exception:  # noqa: BLE001 — диагностика не должна мешать просмотру
            state = ""
        return {"kind": "presence", "state": state}

    @Slot(str, str, object)
    def write_strokes(
        self, base_path: str, instance_id: str, strokes: list[dict]
    ) -> None:
        try:
            remote_assist.write_strokes(base_path, instance_id, strokes)
        except Exception:  # noqa: BLE001
            pass
        self.strokes_written.emit()

    @Slot(str, str, str, str)
    def write_command(
        self, base_path: str, instance_id: str, command: str, viewer: str
    ) -> None:
        try:
            ok = remote_assist.write_command(
                base_path, instance_id, command, viewer=viewer
            )
        except Exception:  # noqa: BLE001
            ok = False
        self.command_written.emit(bool(ok))

    @Slot(str, str)
    def finish(self, base_path: str, instance_id: str) -> None:
        try:
            remote_assist.stop_session(
                base_path, instance_id, remove_files=True
            )
        except Exception:  # noqa: BLE001
            pass
        QThread.currentThread().quit()


class RemoteViewWindow(QDialog):
    """Окно наблюдения за одним компьютером."""

    FRAME_MS = 600
    SESSION_REFRESH_MS = 5000
    STROKES_THROTTLE_S = 0.25

    _session_now = Signal(str, str, str)
    _poll_frame_now = Signal(str, str, float, bool)
    _strokes_now = Signal(str, str, object)
    _command_now = Signal(str, str, str, str)
    _finish_now = Signal(str, str)

    def __init__(
        self,
        entry: presence.PresenceEntry,
        base_path: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry = entry
        self.base_path = base_path
        self.instance_id = entry.instance_id
        self.display_name = (
            computer_names.display_name(base_path, entry.computer_name)
            or entry.computer_name
            or "компьютер"
        )
        self._viewer_name = f"{presence.computer_name()} / {presence.current_user()}"
        self._last_frame_mtime = 0.0
        self._last_session_write = 0.0
        self._last_strokes_write = 0.0
        self._opened_at = time.monotonic()
        self._last_frame_at: float | None = None
        self._frame_pending = False
        self._strokes_pending = False
        self._strokes_dirty = False
        self._closing = False

        self._thread: QThread | None = QThread()
        self._thread.setObjectName("remote-viewer")
        self._worker: _ViewerWorker | None = _ViewerWorker()
        self._worker.moveToThread(self._thread)
        self._session_now.connect(self._worker.write_session, Qt.QueuedConnection)
        self._poll_frame_now.connect(self._worker.poll_frame, Qt.QueuedConnection)
        self._strokes_now.connect(self._worker.write_strokes, Qt.QueuedConnection)
        self._command_now.connect(self._worker.write_command, Qt.QueuedConnection)
        self._finish_now.connect(self._worker.finish, Qt.QueuedConnection)
        self._worker.frame_polled.connect(self._on_frame_polled)
        self._worker.strokes_written.connect(self._on_strokes_written)
        self._worker.command_written.connect(self._on_command_written)
        self._thread.start()

        self.setWindowTitle(
            f"Экран: {self.display_name} — "
            f"{entry.student or entry.username or 'ученик не выбран'}"
        )
        self.resize(1120, 760)
        self.setMinimumSize(760, 520)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(10)
        info = QVBoxLayout()
        info.setSpacing(2)
        title = QLabel(f"Экран компьютера {self.display_name}")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        info.addWidget(title)
        details = " • ".join(
            part
            for part in (
                entry.username or "",
                entry.student or "",
                entry.section or "",
                f"версия {entry.version}" if entry.version else "",
            )
            if part
        )
        subtitle = QLabel(details or "Кадр обновляется примерно раз в секунду")
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        info.addWidget(subtitle)
        header.addLayout(info, 1)

        self.color_combo = QComboBox()
        for name, value in PEN_COLORS:
            self.color_combo.addItem(name, value)
        self.color_combo.setFixedWidth(120)
        self.color_combo.currentIndexChanged.connect(self._on_color_changed)
        header.addWidget(self.color_combo)

        clear_btn = make_button("Очистить рисунок", "secondary", "fa5s.eraser")
        clear_btn.clicked.connect(self._clear_strokes)
        header.addWidget(clear_btn)

        self.shutdown_btn = make_button(
            "Закрыть программу", "danger", "fa5s.power-off"
        )
        self.shutdown_btn.clicked.connect(self._request_shutdown)
        self.shutdown_btn.setToolTip(
            "Завершить OfflineOGE на компьютере ученика, не выключая компьютер. "
            f"Нужна версия {remote_assist.COMMAND_MIN_VERSION} и новее."
        )
        header.addWidget(self.shutdown_btn)

        close_btn = make_button("Закрыть", "secondary", "fa5s.times")
        close_btn.clicked.connect(self.close)
        header.addWidget(close_btn)
        layout.addLayout(header)

        self.canvas = _RemoteCanvas(self)
        self.canvas.strokes_changed.connect(self._write_strokes)
        layout.addWidget(self.canvas, 1)

        self.status = QLabel("Подключаюсь к компьютеру…")
        self.status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        layout.addWidget(self.status)

        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(self.FRAME_MS)
        self._frame_timer.timeout.connect(self._refresh_frame)
        self._frame_timer.start()

        self._strokes_timer = QTimer(self)
        self._strokes_timer.setSingleShot(True)
        self._strokes_timer.setInterval(260)
        self._strokes_timer.timeout.connect(self._flush_strokes)

        self._write_session(force=True)
        # Новое подключение начинается с чистого листа: рисунок прошлого
        # сеанса не должен висеть у ученика.
        self._write_strokes(force=True)
        log_action(
            f"Начат просмотр экрана: {self.display_name} "
            f"({entry.username or 'пользователь не определён'}), "
            f"ученик: {entry.student or 'не выбран'}"
        )
        self._refresh_frame()

    # ------------------------------------------------------------- session
    def _write_session(self, force: bool = False) -> None:
        if self._closing or self._worker is None:
            return
        now = time.monotonic()
        if (
            not force
            and now - self._last_session_write < self.SESSION_REFRESH_MS / 1000
        ):
            return
        self._last_session_write = now
        self._session_now.emit(
            self.base_path,
            self.instance_id,
            self._viewer_name,
        )

    # -------------------------------------------------------------- frames
    def _refresh_frame(self) -> None:
        if self._closing or self._worker is None:
            return
        self._write_session()
        if self._frame_pending:
            return
        since = self._last_frame_at or self._opened_at
        need_diag = (time.monotonic() - since) >= 6
        self._frame_pending = True
        self._poll_frame_now.emit(
            self.base_path,
            self.instance_id,
            self._last_frame_mtime,
            need_diag,
        )

    def _on_frame_polled(self, payload) -> None:
        self._frame_pending = False
        if self._closing or not isinstance(payload, dict):
            return
        status = payload.get("status")
        if status == "missing":
            self._show_waiting(payload.get("diag"))
            return
        if status == "unchanged":
            self._check_freshness()
            return
        if status != "frame":
            return

        mtime = float(payload.get("mtime") or 0.0)
        self._last_frame_mtime = mtime
        image = payload.get("image")
        if not isinstance(image, QImage) or image.isNull():
            self.status.setText("Не удалось прочитать кадр с компьютера ученика.")
            return

        self._last_frame_at = time.monotonic()
        self.canvas.set_image(image)
        try:
            stamp = datetime.fromtimestamp(mtime).strftime("%H:%M:%S")
        except (OSError, ValueError):
            stamp = "—"
        version = self.entry.version or "не определена"
        self.status.setText(
            f"Последний кадр: {stamp} • версия {version} • "
            "рисунок виден ученику поверх окна теста"
        )

    def _show_waiting(self, diag: dict | None = None) -> None:
        """Кадров ещё нет: подсказываем, что проверить."""
        since = self._last_frame_at or self._opened_at
        waited = max(0, int(time.monotonic() - since))
        if self._last_frame_at is None and waited < 6:
            self.status.setText("Подключаюсь к компьютеру…")
            return
        kind = diag.get("kind") if isinstance(diag, dict) else ""
        if kind == "client":
            client = diag.get("data") or {}
            seen = bool(client.get("session_seen"))
            try:
                frames = int(client.get("frames") or 0)
            except (TypeError, ValueError):
                frames = 0
            error = str(client.get("error") or "").strip()
            hint = str(client.get("hint") or "").strip()
            path = str(client.get("base_path") or "").strip() or "не определена"
            version = str(client.get("version") or "не определена")
            if not seen:
                self.status.setText(
                    f"Программа ученика работает (версия {version}), но запрос не "
                    f"видит ({waited} с): {hint}. Её папка данных: {path}."
                )
            elif frames == 0:
                self.status.setText(
                    f"Запрос ученик получил (версия {version}), но ни один кадр не "
                    f"ушёл ({waited} с): {error or 'причина неизвестна'}. "
                    f"Папка данных: {path}."
                )
            else:
                self.status.setText(
                    f"Запрос ученик получил (версия {version}), кадров: {frames}, "
                    f"но новые не приходят ({waited} с). {error}".strip()
                )
            return
        if kind == "ack":
            ack = diag.get("data") or {}
            version = str(ack.get("version") or "не определена")
            self.status.setText(
                f"Компьютер получил запрос (версия {version}), но кадры не "
                f"приходят ({waited} с). Возможно, окно программы свёрнуто "
                "или на компьютере нет прав на запись в общую папку."
            )
            return
        version = self.entry.version or "не определена"
        state = str(diag.get("state") or "") if kind == "presence" else ""
        if state:
            self.status.setText(
                f"Кадры не приходят ({waited} с). Состояние программы ученика: "
                f"{state}. Версия: {version}."
            )
            return
        self.status.setText(
            f"Кадры не приходят ({waited} с). Версия на компьютере: {version}. "
            f"Проверьте, что там запущена версия {remote_assist.MIN_CLIENT_VERSION} или новее "
            "и компьютер видит общую папку данных."
        )

    def _check_freshness(self) -> None:
        """Новый кадр не появился: предупреждаем, если связь пропала."""
        if self._last_frame_at is None:
            self._show_waiting()
            return
        age = int(time.monotonic() - self._last_frame_at)
        if age > 8:
            self.status.setText(
                f"Кадры перестали приходить ({age} с назад). Возможно, ученик "
                "закрыл программу или пропала связь с папкой данных."
            )

    # -------------------------------------------------------------- strokes
    def _on_color_changed(self) -> None:
        color = self.color_combo.currentData()
        if color:
            self.canvas.set_color(str(color))

    def _write_strokes(self, force: bool = False) -> None:
        if self._closing or self._worker is None:
            return
        if self._strokes_pending:
            # Воркер ещё пишет предыдущий файл: отметим, что нужно дослать
            # актуальный снимок сразу после завершения записи.
            self._strokes_dirty = True
            return
        now = time.monotonic()
        if not force and now - self._last_strokes_write < self.STROKES_THROTTLE_S:
            # Запись отложена, но не потеряна: последний штрих дошлём таймером,
            # иначе ученик видит начало линии без конца.
            if not self._strokes_timer.isActive():
                self._strokes_timer.start()
            return
        self._strokes_timer.stop()
        self._last_strokes_write = now
        self._strokes_pending = True
        self._strokes_dirty = False
        self._strokes_now.emit(
            self.base_path, self.instance_id, self.canvas.strokes_snapshot()
        )

    def _on_strokes_written(self) -> None:
        self._strokes_pending = False
        if self._closing:
            return
        if self._strokes_dirty:
            self._strokes_dirty = False
            self._write_strokes(force=True)

    def _flush_strokes(self) -> None:
        self._write_strokes(force=True)

    def _clear_strokes(self) -> None:
        self.canvas._strokes = []
        self.canvas._last_point_px = None
        self.canvas.update()
        self._last_strokes_write = 0.0
        self._write_strokes(force=True)

    # ------------------------------------------------------------- команды
    def _request_shutdown(self) -> None:
        """Просит программу ученика закрыться, не выключая компьютер."""
        if not _supports_shutdown(self.entry):
            shown = self.entry.version or "не определена"
            QMessageBox.warning(
                self,
                "Закрытие программы",
                f"На компьютере {self.display_name} версия {shown}, а для "
                f"удалённого закрытия нужна {remote_assist.COMMAND_MIN_VERSION} "
                "или новее. Обновите программу на этом компьютере.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Закрытие программы",
            f"Закрыть OfflineOGE на компьютере {self.display_name}?\n\n"
            "Компьютер выключать не нужно — завершится только программа. "
            "Активный тест по возможности сохранится в черновики.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        if self._worker is None:
            return
        self.shutdown_btn.setEnabled(False)
        self._command_now.emit(
            self.base_path,
            self.instance_id,
            remote_assist.COMMAND_QUIT,
            self._viewer_name,
        )

    def _on_command_written(self, ok: bool) -> None:
        if self._closing:
            return
        self.shutdown_btn.setEnabled(True)
        if not ok:
            QMessageBox.warning(
                self,
                "Команда не отправлена",
                "Не удалось записать команду в общую папку данных. "
                "Проверьте доступ к папке и повторите.",
            )
            return
        self.status.setText(
            "Команда «закрыть программу» отправлена. Ждём, пока компьютер "
            "ученика её выполнит…"
        )
        log_action(
            f"Отправлена команда закрыть программу: {self.display_name} "
            f"({self.entry.username or 'пользователь не определён'}), "
            f"ученик: {self.entry.student or 'не выбран'}"
        )

    # ---------------------------------------------------------------- close
    def closeEvent(self, event) -> None:  # noqa: N802
        self._closing = True
        self._frame_timer.stop()
        self._strokes_timer.stop()
        if self._worker is not None:
            self._finish_now.emit(self.base_path, self.instance_id)
        self._quit_worker()
        log_action(
            f"Завершён просмотр экрана: {self.display_name} "
            f"({self.entry.username or 'пользователь не определён'})"
        )
        super().closeEvent(event)

    def _quit_worker(self) -> None:
        thread = self._thread
        if thread is None:
            return
        stopped = thread.wait(2000)
        if not stopped:
            thread.quit()
            stopped = thread.wait(500)
        if not stopped:
            thread.terminate()
            stopped = thread.wait(500)
        self._thread = None
        if not stopped:
            thread.setParent(None)
            _DETACHED_VIEWER_THREADS.append((thread, self._worker))
        self._worker = None


__all__ = ["RemoteViewWindow"]
