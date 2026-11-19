"""Мгновенная смена светлой и тёмной темы без перезапуска программы.

Виджеты подставляют цвета темы в свои ``setStyleSheet`` в момент создания,
поэтому перекрасить уже нарисованные окна на месте нельзя. Смена темы
пересобирает главное окно с теми же размерами и открытой страницей: это доли
секунды, а не перезапуск процесса.

Порядок важен: сначала переключаются токены :class:`Theme`, затем палитра,
общий QSS и rcParams matplotlib, и только потом создаётся новое окно —
иначе новые виджеты успеют прочитать старые цвета.
"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from app.ui_qt.theme import Theme


def apply_theme(app: QApplication | None = None, mode: str | None = None) -> str:
    """Применяет палитру, общий QSS и стиль графиков под тему ``mode``.

    Возвращает фактическое имя темы: ``light`` или ``dark``.
    """
    app = app or QApplication.instance()
    name = Theme.apply(mode)
    if app is not None:
        app.setPalette(Theme.palette())
        app.setStyleSheet(Theme.qss())
    try:
        from app.ui_qt.design.charts import configure_matplotlib

        configure_matplotlib()
    except Exception as exc:  # noqa: BLE001 — графики не важнее смены темы
        print(f"[theme] стиль графиков не обновлён: {exc}")
    return name


def switch_theme(window, mode: str):
    """Переключает тему и возвращает новое главное окно.

    Старое окно скрывается и удаляется отложенно: вызывать пересборку прямо
    из обработчика клика нельзя — окно удалилось бы из-под собственного
    сигнала. Вызывать через ``QTimer.singleShot(0, ...)``.
    """
    app = QApplication.instance()
    if app is None:
        return window
    target = Theme.normalize_mode(mode)
    if target == Theme.mode:
        return window
    if getattr(window, "_active_test", None) is not None:
        window.show_toast("Сначала завершите тест — потом сменим тему", 5000)
        return window
    if getattr(window, "_cabinet_open", False):
        # Кабинет ученика — это сеанс. После пересборки возвращаемся на
        # главную, а не тащим чужой профиль в новое окно.
        try:
            window.close_cabinet("theme")
        except Exception as exc:  # noqa: BLE001
            print(f"[theme] кабинет не закрыт: {exc}")

    state = _snapshot(window)
    _detach_bridge(window)
    _close_aux_windows(window)
    apply_theme(app, target)
    return _rebuild(window, state)


def _snapshot(window) -> dict:
    """Запоминает то, что переживает пересборку окна."""
    page = "home"
    stacked = getattr(window, "stacked", None)
    if stacked is not None and stacked.currentWidget() is getattr(
        window, "testing_panel", None
    ):
        page = "testing"
    return {
        "geometry": window.geometry(),
        "maximized": window.isMaximized(),
        "page": page,
    }


def _rebuild(old_window, state: dict):
    from app.ui_qt.main_window import MainWindow

    new_window = MainWindow()
    _restore_page(new_window, state["page"])
    if state["maximized"]:
        new_window.showMaximized()
    else:
        new_window.setGeometry(state["geometry"])
        new_window.show()
    _reattach_guard(new_window)
    old_window.hide()
    old_window.deleteLater()
    return new_window


def _restore_page(window, page: str) -> None:
    """Возвращает ту же страницу главного окна."""
    if page != "testing":
        return
    try:
        window.sidebar.set_current("testing")
        window._nav_click("testing")
    except Exception as exc:  # noqa: BLE001 — остаёмся на главной
        print(f"[theme] страница «Тестирование» не восстановлена: {exc}")


def _detach_bridge(window) -> None:
    """Снимает подписку старого окна на мост.

    Окно статистики при закрытии испускает ``charts_refresh``: если старое
    окно ещё подписано, оно запустит перерисовку графиков у себя — ровно
    в момент, когда его скрывают и удаляют.
    """
    try:
        from app.ui_qt.bridge import app_bridge

        app_bridge.charts_refresh.disconnect(window._on_charts_refresh)
    except Exception:  # noqa: BLE001 — подписки могло не быть
        pass


def _close_aux_windows(window) -> None:
    """Закрывает окна статистики и админки: они держат старые цвета."""
    for name in ("_stats_window", "_admin_window"):
        aux = getattr(window, name, None)
        if aux is None:
            continue
        try:
            aux.close()
        except Exception as exc:  # noqa: BLE001
            print(f"[theme] окно {name} не закрыто: {exc}")
        setattr(window, name, None)


def _reattach_guard(window) -> None:
    """Сторож базы показывает тосты в главное окно — переводим на новое."""
    try:
        from app.main_qt import _guard_notifier
    except Exception:  # noqa: BLE001 — сторож не обязателен
        return
    if _guard_notifier is not None:
        _guard_notifier.attach_window(window)


__all__ = ["apply_theme", "switch_theme"]
