import os
import sys
import threading
import time

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PACKAGE_DIR not in sys.path:
    sys.path.insert(0, PACKAGE_DIR)

os.environ.setdefault("MPLBACKEND", "QtAgg")

from app import _state
from app.core import db_guard, db_pool
from app.core import settings_repo, tasks_repository, test_history_repo  # noqa: F401
from app.core import settings_snapshot
from app.core import single_instance
from app.core.app_paths import read_set_txt, resource_path
from app.core.data_manager import read_students_from_db  # noqa: F401
from app.core.schema import DbBusy, ensure_full_schema
from app.core.subject_profile import load_subject_profile
from app.core.utils import Utils
from app.ui_qt import gui_metrics
from app.version import APP_VERSION

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QTimer,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QFont, QIcon

from app.ui_qt.first_run import ensure_first_run
from app.ui_qt.theme import Theme
from app.ui_qt.main_window import MainWindow
from app.ui_qt.design import tooltips
from app.ui_qt.design.focus import remove_focus_rectangles
from app.ui_qt.design.native import (
    apply_native_theme,
    install_window_title_filter,
)
from app.ui_qt.design.widgets import (
    install_window_fit_filter,
    maximize_window,
)
from app.ui_qt.window_focus import bring_to_front

#: Флаг, который ставит установщик обновления перед запуском новой копии
#: (см. :mod:`app.core.program_sync` и :func:`app.core.self_update.relaunch`).
RESTART_ENV = "OFFLINEOGE_UPDATE_RESTART"


class _DbGuardNotifier(QObject):
    """Мост «фоновый поток сторожа базы → поток Qt».

    Сторож вызывает :func:`db_guard.set_notifier`-callback из своего потока, а
    виджеты Qt живут в главном потоке: показывать окно оттуда нельзя. Сигнал,
    испущенный из чужого потока, встаёт в очередь событий объекта-владельца и
    выполняется уже в главном потоке.
    """

    message = Signal(str, str)

    #: Не чаще одного тоста за этот интервал. Сторож в цикле повторяет
    #: предупреждение про одну и ту же зависшую запись, и без ограничения
    #: экран был бы засыпан одинаковыми сообщениями.
    MIN_TOAST_INTERVAL_MS = 5000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._window = None
        self._last_toast = 0.0
        # Явная очередь: emit из фонового потока не должен исполняться на месте.
        self.message.connect(self._on_message, Qt.ConnectionType.QueuedConnection)

    def notify(self, title: str, message: str) -> None:
        """Callback сторожа; вызывается из его фонового потока."""
        self.message.emit(title, message)

    def attach_window(self, window) -> None:
        """Привязывает главное окно, когда оно уже создано."""
        self._window = window

    @Slot(str, str)
    def _on_message(self, title: str, message: str) -> None:
        # Уже главный поток. Пока окна нет, показывать нечего: сторож всё
        # равно пишет это сообщение в журнал ошибок сам.
        window = self._window
        if window is None:
            return
        now = time.monotonic()
        if now - self._last_toast < self.MIN_TOAST_INTERVAL_MS / 1000.0:
            return
        self._last_toast = now
        try:
            window.show_toast(f"{title}: {message}", 6000)
        except RuntimeError:
            # Окно уже уничтожено (выход из программы) — снимаем ссылку.
            self._window = None


_guard_notifier: _DbGuardNotifier | None = None


def _install_guard_notifier() -> _DbGuardNotifier:
    """Создаёт мост сообщений сторожа и подписывает его ровно один раз.

    Вызывается в главном потоке после ``QApplication``: объект с сигналом
    обязан жить в том же потоке, где пойдут слоты.
    """
    global _guard_notifier
    if _guard_notifier is None:
        _guard_notifier = _DbGuardNotifier()
        db_guard.set_notifier(_guard_notifier.notify)
    return _guard_notifier


def _start_startup_backup() -> None:
    """Запускает суточную копию базы и проверку целостности отдельным потоком.

    Копирование и ``quick_check`` читают весь файл (на сетевой папке — секунды),
    поэтому в потоке интерфейса этого делать нельзя. Поток daemon: незавершённая
    копия не должна задерживать закрытие программы.

    Если проверка нашла повреждение, об этом нужно сказать пользователю: без
    сообщения главный экран просто покажет «Нет данных», и причину никто не
    узнает.
    """
    from app.core import backup

    def _worker() -> None:
        try:
            result = backup.run_startup_maintenance(_state.filepath)
        except Exception as exc:  # noqa: BLE001 — копия не важнее запуска
            print(f"[backup] обслуживание не выполнено: {exc}")
            return
        integrity = str(result.integrity or "").strip()
        if not integrity or integrity.lower() == "ok":
            return
        try:
            from app.core import error_log

            error_log.write(f"Проверка целостности базы: {integrity}")
        except Exception:  # noqa: BLE001 — журнал не важнее запуска
            pass
        first_line = integrity.splitlines()[0][:200]
        _install_guard_notifier().notify(
            "Повреждение базы данных",
            "Проверка целостности базы нашла ошибки: часть данных и графиков "
            f"может не открываться ({first_line}). Сообщите администратору.",
        )

    threading.Thread(target=_worker, name="startup-backup", daemon=True).start()


def _probe_busy(filepath: str) -> bool:
    """Быстро проверяет, занята ли база записью. Исключений не бросает."""
    if not filepath:
        return False
    try:
        # 3 с, а не 1,2: соседняя копия может как раз завершать короткую
        # запись. За это время она успевает отпустить замок, и клиент не
        # уходит в безопасный режим с таймаутами 1 с.
        return bool(
            db_guard.probe_lock(filepath, timeout=3.0, write=False).locked
        )
    except Exception:  # noqa: BLE001 — проба не должна мешать запуску
        return False


def _safe_mode_settings(filepath: str) -> None:
    """Настройки для безопасного режима, когда базу не прочитать.

    Сначала берём локальный снимок последнего успешного запуска, иначе
    вычисляем учебный год по календарю (граница — 1 сентября). Пустой год
    раньше приводил к тому, что все разделы показывали данные всех лет.
    """
    snapshot = settings_snapshot.load_for(filepath)
    year = str(snapshot.get("current_academic_year") or "").strip()
    if not year:
        year = settings_repo.academic_year_for_date()
    _state.current_academic_year = year

    start = str(snapshot.get("graph_start_date") or "").strip()
    end = str(snapshot.get("graph_end_date") or "").strip()
    if not start or not end:
        try:
            start, end = settings_repo.academic_year_to_date_range(year)
        except (TypeError, ValueError):
            start, end = "2022-09-01", "2026-12-31"
    _state.GRAPH_START_DATE, _state.GRAPH_END_DATE = start, end

    for attr, key in (
        ("current_school", "current_school"),
        ("subject_name", "subject_name"),
    ):
        value = str(snapshot.get(key) or "").strip()
        if value and not str(getattr(_state, attr, "") or "").strip():
            setattr(_state, attr, value)

    try:
        task_count = int(snapshot.get("max_tasks") or 0)
    except (TypeError, ValueError):
        task_count = 0
    if task_count > 0:
        _state.max_tasks = task_count


def _remember_settings(filepath: str) -> None:
    """Сохраняет снимок настроек для следующего безопасного режима."""
    try:
        settings_snapshot.save_for(
            filepath,
            {
                "current_academic_year": getattr(_state, "current_academic_year", ""),
                "graph_start_date": getattr(_state, "GRAPH_START_DATE", ""),
                "graph_end_date": getattr(_state, "GRAPH_END_DATE", ""),
                "current_school": getattr(_state, "current_school", ""),
                "subject_name": getattr(_state, "subject_name", ""),
                "max_tasks": getattr(_state, "max_tasks", 0),
            },
        )
    except Exception:  # noqa: BLE001 — снимок не важнее запуска
        pass


def _bootstrap_state(*, probe_busy: bool = True):
    fp = read_set_txt()
    _state.filepath = os.path.normpath(fp) if fp else ""
    if not _state.filepath:
        print("[Qt] Папка данных не задана — мастер настройки не завершён.")
        return

    # Заявки «кто пишет» и проба занятости — до чтения настроек. На занятой
    # базе старт не должен ждать 15 секунд на каждый запрос: окно открывается
    # в безопасном режиме, а настройки подтянутся, когда база освободится.
    db_guard.set_lease_base(_state.filepath, version=APP_VERSION)
    # Фоновая проба уже подтвердила освобождение: повторять её здесь нельзя,
    # иначе обработчик результата снова заблокирует поток Qt на время таймаута.
    busy = _probe_busy(_state.filepath) if probe_busy else False
    _state.db_busy = busy
    _state.db_busy_checked = time.monotonic()
    db_pool.set_degraded(busy)
    if busy:
        print("[Qt] база занята: безопасный режим, год и период из снимка")
        _safe_mode_settings(_state.filepath)
        try:
            _state.utils = Utils(_state.filepath)
        except Exception as exc:  # noqa: BLE001 — без Utils окно всё равно нужно
            print(f"[Qt] Utils не создан: {exc}")
        return

    # Один SELECT всей таблицы settings вместо десятка соединений с
    # базой во время старта. Кэш снимается после создания главного окна.
    try:
        settings_repo.preload_settings(_state.filepath)
    except Exception as exc:
        print(f"[Qt] настройки не предзагружены: {exc}")

    # Год нужен и графику, и спискам учеников. Пустой год означает «все
    # годы» во всех фильтрах, поэтому запасной вариант — по календарю.
    try:
        year = settings_repo.get_current_academic_year(_state.filepath)
    except Exception as exc:
        print(f"[Qt] учебный год не прочитан: {exc}")
        year = ""
    year = str(year or "").strip() or settings_repo.academic_year_for_date()
    _state.current_academic_year = year
    try:
        default_start, default_end = settings_repo.academic_year_to_date_range(year)
    except (TypeError, ValueError):
        default_start, default_end = "2022-09-01", "2026-12-31"

    try:
        sd = settings_repo.get_date_range(
            _state.filepath,
            default_start=default_start,
            default_end=default_end,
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
    except DbBusy as e:
        # База занята между пробой и миграцией: переходим в безопасный
        # режим, чтобы не ждать 15 секунд на каждую таблицу.
        print(f"[schema] база занята: {e}")
        _state.db_busy = True
        db_pool.set_degraded(True)
    except Exception as e:
        print(f"[schema] {e}")

    # Журнал живёт в отдельной logs.db. При первом запуске новой версии
    # старые app_log/task_mistakes один раз копируются туда; основная база
    # остаётся нетронутой.
    if _state.filepath and not getattr(_state, "db_busy", False):
        try:
            from app.core import log_repo

            log_repo.init_logs_db(_state.filepath)
        except Exception as exc:  # noqa: BLE001 — журнал не важнее запуска
            print(f"[logs] {exc}")

    # Записи, сохранённые старыми копиями без student_id, остаются «Без
    # имени». Чиним их на старте: если база занята, следующий запуск или фон
    # писателя попробует снова.
    try:
        if _state.filepath and not getattr(_state, "db_busy", False):
            from app.core import history_repair

            repaired = history_repair.repair_missing_students(
                _state.filepath, timeout=2.0
            )
            if repaired:
                print(f"[history] восстановлено записей без ФИО: {len(repaired)}")
    except Exception as exc:
        print(f"[history] {exc}")

    try:
        _state.utils = Utils(_state.filepath)
    except Exception as exc:
        print(f"[Qt] Utils не создан: {exc}")

    try:
        # current_academic_year уже прочитан выше (с запасным вариантом по
        # дате), здесь только остальные настройки.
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

    # Снимок для следующего запуска при занятой базе. Сохраняется после
    # успешного чтения, чтобы в безопасном режиме был именно текущий год.
    _remember_settings(_state.filepath)
    print(f"[Qt] Filepath: {_state.filepath}")


def _apply_theme(app) -> str:
    """Применяет тему этого компьютера к приложению.

    Вызывается после :func:`_bootstrap_state` и строго до создания главного
    окна: окна подставляют цвета в свои стили в момент создания. Тема
    берётся из локального профиля Windows, поверх него учитывается
    назначение администратора для этого компьютера или для всех.
    """
    mode = "light"
    if _state.filepath:
        try:
            from app.core import theme_state

            mode = theme_state.effective(_state.filepath).mode
        except Exception as exc:  # noqa: BLE001 — тема не важнее запуска
            print(f"[Qt] тема не прочитана: {exc}")

    from app.ui_qt.theme_switch import apply_theme

    mode = apply_theme(app, mode)
    print(f"[Qt] тема: {mode}")
    return mode


def _create_app():
    """Создаёт QApplication и применяет шрифт/тему до первого окна."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(sys.argv)

    # Иконка окна и панели задач. В exe она уже встроена, но Qt берёт
    # значок из QApplication: без этого в заголовке окна остаётся пустой
    # квадрат, хотя у файла иконка есть.
    icon_path = resource_path("chart.ico")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    _compute_scale()
    # Любое окно, открытое позже, не должно оказаться больше рабочей
    # области — особенно на 10-дюймовых экранах 1024×600.
    install_window_fit_filter(app)

    font = QFont()
    font.setFamilies([Theme.FONT_FAMILY])
    font.setPointSize(Theme.FONT_SIZE_NORMAL)
    app.setFont(font)

    # Заголовок каждого окна и системные диалоги — в цвета темы программы.
    # Здесь тема ещё светлая (по умолчанию): мастер первого запуска и его
    # выбор папки должны выглядеть так же, как остальная программа.
    # До палитры: смена системной схемы не должна её перебить.
    install_window_title_filter(app)
    apply_native_theme(app)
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
    gui_metrics.install(app)
    return app


class _DatabaseReleaseWatcher(QObject):
    """Единственная фоновая проба занятости с polling в потоке Qt."""

    # 5 с, а не 15: короткая соседняя запись не должна оставлять полосу
    # «база занята» на весь перерыв между уроками.
    POLL_INTERVAL_MS = 5000
    _probe_finished = Signal(bool)

    def __init__(self, window) -> None:
        super().__init__(window)
        self._window = window
        self._thread: threading.Thread | None = None
        self._stopped = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)
        self._probe_finished.connect(
            self._on_probe_finished, Qt.ConnectionType.QueuedConnection
        )
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)

    def start(self) -> None:
        self._timer.start()

    def _poll(self) -> None:
        if self._stopped or not getattr(_state, "db_busy", False):
            return
        thread = self._thread
        if thread is not None and thread.is_alive():
            # Проба ещё идёт: следующий таймер не создаёт второй поток.
            self._timer.start()
            return
        self._thread = threading.Thread(
            target=self._probe,
            args=(_state.filepath,),
            name="database-release-probe",
            daemon=True,
        )
        self._thread.start()

    def _probe(self, filepath: str) -> None:
        busy = _probe_busy(filepath)
        if self._stopped:
            return
        try:
            self._probe_finished.emit(busy)
        except RuntimeError:
            # Окно и мост уже уничтожены при выходе.
            pass

    @Slot(bool)
    def _on_probe_finished(self, busy: bool) -> None:
        self._thread = None
        if self._stopped or not getattr(_state, "db_busy", False):
            return
        if busy:
            self._timer.start()
            return

        print("[Qt] база освободилась: перечитываю настройки")
        try:
            _bootstrap_state(probe_busy=False)
        except Exception as exc:  # noqa: BLE001 — окно уже открыто
            print(f"[Qt] повторное чтение настроек: {exc}")
        db_pool.set_degraded(bool(getattr(_state, "db_busy", False)))
        if getattr(_state, "db_busy", False):
            # За время перечитывания базу могли занять снова. Не скрываем
            # индикатор и продолжаем polling вместо ложного «освобождено».
            self._timer.start()
            return
        try:
            self._window.show_toast("База освободилась — данные снова доступны", 6000)
        except Exception:  # noqa: BLE001 — тост не важнее работы
            pass
        try:
            self._window.refresh_after_db_release()
        except Exception:  # noqa: BLE001 — окно могло закрыться
            pass

    @Slot()
    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._timer.stop()
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            # Обычная проба ограничена 1,2 с. SMB может не ответить дольше,
            # поэтому поток остаётся daemon и выход не блокируется бесконечно.
            thread.join(timeout=1.5)
        self._thread = None


_database_release_watcher: _DatabaseReleaseWatcher | None = None


def _stop_database_release_watcher() -> None:
    global _database_release_watcher
    watcher, _database_release_watcher = _database_release_watcher, None
    if watcher is not None:
        watcher.stop()


def _watch_database_release(window) -> None:
    """Пока база занята, раз в 5 с проверяет её вне потока Qt.

    Как только блокировка снята, настройки перечитываются, полоса «база
    занята» исчезает, графики обновляются. Одновременно идёт не более одной
    пробы; Qt-объекты создаются и используются только в главном потоке.
    """
    global _database_release_watcher
    if not getattr(_state, "db_busy", False):
        return
    _stop_database_release_watcher()
    _database_release_watcher = _DatabaseReleaseWatcher(window)
    _database_release_watcher.start()


@gui_metrics.measure("qt.run")
def _run_qt(app):
    """Создаёт главное окно в главном потоке (QApplication уже существует)."""
    # Импорт моста в Qt-потоке — QObject создаётся здесь
    from app.ui_qt.bridge import app_bridge  # noqa: F401
    # Импорт редакторов — подключает сигналы моста к слотам
    from app.ui_qt.editors.tasks_editor import _setup_bridge  # noqa: F401
    _setup_bridge()
    from app.ui_qt.editors.skills_editor import _setup_bridge as _setup_skills_bridge  # noqa: F401
    _setup_skills_bridge()

    win = MainWindow()
    # Окно готово принимать сообщения сторожа: до этого момента тостов нет.
    _install_guard_notifier().attach_window(win)
    # Окно построено — дальше настройки читаются напрямую из базы, чтобы
    # не показывать устаревшие значения после изменений в админ-панели.
    settings_repo.clear_preloaded_settings()
    # На 10-дюймовых экранах разворачиваем окно на рабочую область и
    # повторяем это после первого кадра: некоторые оконные менеджеры
    # применяют showMaximized() до окончательного расчёта рамки.
    maximize_window(win)
    QTimer.singleShot(0, win, win.showMaximized)
    # База могла быть занята на старте: ждём её освобождения в фоне.
    _watch_database_release(win)
    # Новая школа может быть создана без списка учеников. Тогда после первого
    # кадра сразу открываем окно добавления: иначе пустую базу не с чем
    # сравнить, и список учеников ищут по админке.
    QTimer.singleShot(1200, win, win.maybe_open_students_setup)
    # После обновления программа запускается из отсоединённого cmd-скрипта:
    # Windows не отдаёт такому процессу передний план, и окно остаётся за тем,
    # из которого программу открывали. Просим фокус повторно, когда окно уже
    # показано (первый кадр, разворот и окончание старта), — иначе запрос
    # приходится на момент, когда дескриптор окна ещё не готов.
    if os.environ.get(RESTART_ENV) == "1":
        for delay_ms in (0, 350, 1200):
            QTimer.singleShot(delay_ms, win, lambda: bring_to_front(win))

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


def _notify_single_instance(title: str, text: str) -> None:
    QMessageBox.warning(None, title, text)


def _shutdown_qt(app) -> None:
    """Останавливает пробы и убирает Qt-объекты до выхода из процесса.

    Иначе Qt-объекты (окна статистики, matplotlib-канвы) разрушаются уже
    после остановки интерпретатора, и на Linux процесс завершается SIGSEGV
    вместо нормального кода возврата.
    """
    _stop_database_release_watcher()
    try:
        app.closeAllWindows()
    except Exception as exc:  # noqa: BLE001 — выход не должен срываться
        print(f"[Qt] окна не закрыты: {exc}")
    for widget in app.topLevelWidgets():
        widget.deleteLater()
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def main(ver=""):
    # Fallback для запуска через ``python -m app.main_qt``: в обычном
    # сценарии сторож уже установлен из start.py до импорта Qt.
    db_guard.install()
    app = _create_app()
    # Мост «сторож → Qt» создаётся в главном потоке сразу после QApplication.
    _install_guard_notifier()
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
        notify=_notify_single_instance,
    ):
        return

    # Мастер первого запуска: без папки данных главное окно не открываем.
    if not ensure_first_run():
        return

    _bootstrap_state()
    # Тема читается из настроек папки данных, поэтому применяется здесь —
    # до создания главного окна.
    _apply_theme(app)
    # Схема уже создана — можно запускать суточную копию фоном, не блокируя старт.
    _start_startup_backup()
    # Версия — от запущенного exe, а не из базы: после обновления база
    # может хранить старое значение.
    _state.vers = f"Версия {ver or APP_VERSION}"

    # QApplication.exec() — главный цикл процесса; Qt живёт в главном потоке.
    _run_qt(app)
    code = app.exec()
    _shutdown_qt(app)
    return code


if __name__ == "__main__":
    main()
