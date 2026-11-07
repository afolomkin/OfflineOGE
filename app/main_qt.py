import os
import sys

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PACKAGE_DIR not in sys.path:
    sys.path.insert(0, PACKAGE_DIR)

from app import _state
from app.core import settings_repo, tasks_repository, test_history_repo  # noqa: F401 — triggers _deps before Qt
from app.core.app_paths import read_set_txt
from app.core.backup import run_startup_maintenance
from app.core.data_manager import read_students_from_db  # noqa: F401 — triggers _deps before Qt
from app.core.schema import SCHEMA_VERSION, ensure_full_schema, schema_version
from app.core.subject_profile import load_subject_profile
from app.core.utils import Utils

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from app.ui_qt.first_run import ensure_first_run
from app.ui_qt.theme import Theme
from app.ui_qt.main_window import MainWindow
from app.ui_qt.design.focus import remove_focus_rectangles


def _bootstrap_state():
    fp = read_set_txt()
    _state.filepath = os.path.normpath(fp) if fp else ""
    if not _state.filepath:
        print("[Qt] Папка данных не задана — мастер настройки не завершён.")

    try:
        _state.vers = settings_repo.get_setting(_state.filepath, "version", "")
    except:
        pass

    try:
        sd = settings_repo.get_date_range(
            _state.filepath,
            default_start="2022-09-01",
            default_end="2026-12-31",
        )
        if sd:
            _state.GRAPH_START_DATE, _state.GRAPH_END_DATE = sd
    except:
        pass

    # Схема БД: создаёт недостающие таблицы и колонки, данные не пересоздаются.
    try:
        if _state.filepath:
            # Копия до миграции: если схема что-то испортит, останется
            # состояние «как было». В обычном запуске — не чаще раза в
            # сутки, поэтому параллельные запуски учеников её не создают.
            # Если миграция действительно предстоит, копия обязательна.
            try:
                pending = schema_version(_state.filepath) < SCHEMA_VERSION
            except Exception:
                pending = False
            _backup = run_startup_maintenance(_state.filepath, force=pending)
            if _backup.created:
                names = ", ".join(os.path.basename(p) for p in _backup.created)
                print(f"[backup] созданы копии: {names}")
            elif _backup.error:
                print(f"[backup] {_backup.error}")
            if _backup.integrity and _backup.integrity != "ok":
                print(f"[backup] проверка целостности: {_backup.integrity}")
            ensure_full_schema(_state.filepath)
    except Exception as e:
        print(f"[schema] {e}")

    try:
        _state.utils = Utils(_state.filepath)
    except:
        pass

    try:
        _state.current_academic_year = settings_repo.get_current_academic_year(
            _state.filepath
        )
        _state.current_school = settings_repo.get_current_school(_state.filepath)
        _state.grade_thresholds = settings_repo.get_grade_thresholds(_state.filepath)
        _state.subject_name = settings_repo.get_subject_name(_state.filepath)
        _state.oge_title = settings_repo.get_oge_title(_state.filepath)
        _state.max_tasks = settings_repo.get_task_count(_state.filepath)
    except:
        pass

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
    screen = QApplication.primaryScreen()
    if screen is not None:
        # availableGeometry учитывает панель задач: окно разворачивается
        # на рабочую область и не перекрывает кнопку «Пуск».
        win.setGeometry(screen.availableGeometry())
    win.showMaximized()

    return app


def _compute_scale():
    """Масштаб относительно 1920×1080 — из геометрии экрана Qt (без Tk)."""
    try:
        screen = QApplication.primaryScreen().geometry()
        scale = min(screen.width() / 1920, screen.height() / 1080)
        _state.SCALE_FACTOR = max(0.7, min(scale, 1.5))
    except Exception:
        _state.SCALE_FACTOR = 1.0


def main(ver=""):
    app = _create_app()

    # Мастер первого запуска: без папки данных главное окно не открываем.
    if not ensure_first_run():
        return

    _bootstrap_state()
    if ver:
        _state.vers = _state.vers or f"Версия {ver}"

    # QApplication.exec() — главный цикл процесса; Qt живёт в главном потоке.
    _run_qt(app)
    app.exec()


if __name__ == "__main__":
    main()
