"""Мгновенная смена светлой, тёмной, розовой и зимней темы без перезапуска.

Виджеты подставляют цвета темы в свои ``setStyleSheet`` в момент создания,
поэтому перекрасить уже нарисованные виджеты нельзя. Смена темы пересобирает
содержимое главного окна (:meth:`MainWindow.rebuild_ui`): само окно — рамка,
размер, заголовок, панель задач — остаётся тем же, меняется только то, что
внутри. Визуально это перерисовка, а не перезапуск. Самостоятельные окна
(админка, статистика, редактор заданий) тоже пересобираются на месте, а не
закрываются: смена темы приходит изнутри админки.

Порядок важен: сначала переключаются токены :class:`Theme`, затем системное
оформление (заголовки окон, диалоги) и палитра, общий QSS и rcParams
matplotlib, и только потом создаётся новое содержимое — иначе новые виджеты
успеют прочитать старые цвета.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.ui_qt.design.native import apply_native_theme
from app.ui_qt.theme import Theme


def apply_theme(app: QApplication | None = None, mode: str | None = None) -> str:
    """Применяет палитру, общий QSS и стиль графиков под тему ``mode``.

    Возвращает фактическое имя темы: ``light`` или ``dark``.
    """
    app = app or QApplication.instance()
    name = Theme.apply(mode)
    if app is not None:
        # Заголовки окон и системные диалоги Windows рисуются по своей схеме:
        # приводим их к теме программы, иначе в светлой теме остаются тёмные.
        # Делается до палитры: смена системной схемы не должна её перебить.
        apply_native_theme(app)
        app.setPalette(Theme.palette())
        app.setStyleSheet(Theme.qss())
    try:
        from app.ui_qt.design.charts import configure_matplotlib

        configure_matplotlib()
    except Exception as exc:  # noqa: BLE001 — графики не важнее смены темы
        print(f"[theme] стиль графиков не обновлён: {exc}")
    return name


def switch_theme(window, mode: str):
    """Переключает тему и пересобирает содержимое окна.

    Окно не пересоздаётся: возвращается тот же объект, что передан.
    Вызывать через ``QTimer.singleShot(0, ...)`` — обработчик кнопки не
    должен пересобирать виджеты из-под собственного сигнала. Если открыт
    модальный диалог, применение откладывается до его закрытия.
    """
    app = QApplication.instance()
    if app is None:
        return window
    target = Theme.normalize_mode(mode)
    if target == Theme.mode:
        return window
    if app.activeModalWidget() is not None:
        # Под открытым модальным диалогом пересобирать окна нельзя: диалог
        # может быть потомком пересобираемого окна и пропадёт вместе с ним,
        # а его цикл событий так и не завершится — программа зависнет или
        # закроется. Ждём, пока диалог закроют, и повторяем.
        QTimer.singleShot(150, window, lambda: switch_theme(window, target))
        return window
    if getattr(window, "_active_test", None) is not None:
        window.show_toast("Сначала завершите тест — потом сменим тему", 5000)
        return window
    if getattr(window, "_cabinet_open", False):
        # Кабинет ученика — это сеанс. После пересборки возвращаемся на
        # главную, а не тащим чужой профиль в новое содержимое.
        try:
            window.close_cabinet("theme")
        except Exception as exc:  # noqa: BLE001
            print(f"[theme] кабинет не закрыт: {exc}")

    _close_aux_windows(window)
    apply_theme(app, target)
    if hasattr(window, "rebuild_ui"):
        window.rebuild_ui()
    _rebuild_aux_windows(app, window)
    return window


def _rebuild_aux_windows(app: QApplication, main_window) -> None:
    """Пересобирает самостоятельные окна, умеющие обновлять себя под тему."""
    for widget in app.topLevelWidgets():
        if widget is main_window:
            continue
        try:
            rebuild = getattr(widget, "rebuild_ui", None)
        except RuntimeError:
            # Окно уже закрыто и удалено из C++ — пересобирать нечего.
            continue
        if not callable(rebuild):
            continue
        try:
            rebuild()
        except Exception as exc:  # noqa: BLE001 — окно не важнее смены темы
            print(f"[theme] окно {type(widget).__name__} не пересобрано: {exc}")


def _close_aux_windows(window) -> None:
    """Закрывает только те окна, которые не умеют пересобраться под тему.

    Окна с ``rebuild_ui`` (админка, статистика, редактор заданий) остаются
    открытыми: их пересоберёт :func:`_rebuild_aux_windows`. Закрывать их
    нельзя — смена темы приходит изнутри админки, и её окно может быть
    родителем модального диалога сохранения.
    """
    for name in ("_stats_window", "_admin_window"):
        aux = getattr(window, name, None)
        if aux is None:
            continue
        try:
            rebuild = getattr(aux, "rebuild_ui", None)
        except RuntimeError:
            # Окно уже закрыто и удалено из C++ — считать нечего.
            setattr(window, name, None)
            continue
        if callable(rebuild):
            continue
        try:
            aux.close()
        except Exception as exc:  # noqa: BLE001
            print(f"[theme] окно {name} не закрыто: {exc}")
        setattr(window, name, None)


__all__ = ["apply_theme", "switch_theme"]
