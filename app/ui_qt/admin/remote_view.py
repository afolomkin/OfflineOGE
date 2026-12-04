"""Удалённый просмотр экрана: сторона администратора.

Окно показывает уменьшенный кадр выбранного компьютера (не чаще одного
раза в секунду) и позволяет рисовать поверх него. Рисунок передаётся
ученику и появляется у него прямо над окном теста.
"""

from __future__ import annotations

import os
import time
from datetime import datetime

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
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


class _RemoteCanvas(QWidget):
    """Кадр экрана ученика с рисунком администратора поверх."""

    strokes_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)
        self._image = QImage()
        self._strokes: list[dict] = []
        self._drawing = False
        self._color = PEN_COLORS[0][1]
        self._last_emit = 0.0

    def set_image(self, image: QImage) -> None:
        self._image = image
        self.update()

    def set_color(self, color: str) -> None:
        self._color = color

    def clear_strokes(self) -> None:
        self._strokes = []
        self._drawing = False
        self.update()
        self.strokes_changed.emit(True)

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
            (point.x() - rect.x()) / max(1, rect.width()),
            (point.y() - rect.y()) / max(1, rect.height()),
        )

    def _emit_changed(self, force: bool = False) -> None:
        now = time.monotonic()
        if force or now - self._last_emit >= 0.15:
            self._last_emit = now
            # force передаём дальше: последний штрих нельзя терять из-за
            # ограничения частоты записи на общую папку.
            self.strokes_changed.emit(force)

    # --------------------------------------------------------------- mouse
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        point = self._normalized(event.position().toPoint())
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
        self.update()
        self._emit_changed(force=True)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._drawing or not self._strokes:
            return
        point = self._normalized(event.position().toPoint())
        if point is None:
            return
        self._strokes[-1]["points"].append([point[0], point[1]])
        self.update()
        self._emit_changed()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton or not self._drawing:
            return
        self._drawing = False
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
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawImage(rect, self._image)
        self._draw_strokes(painter, self._strokes, rect)


class RemoteViewWindow(QDialog):
    """Окно наблюдения за одним компьютером."""

    FRAME_MS = 1000
    SESSION_REFRESH_MS = 5000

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
        self._last_frame_mtime = 0.0
        self._last_session_write = 0.0
        self._last_strokes_write = 0.0
        self._opened_at = time.monotonic()
        self._last_frame_at: float | None = None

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
        self._strokes_timer.setInterval(160)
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
        now = time.monotonic()
        if (
            not force
            and now - self._last_session_write < self.SESSION_REFRESH_MS / 1000
        ):
            return
        self._last_session_write = now
        remote_assist.write_session(
            self.base_path,
            self.instance_id,
            viewer=f"{presence.computer_name()} / {presence.current_user()}",
        )

    # -------------------------------------------------------------- frames
    def _refresh_frame(self) -> None:
        self._write_session()
        path = remote_assist.frame_path(self.base_path, self.instance_id)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            self._show_waiting()
            return
        if mtime == self._last_frame_mtime:
            self._check_freshness()
            return
        self._last_frame_mtime = mtime

        # Читаем кадр байтами и декодируем из памяти: файл на общей папке
        # не остаётся открытым, пока идёт разбор картинки.
        image = QImage()
        try:
            with open(path, "rb") as stream:
                image = QImage.fromData(stream.read())
        except OSError:
            image = QImage()
        if image.isNull():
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

    def _show_waiting(self) -> None:
        """Кадров ещё нет: подсказываем, что проверить."""
        since = self._last_frame_at or self._opened_at
        waited = max(0, int(time.monotonic() - since))
        if self._last_frame_at is None and waited < 6:
            self.status.setText("Подключаюсь к компьютеру…")
            return
        client = remote_assist.read_client(self.base_path, self.instance_id)
        if client:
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
        ack = remote_assist.read_ack(self.base_path, self.instance_id)
        if ack:
            version = str(ack.get("version") or "не определена")
            self.status.setText(
                f"Компьютер получил запрос (версия {version}), но кадры не "
                f"приходят ({waited} с). Возможно, окно программы свёрнуто "
                "или на компьютере нет прав на запись в общую папку."
            )
            return
        version = self.entry.version or "не определена"
        state = ""
        try:
            for item in presence.read_entries(self.base_path, include_stale=True):
                if item.instance_id == self.instance_id:
                    state = item.remote_state
                    break
        except Exception:  # noqa: BLE001 — диагностика не должна мешать просмотру
            state = ""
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
        if age > 5:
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
        now = time.monotonic()
        if not force and now - self._last_strokes_write < 0.15:
            # Запись отложена, но не потеряна: последний штрих дошлём таймером,
            # иначе ученик видит начало линии без конца.
            if not self._strokes_timer.isActive():
                self._strokes_timer.start()
            return
        self._strokes_timer.stop()
        self._last_strokes_write = now
        remote_assist.write_strokes(
            self.base_path, self.instance_id, self.canvas._strokes
        )

    def _flush_strokes(self) -> None:
        self._write_strokes(force=True)

    def _clear_strokes(self) -> None:
        self.canvas._strokes = []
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
        viewer = f"{presence.computer_name()} / {presence.current_user()}"
        if not remote_assist.write_command(
            self.base_path,
            self.instance_id,
            remote_assist.COMMAND_QUIT,
            viewer=viewer,
        ):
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
        self._frame_timer.stop()
        remote_assist.stop_session(self.base_path, self.instance_id, remove_files=True)
        log_action(
            f"Завершён просмотр экрана: {self.display_name} "
            f"({self.entry.username or 'пользователь не определён'})"
        )
        super().closeEvent(event)


__all__ = ["RemoteViewWindow"]
