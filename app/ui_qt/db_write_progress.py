"""Запись в базу в отдельном потоке: окно не замирает на сетевой шаре.

``commit`` на SMB иногда стоит десятки секунд: файл базы и журнал лежат на
файловом сервере, а подтверждение транзакции ждёт, пока данные дойдут до
него. Если такую запись делать в потоке интерфейса, всё окно перестаёт
перерисовываться — Windows показывает «программа не отвечает», хотя
программа просто ждёт сервер.

Поэтому записи, которые могут ждать, выполняются в фоновом потоке
:class:`~PySide6.QtCore.QThreadPool`, а поверх окна висит модальное
«Ждём базу». Соединения ``sqlite3`` привязаны к потоку, поэтому рабочий
поток берёт своё соединение из :mod:`app.core.db_pool` — так же, как любая
другая запись приложения.
"""

from __future__ import annotations

import time

from PySide6.QtCore import (
    QEventLoop,
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import QProgressDialog, QWidget

from app.core import db_pool, db_write
from app.ui_qt.theme import Theme


class _WriteSignals(QObject):
    finished = Signal(object)
    failed = Signal(object)


class _WriteWorker(QRunnable):
    """Выполняет запись с повторами; виджетов и Qt-окон здесь нет."""

    def __init__(
        self,
        action,
        base_path: str,
        signals: _WriteSignals,
    ) -> None:
        super().__init__()
        self._action = action
        self._base_path = base_path
        self._signals = signals

    def run(self) -> None:
        try:
            try:
                result = db_write.write_with_retry(
                    self._action, base_path=self._base_path
                )
            except BaseException as exc:  # noqa: BLE001 — иначе окно ожидания замрёт
                # Ловим и BaseException: если сигнал не уйдёт, модальное окно
                # «Ждём базу» останется на экране навсегда.
                self._signals.failed.emit(exc)
            else:
                self._signals.finished.emit(result)
        finally:
            db_pool.close_thread_resources()


def _wait_dialog(parent: QWidget | None, title: str, message: str) -> QProgressDialog:
    dialog = QProgressDialog(message, "", 0, 0, parent)
    dialog.setWindowTitle(title)
    dialog.setCancelButton(None)
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setMinimumWidth(420)
    dialog.setStyleSheet(
        f"QProgressDialog {{ background-color: {Theme.BG_PANEL}; }}"
        f"QLabel {{ color: {Theme.TEXT_PRIMARY}; font-size: "
        f"{Theme.FONT_SIZE_BODY}px; }}"
        f"QProgressBar {{ border: 1px solid {Theme.BORDER}; border-radius: 6px;"
        f" background: {Theme.BG_BASE}; height: 10px; }}"
        f"QProgressBar::chunk {{ background-color: {Theme.PRIMARY};"
        " border-radius: 5px; }}"
    )
    dialog.setLabelText(message)
    return dialog


def run_db_write(
    parent: QWidget | None,
    message: str,
    action,
    *,
    base_path: str = "",
    title: str = "Запись в базу",
) -> tuple[bool, object]:
    """Выполняет ``action`` в фоне, показывая модальное окно ожидания.

    Возвращает ``(успех, результат | исключение)``. Текст ошибки показывает
    вызывающий код: он знает, что именно не удалось (удалить навык, сохранить
    записи), и может подставить :func:`app.core.db_write.explain`.

    Окно не закрывается само по таймауту и не показывает кнопку «Отмена»:
    прервать ``commit`` на SMB нельзя, а бросить транзакцию посередине хуже,
    чем подождать. Прогресс-бар в режиме «непрерывно» показывает, что
    программа жива.
    """
    dialog = _wait_dialog(parent, title, message)
    started = time.monotonic()

    # Счётчик секунд: без него окно с бегущей полоской не отличить от
    # зависшего приложения, а на шаре ожидание бывает долгим.
    ticker = QTimer(dialog)
    ticker.setInterval(1000)

    def _tick() -> None:
        seconds = int(time.monotonic() - started)
        if seconds < 3:
            return
        text = (
            f"{message}\n\nЖдём базу: {seconds} с. Прерывать запись нельзя — "
            "данные уже уходят на сервер."
        )
        if seconds >= 120:
            text += (
                "\nЕсли ожидание затянулось, скорее всего, потеряна связь с "
                "файловым сервером: закройте программу и запустите снова. "
                "Незавершённая запись при этом откатится сама."
            )
        dialog.setLabelText(text)

    ticker.timeout.connect(_tick)

    signals = _WriteSignals()
    loop = QEventLoop()
    outcome: dict[str, object] = {}

    def _on_finished(result: object) -> None:
        outcome["result"] = result
        loop.quit()

    def _on_failed(exc: object) -> None:
        outcome["error"] = exc
        loop.quit()

    signals.finished.connect(_on_finished)
    signals.failed.connect(_on_failed)

    dialog.show()
    ticker.start()
    QThreadPool.globalInstance().start(
        _WriteWorker(action, base_path, signals)
    )
    try:
        loop.exec()
    finally:
        ticker.stop()
        dialog.close()
        dialog.deleteLater()

    if "error" in outcome:
        return False, outcome["error"]
    return True, outcome.get("result")


__all__ = ["run_db_write"]
