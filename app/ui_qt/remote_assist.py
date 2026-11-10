"""Удалённый просмотр экрана: сторона ученика.

Администратор пишет запрос в общую папку данных, а этот контроллер раз в
секунду отправляет уменьшенный JPEG-кадр текущего окна (теста или главного)
и показывает поверх окна рисунок администратора.

Рисунок — прозрачное окно поверх теста, которое не перехватывает мышь:
ученик продолжает работать, а подсказки администратора видны прямо на
задании.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QBuffer, QIODevice, QObject, QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from app import _state
from app.core import remote_assist
from app.version import APP_VERSION


class RemoteOverlay(QWidget):
    """Прозрачный слой с рисунком администратора поверх окна ученика."""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._target: QWidget | None = None
        self._strokes: list[dict] = []

    def set_target(self, target: QWidget | None) -> None:
        self._target = target

    def set_strokes(self, strokes: list[dict]) -> None:
        self._strokes = strokes if isinstance(strokes, list) else []
        if self._strokes:
            self.refresh_geometry()
            self.show()
            self.raise_()
            self.update()
        else:
            self.hide()

    def refresh_geometry(self) -> None:
        target = self._target
        if target is None or not target.isVisible():
            self.hide()
            return
        top_left = target.mapToGlobal(QPoint(0, 0))
        self.setGeometry(
            QRect(top_left.x(), top_left.y(), target.width(), target.height())
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.transparent)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if not self._strokes:
            return

        painter.setRenderHint(QPainter.Antialiasing, True)
        width_scale = max(0.6, self.width() / 1280.0)
        for stroke in self._strokes:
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
                    x = float(point[0]) * self.width()
                    y = float(point[1]) * self.height()
                except (TypeError, ValueError, IndexError):
                    continue
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
            if not first:
                painter.drawPath(path)


class RemoteAssistController(QObject):
    """Следит за запросом администратора и отправляет кадры экрана."""

    POLL_MS = 2000

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.window = window
        self.base_path = getattr(_state, "filepath", "")
        self.instance_id = getattr(window, "_presence_instance", "")
        self._session: dict = {}
        self._active = False
        self._last_strokes_mtime = 0.0
        self._overlay = RemoteOverlay()

        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(remote_assist.DEFAULT_INTERVAL_MS)
        self._capture_timer.timeout.connect(self._capture)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self.POLL_MS)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()
        self._poll()

    # ------------------------------------------------------------- session
    def _poll(self) -> None:
        if not self.base_path or not self.instance_id:
            return
        session = remote_assist.read_session(self.base_path, self.instance_id)
        if session is None:
            if self._active:
                self._stop()
            return

        self._session = session
        try:
            interval = int(session.get("interval_ms") or 1000)
        except (TypeError, ValueError):
            interval = 1000
        interval = max(500, interval)
        if self._capture_timer.interval() != interval:
            self._capture_timer.setInterval(interval)

        if not self._active:
            self._active = True
            self._last_strokes_mtime = 0.0
            self._capture_timer.start()
            self._capture()
            self._send_ack()

    def _send_ack(self) -> None:
        """Отмечает, что запрос получен, — даже если кадр снять не удалось."""
        if not self.base_path or not self.instance_id:
            return
        remote_assist.write_ack(
            self.base_path,
            self.instance_id,
            {"version": APP_VERSION},
        )

    def _stop(self) -> None:
        self._active = False
        self._capture_timer.stop()
        self._session = {}
        self._overlay.set_strokes([])
        self._overlay.hide()
        if self.base_path and self.instance_id:
            remote_assist.stop_session(
                self.base_path, self.instance_id, remove_files=True
            )

    # -------------------------------------------------------------- frames
    def _capture_target(self) -> QWidget | None:
        target = getattr(self.window, "_active_test", None)
        if target is not None and target.isVisible():
            return target
        return self.window

    def _capture(self) -> None:
        if not self._active:
            return
        target = self._capture_target()
        if target is None:
            return
        try:
            pixmap = target.grab()
        except Exception as exc:
            print(f"[remote] не удалось снять кадр: {exc}")
            return
        if pixmap.isNull():
            return

        try:
            max_width = int(
                self._session.get("max_width") or remote_assist.DEFAULT_MAX_WIDTH
            )
            quality = int(
                self._session.get("quality") or remote_assist.DEFAULT_QUALITY
            )
        except (TypeError, ValueError):
            max_width = remote_assist.DEFAULT_MAX_WIDTH
            quality = remote_assist.DEFAULT_QUALITY
        if pixmap.width() > max_width:
            pixmap = pixmap.scaledToWidth(max_width, Qt.SmoothTransformation)

        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not pixmap.save(buffer, "JPEG", quality):
            buffer.close()
            return
        remote_assist.write_frame(
            self.base_path, self.instance_id, bytes(buffer.data())
        )
        buffer.close()

        self._refresh_strokes()
        self._overlay.set_target(target)
        self._overlay.refresh_geometry()

    def _refresh_strokes(self) -> None:
        path = remote_assist.strokes_path(self.base_path, self.instance_id)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            if self._last_strokes_mtime:
                self._last_strokes_mtime = 0.0
                self._overlay.set_strokes([])
            return
        if mtime == self._last_strokes_mtime:
            return
        self._last_strokes_mtime = mtime
        self._overlay.set_strokes(
            remote_assist.read_strokes(self.base_path, self.instance_id)
        )

    # -------------------------------------------------------------- public
    def stop(self) -> None:
        """Останавливает просмотр при выходе из программы."""
        self._poll_timer.stop()
        self._stop()
        self._overlay.close()


__all__ = ["RemoteAssistController", "RemoteOverlay"]
