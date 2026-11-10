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
import time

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
        if target is self._target:
            return
        # Рисунок относится к конкретному окну. Ученик вышел из теста —
        # подсказки снимаем, иначе они висят поверх меню.
        self._target = target
        self._strokes = []
        self.hide()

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
    REPORT_MS = 2000
    #: Сколько секунд считаем запрос живым по обновлению его файла.
    SESSION_GRACE_S = 10.0

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.window = window
        self.base_path = getattr(_state, "filepath", "") or ""
        self.instance_id = getattr(window, "_presence_instance", "")
        self._session: dict = {}
        self._active = False
        self._acked = False
        self._frames_sent = 0
        self._last_error = ""
        self._last_report = 0.0
        self._strokes_key = None
        self._last_session_mtime = 0.0
        self._last_session_seen = 0.0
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
        # Папка данных могла задаться уже после создания окна (мастер настройки).
        current = getattr(_state, "filepath", "") or ""
        if current:
            self.base_path = current
        if not self.base_path or not self.instance_id:
            return

        live = self._session_is_live()
        session = remote_assist.read_session(self.base_path, self.instance_id)
        if session is None and live:
            # Часы на компьютерах могут расходиться на минуты, и по expires_at
            # запрос выглядел бы просроченным. Пока администратор переписывает
            # файл запроса, просмотр считаем активным.
            session = {}
        if session is None:
            if self._active:
                self._stop()
                return
            # Просмотра нет, но папку уже создавали: пусть окно администратора
            # знает, что программа жива и запроса не видит.
            self._report(False)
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
            self._strokes_key = None
            self._capture_timer.start()
            self._capture()
        # Подтверждение отправляем до снятия кадра и повторяем, пока не
        # запишется: иначе сбой кадра оставляет администратора без ответа.
        self._send_ack()
        self._report(True)

    def _session_is_live(self) -> bool:
        """Обновляется ли файл запроса — без опоры на часы компьютеров."""
        mtime = remote_assist.session_mtime(self.base_path, self.instance_id)
        if not mtime:
            self._last_session_mtime = 0.0
            self._last_session_seen = 0.0
            return False
        if mtime != self._last_session_mtime:
            self._last_session_mtime = mtime
            self._last_session_seen = time.monotonic()
            return True
        return (time.monotonic() - self._last_session_seen) < self.SESSION_GRACE_S

    def _send_ack(self) -> None:
        """Отмечает, что запрос получен. Повторяем, пока запись не удастся."""
        if self._acked or not self.base_path or not self.instance_id:
            return
        self._acked = remote_assist.write_ack(
            self.base_path,
            self.instance_id,
            {"version": APP_VERSION},
        )

    def _session_hint(self) -> str:
        """Почему запрос не принят: файла нет, срок вышел или он отключён."""
        path = remote_assist.session_path(self.base_path, self.instance_id)
        if not os.path.exists(path):
            return "файла запроса нет"
        data = remote_assist.read_json(path)
        if not data:
            return "файл запроса не читается"
        if not data.get("active", True):
            return "запрос помечен как неактивный"
        try:
            left = float(data.get("expires_at") or 0) - time.time()
        except (TypeError, ValueError):
            return "в запросе нет срока"
        return f"до конца запроса {left:.0f} с"

    def _report(self, session_seen: bool) -> None:
        """Пишет client.json — по нему админка показывает причину простоя."""
        base = self.base_path
        if not base or not self.instance_id:
            return
        try:
            if not os.path.isdir(remote_assist.instance_dir(base, self.instance_id)):
                return  # просмотр не запрашивали — лишних папок не создаём
        except OSError:
            return
        now = time.monotonic()
        if now - self._last_report < self.REPORT_MS / 1000:
            return
        self._last_report = now
        remote_assist.write_client(
            base,
            self.instance_id,
            {
                "version": APP_VERSION,
                "base_path": base,
                "instance_id": self.instance_id,
                "session_seen": bool(session_seen),
                "frames": self._frames_sent,
                "error": self._last_error,
                "hint": self._session_hint(),
            },
        )

    def state_text(self) -> str:
        """Короткая строка для presence: путь данных, запрос, ошибки."""
        base = self.base_path or "—"
        seen = "да" if self._active else "нет"
        text = f"путь={base}; запрос={seen}; кадров={self._frames_sent}"
        if self._last_error:
            text += f"; ошибка={self._last_error}"
        return text[:200]

    def _stop(self) -> None:
        self._active = False
        self._acked = False
        self._frames_sent = 0
        self._last_error = ""
        self._capture_timer.stop()
        self._session = {}
        self._strokes_key = None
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
        try:
            self._capture_once()
        except Exception as exc:  # noqa: BLE001 — просмотр не должен ломать ученика
            self._last_error = f"{type(exc).__name__}: {exc}"

    def _capture_once(self) -> None:
        target = self._capture_target()
        if target is None:
            return
        try:
            pixmap = target.grab()
        except Exception as exc:
            self._last_error = f"кадр не снят: {exc}"
            print(f"[remote] не удалось снять кадр: {exc}")
            return
        if pixmap.isNull():
            self._last_error = "пустой кадр окна"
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
            self._last_error = "не удалось сжать кадр в JPEG"
            return
        data = bytes(buffer.data())
        buffer.close()
        if not remote_assist.write_frame(self.base_path, self.instance_id, data):
            self._last_error = "не удалось записать кадр в папку данных"
            return
        self._frames_sent += 1
        self._last_error = ""

        self._overlay.set_target(target)
        self._overlay.refresh_geometry()
        self._refresh_strokes()

    def _refresh_strokes(self) -> None:
        path = remote_assist.strokes_path(self.base_path, self.instance_id)
        if not os.path.exists(path):
            if self._strokes_key is not None:
                self._strokes_key = None
                self._overlay.set_strokes([])
            return
        # Файл читаем каждый такт: полагаться на время изменения нельзя —
        # кэш общей папки отдаёт старое время и рисунок «застревает».
        try:
            mtime = os.path.getmtime(path)
            size = os.path.getsize(path)
        except OSError:
            return
        data = remote_assist.read_json(path)
        if data is None:
            return  # файл переписывается прямо сейчас — подождём такт
        try:
            changed_at = float(data.get("updated_at") or 0)
        except (TypeError, ValueError):
            changed_at = 0.0
        key = (mtime, size, changed_at)
        if key == self._strokes_key:
            return
        self._strokes_key = key
        strokes = data.get("strokes")
        self._overlay.set_strokes(strokes if isinstance(strokes, list) else [])

    # -------------------------------------------------------------- public
    def stop(self) -> None:
        """Останавливает просмотр при выходе из программы."""
        self._poll_timer.stop()
        self._stop()
        self._overlay.close()


__all__ = ["RemoteAssistController", "RemoteOverlay"]
