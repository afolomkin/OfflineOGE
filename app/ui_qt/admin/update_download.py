"""Фоновая загрузка обновления из интернета для окна настроек.

Скачивание идёт в отдельном потоке: архив бывает на сотни мегабайт, а
интерфейс не должен «зависать» на всё это время. Работа с Qt-виджетами
здесь запрещена — только сигналы в главный поток.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.core import remote_update


class UpdateDownloadSignals(QObject):
    """Сигналы загрузки: прогресс, успех и понятная ошибка."""

    progress = Signal(int, int)
    finished = Signal(object)
    failed = Signal(str)


class _UpdateDownloadTask(QRunnable):
    def __init__(self, url: str, data_dir: str, signals: UpdateDownloadSignals) -> None:
        super().__init__()
        self._url = url
        self._data_dir = data_dir
        self._signals = signals
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = remote_update.download_update(
                self._url,
                self._data_dir,
                progress=lambda done, total: self._signals.progress.emit(
                    int(done), int(total)
                ),
            )
        except remote_update.RemoteUpdateError as exc:
            self._signals.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 — ошибку показывает окно
            self._signals.failed.emit(f"Неожиданная ошибка: {exc}")
        else:
            self._signals.finished.emit(result)


def start_download(
    url: str,
    data_dir: str,
    *,
    on_progress,
    on_finished,
    on_failed,
) -> UpdateDownloadSignals:
    """Запускает загрузку; возвращает объект сигналов (держать живым).

    Вызывающий обязан сохранить возвращённое значение, иначе Qt удалит
    объект сигналов и обработчики перестанут вызываться.
    """
    signals = UpdateDownloadSignals()
    signals.progress.connect(on_progress)
    signals.finished.connect(on_finished)
    signals.failed.connect(on_failed)
    QThreadPool.globalInstance().start(
        _UpdateDownloadTask(url, data_dir, signals)
    )
    return signals


__all__ = ["UpdateDownloadSignals", "start_download"]
