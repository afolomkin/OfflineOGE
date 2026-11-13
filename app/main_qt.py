import os
import sys

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PACKAGE_DIR not in sys.path:
    sys.path.insert(0, PACKAGE_DIR)

from app import _state
from app.core import db_guard
from app.core import settings_repo, tasks_repository, test_history_repo  # noqa: F401 — triggers _deps before Qt
from app.core import single_instance
from app.core.app_paths import read_set_txt
from app.core.data_manager import read_students_from_db  # noqa: F401 — triggers _deps before Qt
from app.core.schema import ensure_full_schema
from app.core.subject_profile import load_subject_profile
from app.core.utils import Utils
from app.version import APP_VERSION

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

from app.ui_qt.first_run import ensure_first_run
from app.ui_qt.theme import Theme
from app.ui_qt.main_window import MainWindow
from app.ui_qt.design import tooltips
from app.ui_qt.design.focus import remove_focus_rectangles
from app.ui_qt.design.widgets import (
    install_window_fit_filter,
    maximize_window,
)


def _bootstrap_state():
    fp = read_set_txt()
    _state.filepath = os.path.normpath(fp) if fp else ""
    if not _state.filepath:
        print("[Qt] Папка данных не задана — мастер настройки не завершён.")
    else:
        # Один SELECT всей таблицы settings вместо десятка соединений с
        # базой во время старта. Кэш снимается после создания главного окна.
        try:
            settings_repo.preload_settings(_state.filepath)
        except Exception as exc:
            print(f"[Qt] настройки не предзагружены: {exc}")

    try:
        sd = settings_repo.get_date_range(
            _state.filepath,
            default_start="2022-09-01",
            default_end="2026-12-31",
        )
        if sd:
            _state.GRAPH_START_DATE, _state.GRAPH_END_DATE = sd
    except Exception as exc:
        print(f"[Qt] период графиков не прочитан: {exc}")

    # Схема БД: создаёт недостающие таблицы и колонки, данные не пересоздаются.
    # Резервная копия перед миграцией делается в open_existing_workspace().
    try:
        if _state.filepath:
            ensure_full_schema(_state.filepath)
    except Exception as e:
        print(f"[schema] {e}")

    try:
        _state.utils = Utils(_state.filepath)
    except Exception as exc:
        print(f"[Qt] Utils не создан: {exc}")

    try:
        _state.current_academic_year = settings_repo.get_current_academic_year(
            _state.filepath
        )
        _state.current_school = settings_repo.get_current_school(_state.filepath)
        _state.grade_thresholds = settings_repo.get_grade_thresholds(_state.filepath)
        _state.subject_name = settings_repo.get_subject_name(_state.filepath)
        _state.oge_title = settings_repo.get_oge_title(_state.filepath)
        _state.max_tasks = settings_repo.get_task_count(_state.filepath)
    except Exception as exc:
        print(f"[Qt] настройки предмета не прочитаны: {exc}")

    try:
        _state.subject_profile = load_subject_profile(_state.filepath)
        _state.max_tasks = _state.subject_profile.task_count
    except Exception as e:
        print(f"[subject_profile] {e}")

    print(f"[Qt] Filepath: {_state.filepath}")


def _create_app():
    """Создаёт QApplication и применяет шрифт/тему до первого окна."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(sys.argv)

    _compute_scale()
    # Любое окно, открытое позже, не должно оказаться больше рабочей
    # области — особенно на 10-дюймовых экранах 1024×600.
    install_window_fit_filter(app)

    font = QFont()
    font.setFamilies([Theme.FONT_FAMILY])
    font.setPointSize(Theme.FONT_SIZE_NORMAL)
    app.setFont(font)

    app.setPalette(Theme.palette())
    # Окна (тест, статистика, админка) — отдельные top-level окна. Закрытие
    # любого из них не должно завершать приложение; выход выполняется явно.
    app.setQuitOnLastWindowClosed(False)
    # Рамку фокуса отключаем до QSS: базовым должен остаться нативный стиль.
    remove_focus_rectangles(app)
    app.setStyleSheet(Theme.qss())
    # Подсказки: локальные стили виджетов перекрывают QToolTip из общего QSS,
    # поэтому текст подсказок приводим к читаемому виду глобально.
    tooltips.install(app)
    return app


def _run_qt(app):
    """Создаёт главное окно в главном потоке (QApplication уже существует)."""
    # Импорт моста в Qt-потоке — QObject создаётся здесь
    from app.ui_qt.bridge import app_bridge  # noqa: F401
    # Импорт редакторов — подключает сигналы моста к слотам
    from app.editors.tasks_editor_qt import _setup_bridge  # noqa: F401
    _setup_bridge()
    from app.skills.skills_editor_qt import _setup_bridge as _setup_skills_bridge  # noqa: F401
    _setup_skills_bridge()

    win = MainWindow()
    # Окно построено — дальше настройки читаются напрямую из базы, чтобы
    # не показывать устаревшие значения после изменений в админ-панели.
    settings_repo.clear_preloaded_settings()
    # На 10-дюймовых экранах разворачиваем окно на рабочую область и
    # повторяем это после первого кадра: некоторые оконные менеджеры
    # применяют showMaximized() до окончательного расчёта рамки.
    maximize_window(win)
    QTimer.singleShot(0, win, win.showMaximized)

    # Окно показано — обновление можно считать удачным. Если программа упала
    # раньше, маркер останется и следующий запуск вернёт прошлую сборку.
    try:
        from app.core.update_flow import mark_started_ok

        updated = mark_started_ok()
        if updated:
            win.show_toast(f"Программа обновлена до версии {updated}")
    except Exception as exc:  # noqa: BLE001 — не мешаем запуску
        print(f"[update] подтверждение запуска: {exc}")

    # Досылка результатов, которые не попали в базу при сдаче (база была
    # занята другой копией или пропала сеть).
    try:
        from app.core import result_queue

        result_queue.start_background(
            _state.filepath, os.path.join(_state.filepath, "database.db")
        )
    except Exception as exc:  # noqa: BLE001 — не мешаем запуску
        print(f"[queue] фоновая досылка не запущена: {exc}")

    return app


def _compute_scale():
    """Масштаб относительно 1920×1080 — из геометрии экрана Qt (без Tk)."""
    try:
        screen = QApplication.primaryScreen().geometry()
        scale = min(screen.width() / 1920, screen.height() / 1080)
        _state.SCALE_FACTOR = max(0.7, min(scale, 1.5))
    except Exception:
        _state.SCALE_FACTOR = 1.0


def _confirm_close_all(instances: list[single_instance.InstanceInfo]) -> bool:
    """Диалог второго запуска: закрыть все копии или только это окно."""
    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("OfflineOGE уже запущена")
    box.setText("Программа уже запущена на этом компьютере.")
    details = single_instance.describe_instances(instances)
    info = f"Найдено копий: {len(instances)}."
    if details:
        info += "\n" + details
    info += (
        "\n\nЗакрыть все копии и запустить эту?\n"
        "Копии, которые висят в памяти без окна, тоже будут закрыты."
    )
    box.setInformativeText(info)
    close_btn = box.addButton(
        "Закрыть все копии", QMessageBox.ButtonRole.AcceptRole
    )
    exit_btn = box.addButton(
        "Закрыть это окно", QMessageBox.ButtonRole.RejectRole
    )
    box.setDefaultButton(exit_btn)
    box.exec()
    return box.clickedButton() is close_btn


def _notify_single_instance(title: str, text: str) -> None:
    QMessageBox.warning(None, title, text)


def main(ver=""):
    # Fallback для запуска через ``python -m app.main_qt``: в обычном
    # сценарии сторож уже установлен из start.py до импорта Qt.
    db_guard.install()
    app = _create_app()
    # Qt поднялся — обновлённая сборка рабочая, откатывать её не нужно.
    # Делается до мастера настройки: иначе компьютеры без папки данных
    # откатывали бы нормальное обновление, не дойдя до главного окна.
    try:
        from app.core.update_flow import mark_booted

        mark_booted()
    except Exception as exc:  # noqa: BLE001 — не мешаем запуску
        print(f"[update] отметка запуска: {exc}")
    if not single_instance.ensure_single_instance(
        ver or APP_VERSION,
        confirm=_confirm_close_all,
        notify=_notify_single_instance,
    ):
        return

    # Мастер первого запуска: без папки данных главное окно не открываем.
    if not ensure_first_run():
        return

    _bootstrap_state()
    # Версия — от запущенного exe, а не из базы: после обновления база
    # может хранить старое значение.
    _state.vers = f"Версия {ver or APP_VERSION}"

    # QApplication.exec() — главный цикл процесса; Qt живёт в главном потоке.
    _run_qt(app)
    app.exec()


if __name__ == "__main__":
    main()
