"""Окно «Создание базы»: папка школы готовится в фоновом потоке.

Создание новой базы — это десятки запросов к SQLite, импорт списка
учеников и копирование программы в папку школы. На сетевом диске это
занимает минуты, а всё это раньше выполнялось в потоке интерфейса: окно не
перерисовывалось, Windows подписывал его «не отвечает», а подпись
оставалась прежней — «Копирование программы…», даже когда программа ещё и
не начинала копироваться.

Здесь работа уходит в :class:`~PySide6.QtCore.QThreadPool` (тот же приём,
что и в :mod:`app.ui_qt.db_write_progress`), а окно остаётся живым: оно
показывает текущий шаг подготовки, а для копирования программы — счётчик
файлов. Соединения ``sqlite3`` привязаны к потоку, поэтому рабочий поток
закрывает свои соединения через :func:`app.core.db_pool.close_thread_resources`.
"""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import (
    QEventLoop,
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import QLabel, QProgressDialog, QWidget

from app.core import db_pool
from app.ui_qt.theme import Theme


class _SetupSignals(QObject):
    stage = Signal(str)
    advanced = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(object)


class _SetupWorker(QRunnable):
    """Готовит папку школы; виджетов и окон здесь нет."""

    def __init__(
        self,
        action: Callable[..., int],
        config,
        write_current_pointer: bool,
        signals: _SetupSignals,
    ) -> None:
        super().__init__()
        self._action = action
        self._config = config
        self._write_current_pointer = write_current_pointer
        self._signals = signals

    def run(self) -> None:
        try:
            try:
                result = self._action(
                    self._config,
                    progress=self._signals.advanced.emit,
                    stage=self._signals.stage.emit,
                    write_current_pointer=self._write_current_pointer,
                )
            except BaseException as exc:  # noqa: BLE001 — иначе окно замрёт
                # Ловим и BaseException: если сигнал не уйдёт, модальное окно
                # останется на экране навсегда.
                self._signals.failed.emit(exc)
            else:
                self._signals.finished.emit(result)
        finally:
            db_pool.close_thread_resources()


class _SetupProgressDialog(QProgressDialog):
    """Окно подготовки, которое нельзя закрыть крестиком или Esc.

    Прервать создание базы на середине нельзя: часть файлов уже записана.
    Поэтому ``reject`` пропускается, пока :meth:`allow_close` не разрешит
    закрытие из кода.
    """

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__("Формирование новой базы…", "", 0, 0, parent)
        self._allow_close = False

    def allow_close(self) -> None:
        """Разрешает закрытие: вызывается из кода, когда работа закончена."""
        self._allow_close = True

    def closeEvent(self, event) -> None:
        """Крестик не закрывает окно, пока идёт подготовка."""
        if self._allow_close:
            super().closeEvent(event)
        else:
            event.ignore()

    def keyPressEvent(self, event) -> None:
        """Esc не закрывает окно, пока идёт подготовка."""
        if not self._allow_close and event.key() == Qt.Key.Key_Escape:
            return
        super().keyPressEvent(event)

    def reject(self) -> None:
        """Кнопок «Отмена» и «Закрыть» в окне нет: отказ тоже блокируем."""
        if self._allow_close:
            super().reject()


def _progress_dialog(parent: QWidget | None, title: str) -> _SetupProgressDialog:
    dialog = _SetupProgressDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setCancelButton(None)
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setMinimumWidth(460)
    dialog.setStyleSheet(
        f"QProgressDialog {{ background-color: {Theme.BG_PANEL}; }}"
        f"QLabel {{ color: {Theme.TEXT_PRIMARY}; font-size: "
        f"{Theme.FONT_SIZE_BODY}px; }}"
        f"QProgressBar {{ border: 1px solid {Theme.BORDER}; border-radius: 6px;"
        f" background: {Theme.BG_BASE}; height: 10px; }}"
        f"QProgressBar::chunk {{ background-color: {Theme.PRIMARY};"
        " border-radius: 5px; }}"
    )
    # Подпись QProgressDialog по умолчанию без переноса и по центру: длинная
    # строка растянула бы окно за край экрана, поэтому переносим и выравниваем
    # по левому краю — так шаги подготовки читаются как список.
    label = dialog.findChild(QLabel)
    if label is not None:
        label.setWordWrap(True)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        label.setMinimumWidth(420)
    return dialog


def run_setup_with_progress(
    config,
    parent: QWidget | None = None,
    *,
    write_current_pointer: bool = True,
    action: Callable[..., int],
) -> int:
    """Выполняет ``action`` (создание базы) в фоне, показывая шаги.

    ``action`` получает ``config``, ``progress`` и ``stage``; так же
    устроен :func:`app.ui_qt.first_run.apply_setup_config`. Возвращает
    число добавленных учеников, исключение пробрасывается вызывающему коду
    после закрытия окна.
    """
    dialog = _progress_dialog(parent, "Создание базы")
    started = time.monotonic()
    state: dict[str, object] = {
        "stage": "Формирование новой базы…",
        "copy": "",
    }

    def _compose() -> str:
        lines = [str(state["stage"])]
        copy_line = str(state["copy"])
        if copy_line:
            lines.append(copy_line)
        seconds = int(time.monotonic() - started)
        if seconds >= 3:
            lines.append(f"Прошло {seconds} с — программа работает, окно не зависло.")
        if seconds >= 30 and not copy_line:
            lines.append(
                "Папка школы на сетевом диске? Запись базы на сервер может "
                "занять несколько минут."
            )
        return "\n".join(lines)

    def _refresh() -> None:
        dialog.setLabelText(_compose())

    def _on_stage(text: str) -> None:
        state["stage"] = text
        state["copy"] = ""
        if dialog.maximum() > 0:
            # Копирование закончилось — полоса остаётся заполненной, пока
            # показывается следующий шаг.
            dialog.setValue(dialog.maximum())
        else:
            dialog.setMinimum(0)
            dialog.setMaximum(0)
        _refresh()

    def _on_advanced(done: int, total: int, name: str) -> None:
        state["copy"] = f"Копирование программы: {done} из {total}\n{name}"
        dialog.setMinimum(0)
        if dialog.maximum() != total:
            dialog.setMaximum(total)
        if dialog.value() != done:
            dialog.setValue(done)
        _refresh()

    ticker = QTimer(dialog)
    ticker.setInterval(500)
    ticker.timeout.connect(_refresh)

    signals = _SetupSignals()
    loop = QEventLoop()
    outcome: dict[str, object] = {}

    def _on_finished(result: object) -> None:
        outcome["result"] = result
        loop.quit()

    def _on_failed(exc: object) -> None:
        outcome["error"] = exc
        loop.quit()

    signals.stage.connect(_on_stage)
    signals.advanced.connect(_on_advanced)
    signals.finished.connect(_on_finished)
    signals.failed.connect(_on_failed)

    _refresh()
    dialog.show()
    ticker.start()
    QThreadPool.globalInstance().start(
        _SetupWorker(action, config, write_current_pointer, signals)
    )
    try:
        loop.exec()
    finally:
        ticker.stop()
        dialog.allow_close()
        dialog.close()
        dialog.deleteLater()

    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]
    return int(outcome.get("result") or 0)


__all__ = ["run_setup_with_progress"]
