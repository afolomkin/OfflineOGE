"""Удалённый просмотр экрана: сторона ученика.

Администратор пишет запрос в общую папку данных, а этот контроллер раз в
секунду отправляет уменьшенный JPEG-кадр текущего окна (теста или главного)
и показывает поверх окна рисунок администратора.

Рисунок — прозрачное окно поверх теста, которое не перехватывает мышь:
ученик продолжает работать, а подсказки администратора видны прямо на
задании.

Все обращения к общей папке выполняются в отдельном потоке: на сетевом
диске, который отвалился, чтение и запись файла висят секундами, и в потоке
Qt это замирание окна на каждом такте.

Кроме кадров и рисунка контроллер читает ``command.json``: администратор
может удалённо закрыть программу ученика, не выключая компьютер.
"""

from __future__ import annotations

import atexit
import os
import sys
import time
import zlib

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QObject,
    QPoint,
    QRect,
    QThread,
    QTimer,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from app import _state
from app.core import remote_assist
from app.version import APP_VERSION


def _describe(exc: BaseException) -> str:
    """Короткое описание ошибки для журнала и presence."""
    return f"{type(exc).__name__}: {exc}"


def _warn(message: str) -> None:
    """Пишет строку об ошибке в stderr: просмотр не должен ронять ученика."""
    print(f"[remote] {message}", file=sys.stderr)


#: Потоки, которые зависли в сетевом вызове и которых не дождались при
#: выходе. Ссылки держим сами: уничтожение работающего QThread или его
#: воркера роняет программу, а ждать мёртвую шару бесконечно нельзя.
_DETACHED_THREADS: list[tuple[QThread, QObject]] = []


def _terminate_detached() -> None:
    """Добивает зависшие потоки перед выходом из процесса.

    Без этого PySide уничтожает работающий QThread при сборке мусора на
    завершении интерпретатора, и Qt завершает программу с ненулевым кодом
    («QThread: Destroyed while thread is still running»).
    """
    for thread, _worker in _DETACHED_THREADS:
        try:
            if thread.isRunning():
                thread.terminate()
                thread.wait(300)
        except RuntimeError:
            pass  # поток уже уничтожен — добивать нечего
    _DETACHED_THREADS.clear()


atexit.register(_terminate_detached)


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


class _RemoteWorker(QObject):
    """Файловые операции наблюдения — в отдельном потоке.

    Здесь живёт весь ввод-вывод общей папки: чтение запроса и рисунка,
    отметки для админки, кодирование кадра и запись файлов. Результат
    возвращается сигналами, чтобы в потоке Qt остались только показ кадра
    и обновление геометрии накладки.
    """

    #: Сколько секунд считаем запрос живым по обновлению его файла.
    SESSION_GRACE_S = 10.0
    #: Как часто принудительно обновлять статичный кадр для проверки связи.
    FRAME_KEEPALIVE_S = 4.0

    session_read = Signal(object)
    frame_written = Signal(bool, str)
    strokes_read = Signal(object)
    ack_written = Signal(bool)
    finished = Signal()
    clear_command_now = Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self._last_session_mtime = 0.0
        self._last_session_seen = 0.0
        self._last_frame_digest: int | None = None
        self._last_frame_sent_at = 0.0
        self._last_strokes_stat: tuple[float, int] | None = None

    # ------------------------------------------------------------- запрос
    @Slot(str, str)
    def poll_session(self, base_path: str, instance_id: str) -> None:
        """Читает файл запроса администратора, команду и время изменения."""
        try:
            mtime = remote_assist.session_mtime(base_path, instance_id)
            live = self._session_is_live(mtime)
            session = remote_assist.read_session(base_path, instance_id) if mtime else None
            command = remote_assist.read_command(base_path, instance_id)
            if session is None and live:
                # Часы на компьютерах могут расходиться на минуты, и по
                # expires_at запрос выглядел бы просроченным. Пока
                # администратор переписывает файл, просмотр считаем живым.
                session = {}
        except Exception as exc:  # noqa: BLE001 — фон не должен падать
            self.session_read.emit({"error": _describe(exc)})
            return
        self.session_read.emit(
            {"session": session, "live": live, "command": command}
        )

    @Slot(str, str)
    def clear_command(self, base_path: str, instance_id: str) -> None:
        """Убирает исполненную команду, чтобы она не сработала повторно."""
        try:
            remote_assist.clear_command(base_path, instance_id)
        except Exception as exc:  # noqa: BLE001 — выход важнее уборки
            _warn(f"команда не убрана: {_describe(exc)}")

    def _session_is_live(self, mtime: float) -> bool:
        """Обновляется ли файл запроса — без опоры на часы компьютеров."""
        if not mtime:
            self._last_session_mtime = 0.0
            self._last_session_seen = 0.0
            return False
        if mtime != self._last_session_mtime:
            self._last_session_mtime = mtime
            self._last_session_seen = time.monotonic()
            return True
        gap = time.monotonic() - self._last_session_seen
        return gap < self.SESSION_GRACE_S

    @Slot(str, str)
    def write_ack(self, base_path: str, instance_id: str) -> None:
        """Отмечает, что запрос получен. Повторяется, пока запись не удастся."""
        try:
            ok = remote_assist.write_ack(
                base_path, instance_id, {"version": APP_VERSION}
            )
        except Exception as exc:  # noqa: BLE001
            _warn(f"отметка запроса: {_describe(exc)}")
            ok = False
        self.ack_written.emit(bool(ok))

    @Slot(str, str, dict)
    def report_client(self, base_path: str, instance_id: str, info: dict) -> None:
        """Пишет client.json — по нему админка показывает причину простоя."""
        try:
            if not os.path.isdir(remote_assist.instance_dir(base_path, instance_id)):
                return  # просмотр не запрашивали — лишних папок не создаём
            payload = dict(info or {})
            payload["hint"] = self._session_hint(base_path, instance_id)
            remote_assist.write_client(base_path, instance_id, payload)
        except Exception as exc:  # noqa: BLE001 — отчёт необязателен
            _warn(f"отчёт клиента: {_describe(exc)}")

    @staticmethod
    def _session_hint(base_path: str, instance_id: str) -> str:
        """Почему запрос не принят: файла нет, срок вышел или он отключён."""
        path = remote_assist.session_path(base_path, instance_id)
        try:
            if not os.path.exists(path):
                return "файла запроса нет"
        except OSError:
            return "папка запроса недоступна"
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

    # -------------------------------------------------------------- кадры
    @staticmethod
    def _frame_digest(image: QImage) -> int:
        """Быстрый отпечаток кадра для пропуска неизменных экранов."""
        thumb = image.scaled(
            64, 36, Qt.IgnoreAspectRatio, Qt.FastTransformation
        ).convertToFormat(QImage.Format_Grayscale8)
        return zlib.crc32(bytes(thumb.constBits()))

    @Slot(object, str, str, int, int)
    def save_frame(
        self,
        image: QImage,
        base_path: str,
        instance_id: str,
        max_width: int,
        quality: int,
    ) -> None:
        """Уменьшает кадр, кодирует JPEG и пишет его в папку данных."""
        try:
            if not isinstance(image, QImage) or image.isNull():
                self.frame_written.emit(False, "пустой кадр окна")
                return
            now = time.monotonic()
            digest = self._frame_digest(image)
            if (
                digest == self._last_frame_digest
                and now - self._last_frame_sent_at < self.FRAME_KEEPALIVE_S
            ):
                self.frame_written.emit(True, "skipped")
                return
            if image.width() > max_width:
                image = image.scaledToWidth(max_width, Qt.FastTransformation)
            buffer = QBuffer()
            buffer.open(QIODevice.WriteOnly)
            try:
                if not image.save(buffer, "JPEG", quality):
                    self.frame_written.emit(
                        False, "не удалось сжать кадр в JPEG"
                    )
                    return
                data = bytes(buffer.data())
            finally:
                buffer.close()
            if not remote_assist.write_frame(base_path, instance_id, data):
                self.frame_written.emit(
                    False, "не удалось записать кадр в папку данных"
                )
                return
            self._last_frame_digest = digest
            self._last_frame_sent_at = now
        except Exception as exc:  # noqa: BLE001 — фон не должен падать
            self.frame_written.emit(False, f"кадр не записан: {_describe(exc)}")
            return
        self.frame_written.emit(True, "")

    @Slot(str, str)
    def read_strokes(self, base_path: str, instance_id: str) -> None:
        """Читает рисунок администратора вместе с признаком изменения."""
        path = remote_assist.strokes_path(base_path, instance_id)
        try:
            stat = os.stat(path)
            mtime = stat.st_mtime
            size = stat.st_size
        except OSError as exc:
            self._last_strokes_stat = None
            # Файла нет или папка недоступна — рисунок просто снимаем.
            self.strokes_read.emit({"missing": True, "reason": _describe(exc)})
            return
        stat_key = (mtime, size)
        if stat_key == self._last_strokes_stat:
            self.strokes_read.emit({"missing": False, "unchanged": True})
            return
        data = remote_assist.read_json(path)
        if data is None:
            # Файл переписывается прямо сейчас — подождём следующий такт.
            self.strokes_read.emit({"missing": False, "strokes": None})
            return
        self._last_strokes_stat = stat_key
        try:
            changed_at = float(data.get("updated_at") or 0)
        except (TypeError, ValueError):
            changed_at = 0.0
        strokes = data.get("strokes")
        self.strokes_read.emit(
            {
                "missing": False,
                "key": (mtime, size, changed_at),
                "strokes": strokes if isinstance(strokes, list) else [],
            }
        )

    # -------------------------------------------------------------- уборка
    @Slot(str, str)
    def stop_session(self, base_path: str, instance_id: str) -> None:
        """Убирает файлы закончившегося просмотра."""
        self._last_frame_digest = None
        self._last_frame_sent_at = 0.0
        self._last_strokes_stat = None
        self._drop_session_files(base_path, instance_id)

    @Slot(str, str, bool)
    def finish(self, base_path: str, instance_id: str, cleanup: bool) -> None:
        """Завершает поток: при необходимости убирает файлы сессии."""
        if cleanup:
            self._drop_session_files(base_path, instance_id)
        if base_path and instance_id:
            # Исполненная команда не должна сработать при следующем запуске.
            remote_assist.clear_command(base_path, instance_id)
        self.finished.emit()
        # quit() вызываем из самого потока: он потокобезопасен, а сигнал
        # в главный поток на выходе уже никто не разберёт.
        QThread.currentThread().quit()

    @staticmethod
    def _drop_session_files(base_path: str, instance_id: str) -> None:
        if not base_path or not instance_id:
            return
        try:
            remote_assist.stop_session(base_path, instance_id, remove_files=True)
        except Exception as exc:  # noqa: BLE001 — уборка необязательна
            _warn(f"уборка файлов просмотра: {_describe(exc)}")


class RemoteAssistController(QObject):
    """Следит за запросом администратора и отправляет кадры экрана."""

    POLL_MS = 2000
    #: Пока просмотр не запрошен, папку проверяем чуть реже: сеть не дёргаем.
    IDLE_POLL_MS = 3000
    #: Как часто проверять рисунок администратора во время активного просмотра.
    STROKES_POLL_MS = 350
    REPORT_MS = 2000
    #: Когда кадры уже стабильно уходят, client.json не нужно переписывать каждые 2 с.
    ACTIVE_OK_REPORT_MS = 15_000
    #: В простое (просмотр не идёт) не перезаписываем client.json каждые 3 с.
    IDLE_REPORT_MS = 30_000

    #: Администратор попросил закрыть программу. Строка — кто именно.
    shutdown_requested = Signal(str)

    #: Задания воркеру. Соединения — Qt.QueuedConnection: слоты выполняются
    #: в его потоке, а не в потоке окна.
    _poll_now = Signal(str, str)
    _ack_now = Signal(str, str)
    _report_now = Signal(str, str, dict)
    _strokes_now = Signal(str, str)
    _frame_now = Signal(object, str, str, int, int)
    _stop_session_now = Signal(str, str)
    _finish_now = Signal(str, str, bool)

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
        #: id последней исполненной команды администратора.
        self._last_command_id = ""
        #: Разрешение на слежение. Пока выключено, общую папку не трогаем.
        self._enabled = False
        #: Задание уже отправлено воркеру — новое не копим.
        self._poll_pending = False
        self._strokes_pending = False
        self._frame_pending = False
        #: Уборка файлов сессии выполняется воркером при выходе.
        self._shutting_down = False
        self._overlay = RemoteOverlay()

        self._thread = QThread()
        self._thread.setObjectName("remote-assist")
        self._worker = _RemoteWorker()
        self._worker.moveToThread(self._thread)
        self._poll_now.connect(self._worker.poll_session, Qt.QueuedConnection)
        self._ack_now.connect(self._worker.write_ack, Qt.QueuedConnection)
        self._report_now.connect(self._worker.report_client, Qt.QueuedConnection)
        self._strokes_now.connect(self._worker.read_strokes, Qt.QueuedConnection)
        self._frame_now.connect(self._worker.save_frame, Qt.QueuedConnection)
        self._stop_session_now.connect(
            self._worker.stop_session, Qt.QueuedConnection
        )
        self._worker.clear_command_now.connect(
            self._worker.clear_command, Qt.QueuedConnection
        )
        self._finish_now.connect(self._worker.finish, Qt.QueuedConnection)
        self._worker.session_read.connect(self._on_session_read)
        self._worker.frame_written.connect(self._on_frame_written)
        self._worker.strokes_read.connect(self._on_strokes_read)
        self._worker.ack_written.connect(self._on_ack_written)
        self._thread.start()

        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(remote_assist.DEFAULT_INTERVAL_MS)
        self._capture_timer.timeout.connect(self._capture_slot)

        self._strokes_timer = QTimer(self)
        self._strokes_timer.setInterval(self.STROKES_POLL_MS)
        self._strokes_timer.timeout.connect(self._refresh_strokes)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self.IDLE_POLL_MS)
        self._poll_timer.timeout.connect(self._poll_slot)

        # Слежение включается только по разрешению: без него окно вообще
        # не обращается к общей папке.
        self.set_enabled(True)

    # ------------------------------------------------------------- запуск
    def set_enabled(self, enabled: bool) -> None:
        """Включает или выключает слежение за запросом администратора.

        Пока разрешение выключено, таймеры не работают и общая папка не
        читается: если просмотр никто не запрашивал, платить за него нечем.
        """
        enabled = bool(enabled)
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if not enabled:
            self._poll_timer.stop()
            self._capture_timer.stop()
            self._strokes_timer.stop()
            self._stop()
            return
        self._poll_timer.setInterval(self.IDLE_POLL_MS)
        self._poll_timer.start()
        self._poll()

    def enabled(self) -> bool:
        return self._enabled

    # ------------------------------------------------------------ опрос
    def _poll_slot(self) -> None:
        """Слот таймера: ошибка выключает контроллер, а не окно."""
        try:
            self._poll()
        except Exception as exc:  # noqa: BLE001
            self._fail("опрос", exc)

    def _poll(self) -> None:
        if not self._enabled:
            return
        # Папка данных могла задаться уже после создания окна (мастер настройки).
        current = getattr(_state, "filepath", "") or ""
        if current:
            self.base_path = current
        if not self.base_path or not self.instance_id:
            return
        if self._poll_pending:
            return  # воркер ещё не ответил: события не копим
        self._poll_pending = True
        self._poll_now.emit(self.base_path, self.instance_id)

    def _on_session_read(self, payload) -> None:
        self._poll_pending = False
        if not self._enabled or not isinstance(payload, dict):
            return
        error = payload.get("error")
        if error:
            self._last_error = f"опрос: {error}"
            _warn(f"опрос запроса: {error}")
            return

        if self._handle_command(payload.get("command")):
            return

        session = payload.get("session")
        if session is None:
            if self._active:
                self._stop()
                self._poll_timer.setInterval(self.IDLE_POLL_MS)
                return
            # Просмотра нет, но папку уже создавали: пусть окно
            # администратора знает, что программа жива и запроса не видит.
            self._report(False)
            return

        self._session = session if isinstance(session, dict) else {}
        interval = self._session_interval()
        if self._capture_timer.interval() != interval:
            self._capture_timer.setInterval(interval)

        if not self._active:
            self._active = True
            self._strokes_key = None
            self._poll_timer.setInterval(self.POLL_MS)
            self._capture_timer.start()
            self._strokes_timer.start()
            self._capture()
            self._refresh_strokes()
        # Подтверждение отправляем до снятия кадра и повторяем, пока не
        # запишется: иначе сбой кадра оставляет администратора без ответа.
        self._send_ack()
        self._report(True)

    def _session_interval(self) -> int:
        try:
            interval = int(self._session.get("interval_ms") or 1000)
        except (TypeError, ValueError):
            interval = 1000
        return max(500, interval)

    def _handle_command(self, command) -> bool:
        """Выполняет команду администратора, например «закрыть программу».

        Возвращает ``True``, если команда выполнена: вызывающему не нужно
        продолжать работу — программа завершается.
        """
        if not isinstance(command, dict):
            return False
        marker = str(command.get("id") or command.get("created_at") or "")
        if not marker or marker == self._last_command_id:
            return False
        name = str(command.get("command") or "").strip().lower()
        if name != remote_assist.COMMAND_QUIT:
            return False
        self._last_command_id = marker
        if self.base_path and self.instance_id:
            self._worker.clear_command_now.emit(self.base_path, self.instance_id)
        self._overlay.set_strokes([])
        self._overlay.hide()
        viewer = str(command.get("viewer") or "").strip()
        self.shutdown_requested.emit(viewer)
        return True

    def _on_ack_written(self, ok: bool) -> None:
        if ok:
            self._acked = True

    def _send_ack(self) -> None:
        if self._acked or not self.base_path or not self.instance_id:
            return
        self._ack_now.emit(self.base_path, self.instance_id)

    def _report(self, session_seen: bool) -> None:
        """Отправляет client.json воркеру: причина простоя видна в админке."""
        base = self.base_path
        if not base or not self.instance_id:
            return
        now = time.monotonic()
        if not session_seen:
            interval_ms = self.IDLE_REPORT_MS
        elif self._frames_sent > 0 and not self._last_error:
            interval_ms = self.ACTIVE_OK_REPORT_MS
        else:
            interval_ms = self.REPORT_MS
        if now - self._last_report < interval_ms / 1000:
            return
        self._last_report = now
        self._report_now.emit(
            base,
            self.instance_id,
            {
                "version": APP_VERSION,
                "base_path": base,
                "instance_id": self.instance_id,
                "session_seen": bool(session_seen),
                "frames": self._frames_sent,
                "error": self._last_error,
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
        was_active = self._active
        self._active = False
        self._acked = False
        self._frames_sent = 0
        self._last_error = ""
        self._capture_timer.stop()
        self._strokes_timer.stop()
        self._session = {}
        self._strokes_key = None
        self._overlay.set_strokes([])
        self._overlay.hide()
        if was_active and not self._shutting_down:
            if self.base_path and self.instance_id:
                self._stop_session_now.emit(self.base_path, self.instance_id)

    # -------------------------------------------------------------- кадры
    def _capture_target(self) -> QWidget | None:
        target = getattr(self.window, "_active_test", None)
        if target is not None and target.isVisible():
            return target
        return self.window

    def _capture_slot(self) -> None:
        """Слот таймера: снимаем кадр, кодирование уходит воркеру."""
        try:
            self._capture()
        except Exception as exc:  # noqa: BLE001
            self._fail("кадр", exc)

    def _capture(self) -> None:
        if not self._active or not self._enabled:
            return
        if self._frame_pending:
            return  # предыдущий кадр ещё кодируется
        target = self._capture_target()
        if target is None:
            return
        try:
            # grab() обязан идти в потоке Qt: это работа с виджетом.
            pixmap = target.grab()
        except Exception as exc:  # noqa: BLE001 — просмотр не ломает ученика
            self._last_error = f"кадр не снят: {_describe(exc)}"
            _warn(f"не удалось снять кадр: {_describe(exc)}")
            return
        if pixmap.isNull():
            self._last_error = "пустой кадр окна"
            return
        image = pixmap.toImage()
        if image.isNull():
            self._last_error = "пустой кадр окна"
            return

        max_width, quality = self._frame_params()
        self._frame_pending = True
        # Дальше только QImage: QPixmap в другом потоке использовать нельзя.
        self._frame_now.emit(
            image, self.base_path, self.instance_id, max_width, quality
        )

        self._overlay.set_target(target)
        self._overlay.refresh_geometry()

    def _frame_params(self) -> tuple[int, int]:
        try:
            max_width = int(
                self._session.get("max_width") or remote_assist.DEFAULT_MAX_WIDTH
            )
            quality = int(
                self._session.get("quality") or remote_assist.DEFAULT_QUALITY
            )
        except (TypeError, ValueError):
            return remote_assist.DEFAULT_MAX_WIDTH, remote_assist.DEFAULT_QUALITY
        return max_width, quality

    def _on_frame_written(self, ok: bool, error: str) -> None:
        self._frame_pending = False
        if not self._active:
            return  # просмотр уже закончился: кадр дописывать некуда
        if not ok:
            self._last_error = error or "кадр не записан"
            return
        if error != "skipped":
            self._frames_sent += 1
        self._last_error = ""

    def _refresh_strokes(self) -> None:
        if not self._active or not self._enabled:
            return
        if self._strokes_pending:
            return
        if not self.base_path or not self.instance_id:
            return
        self._strokes_pending = True
        self._strokes_now.emit(self.base_path, self.instance_id)

    def _on_strokes_read(self, payload) -> None:
        self._strokes_pending = False
        if not self._active or not isinstance(payload, dict):
            return
        if payload.get("unchanged"):
            return
        if payload.get("missing"):
            if self._strokes_key is not None:
                self._strokes_key = None
                self._overlay.set_strokes([])
            return
        key = payload.get("key")
        if key is None:
            return  # файл переписывается — подождём следующий такт
        if key == self._strokes_key:
            return
        self._strokes_key = key
        strokes = payload.get("strokes")
        self._overlay.set_strokes(strokes if isinstance(strokes, list) else [])

    # -------------------------------------------------------------- ошибки
    def _fail(self, where: str, exc: BaseException) -> None:
        """Неожиданная ошибка в слоте: сообщение в stderr и выключение."""
        self._last_error = f"{where}: {_describe(exc)}"
        _warn(f"{where}: {_describe(exc)}")
        self.set_enabled(False)

    # -------------------------------------------------------------- выход
    def stop(self) -> None:
        """Останавливает просмотр при выходе из программы."""
        was_active = self._active
        self._shutting_down = True
        self.set_enabled(False)
        self._overlay.close()
        if self._worker is not None:
            self._finish_now.emit(self.base_path, self.instance_id, was_active)
        self._quit_worker()

    def _quit_worker(self) -> None:
        thread = self._thread
        if thread is None:
            return
        # Воркер сам завершит поток после уборки файлов сессии.
        stopped = thread.wait(2000)
        if not stopped:
            thread.quit()
            stopped = thread.wait(500)
        if not stopped:
            # Сеть не отвечает: слот воркера висит в записи на шаре, quit()
            # до него не доходит. terminate() — единственный способ не
            # оставить работающий QThread: его уничтожение роняет программу
            # с «QThread: Destroyed while thread is still running».
            thread.terminate()
            stopped = thread.wait(500)
        self._thread = None
        if not stopped:
            # terminate() тоже не сработал — поток «вечный». Ссылки держим
            # сами, а на выходе из процесса добиваем их из atexit.
            thread.setParent(None)
            _DETACHED_THREADS.append((thread, self._worker))
        # Воркер отпускаем только после остановки потока.
        self._worker = None


__all__ = ["RemoteAssistController", "RemoteOverlay"]