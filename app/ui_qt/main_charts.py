import os
import json
import socket
import hashlib
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timedelta
from collections import Counter, defaultdict

import numpy as np

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from PySide6.QtWidgets import (
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QPainter, QPixmap

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.db_pool import SCREEN_TIMEOUT, get_connection, read_connection
from app.core.error_log import log_ui_error
from app.ui_qt import gui_metrics
from app.core.subject_profile import current_profile
from app.core.tasks_repository import count_tasks
from app.core.test_history_repo import count_records
from app.ui_qt.design.charts import (
    ChartCard,
    gradient_barh,
    polish_axes,
    show_empty,
    truncate_label,
)
from app.ui_qt.design.flow import ResponsiveGrid
from app.ui_qt.design.widgets import SummaryStrip, page_background
from app.ui_qt.effects import EffectOverlay, load_effect, load_snowman
from app.ui_qt.theme import Theme

from app.stats.data.main_charts import load_chart_records


class _ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, fig):
        super().__init__(fig)
        self._last_draw_size = None
        # Пока панель собирает карточки, промежуточные размеры не рисуются:
        # каждая отрисовка Agg стоит десятки миллисекунд, а при добавлении
        # карточки сетка пересчитывает геометрию у всех соседей.
        self._suspended = False
        # Готовый кадр графика с прошлого запуска: пока данные и размер не
        # менялись, Agg не пересчитывает график — рисуется картинка.
        self._cache_pixmap = None
        self._cache_size = None
        self._cache_file = None
        self._slot = ""
        # Минимумы намеренно маленькие: график должен ужиматься под экран,
        # а не включать прокрутку страницы.
        self.setMinimumSize(120, 60)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: transparent;")

    def draw(self):
        if self._suspended:
            self._last_draw_size = None
            return
        self._last_draw_size = self.size()
        if self._cache_pixmap is not None:
            # Готовый кадр того же порядка по размеру — Agg не нужен.
            return
        super().draw()

    def paintEvent(self, event):  # noqa: N802
        pixmap = self._cache_pixmap
        if pixmap is not None:
            painter = QPainter(self)
            painter.drawPixmap(self.rect(), pixmap)
            return
        super().paintEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        # Кадр снят под прежний размер: небольшое расхождение растягиваем,
        # заметное — выбрасываем и пересчитываем график.
        pixmap = self._cache_pixmap
        if pixmap is not None and self._cache_size is not None:
            old = self._cache_size
            new = event.size()
            if old.width() > 0 and old.height() > 0:
                delta = abs(new.width() - old.width()) / old.width() + abs(
                    new.height() - old.height()
                ) / old.height()
                if delta > CHART_CACHE_TOLERANCE * 2:
                    self._cache_pixmap = None
                    self._cache_file = None
        super().resizeEvent(event)

    def show_cached(self, pixmap, path) -> None:
        """Показать готовый кадр без отрисовки Agg."""
        self._cache_pixmap = pixmap
        self._cache_size = self.size()
        self._cache_file = path
        self._last_draw_size = self.size()
        self.update()

    def store_cache(self, path) -> None:
        """Сохранить текущий кадр для следующего запуска."""
        pixmap = self.grab()
        if _save_pixmap(pixmap, path):
            self._cache_file = path
            self._cache_pixmap = pixmap
            self._cache_size = self.size()


def _create_canvas():
    fig = Figure(figsize=(5.0, 3.0), dpi=100, layout="constrained")
    return fig, _ChartCanvas(fig)


def _cache_path() -> str:
    """Локальный кэш графиков (на диске этого компьютера, не на шаре)."""
    base = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("APPDATA")
        or tempfile.gettempdir()
    )
    return os.path.join(base, "OfflineOGE", "cache", "charts_cache.json")


def _charts_dir() -> str:
    return os.path.join(os.path.dirname(_cache_path()), "charts")


def _load_error_text(exc: BaseException) -> str:
    """Короткий текст заглушки, когда база не читается.

    Первая строка исключения — обычно «database disk image is malformed» или
    «database is locked»: по ней сразу видно, повреждение это или занятость.
    """
    text = str(exc).strip()
    reason = text.splitlines()[0] if text else type(exc).__name__
    return f"База данных не читается\n{reason[:140]}"


#: Версия вида графиков. Меняется вместе с оформлением карточек, чтобы
#: после обновления программы не показывать кадры прошлого дизайна.
#: 3 — ось динамики строится по фактическим тестам (13.10–12.11, а не весь год).
#: 4 — цвета лидеров и средних зависят от темы (в тёмной теме насыщеннее).
CHART_FRAME_VERSION = 4


#: Сколько готовых кадров держим на диске. Кадр весит 40–100 КБ, старые
#: (после изменения базы или размера окна) удаляются по возрасту.
CHART_CACHE_LIMIT = 120
CHART_CACHE_MAX_AGE = 30 * 24 * 3600


def _chart_signature_tag(signature) -> str:
    # Версия отрисовки: при изменении вида графиков увеличить, иначе после
    # обновления программы показывался бы кадр старого дизайна.
    payload = [_render_version(), Theme.mode, list(signature)]
    return hashlib.sha1(
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:10]


def _render_version():
    """Версия отрисовки: ручной номер, время файла и номер сборки.

    Кадр находился только по подписи «база + период», поэтому после
    исправления кода графиков на экране оставался прошлый кадр — ровно это
    случилось с осью динамики. Время файла делает такой кадр недостижимым,
    но в собранной программе ``__file__`` лежит внутри архива и не имеет
    времени правки. Поэтому в подпись входит и номер сборки: после
    обновления старые кадры не должны показываться.
    """
    try:
        stamp = int(os.path.getmtime(__file__))
    except OSError:
        stamp = 0
    try:
        from app.version import APP_BUILD

        build = int(APP_BUILD)
    except Exception:
        build = 0
    return [CHART_FRAME_VERSION, stamp, build]


def _chart_cache_file(signature, slot: str, width: int, height: int, ratio: float) -> str:
    tag = _chart_signature_tag(signature)
    name = f"{slot or 'chart'}-{tag}-{int(width)}x{int(height)}-{float(ratio):.2f}.png"
    return os.path.join(_charts_dir(), name)


#: Допустимое расхождение размера готового кадра. В пределах этих процентов
#: кадр растягивается на canvas: разница в пиксель-два не видна, а повторная
#: отрисовка Agg стоит десятки миллисекунд на график.
CHART_CACHE_TOLERANCE = 0.06


def _find_chart_frame(
    signature, slot: str, width: int, height: int, ratio: float
) -> str:
    """Готовый кадр для этих данных: точный или близкий по размеру.

    Кадр снят под конкретный ``devicePixelRatio``: файл 1x, растянутый на
    экране 2x, выглядит мылом, поэтому ratio обязан совпасть. Кадры без
    ratio в имени (старый формат) совпадением не считаются — они просто
    перерисуются.
    """
    if width <= 0 or height <= 0:
        return ""
    folder = _charts_dir()
    prefix = f"{slot or 'chart'}-{_chart_signature_tag(signature)}-"
    try:
        names = os.listdir(folder)
    except OSError:
        return ""
    best, best_delta = "", None
    for name in names:
        if not name.startswith(prefix) or not name.endswith(".png"):
            continue
        parts = name[len(prefix):-4].split("-")
        if len(parts) < 2:
            continue
        try:
            frame_w, frame_h = (int(part) for part in parts[0].split("x"))
            frame_ratio = float(parts[1])
        except (ValueError, IndexError):
            continue
        if abs(frame_ratio - float(ratio)) > 0.02:
            continue
        delta = abs(frame_w - width) / width + abs(frame_h - height) / height
        if delta > CHART_CACHE_TOLERANCE * 2:
            continue
        if best_delta is None or delta < best_delta:
            best, best_delta = os.path.join(folder, name), delta
    return best


def _load_pixmap(path: str, ratio: float) -> QPixmap | None:
    if not path or not os.path.isfile(path):
        return None
    pixmap = QPixmap(path)
    if pixmap.isNull():
        return None
    pixmap.setDevicePixelRatio(max(1.0, float(ratio)))
    return pixmap


def _save_pixmap(pixmap: QPixmap, path: str) -> bool:
    temporary = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not pixmap.save(temporary, "PNG"):
            raise OSError("PNG не сохранён")
        os.replace(temporary, path)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        return False
    _prune_chart_cache()
    return True


def _prune_chart_cache() -> None:
    """Удаляет старые кадры: кэш не должен расти бесконечно."""
    folder = _charts_dir()
    try:
        entries = [
            entry
            for entry in os.scandir(folder)
            if entry.is_file() and entry.name.endswith(".png")
        ]
    except OSError:
        return
    if len(entries) <= CHART_CACHE_LIMIT:
        deadline = time.time() - CHART_CACHE_MAX_AGE
        for entry in entries:
            try:
                if entry.stat().st_mtime < deadline:
                    os.remove(entry.path)
            except OSError:
                pass
        return
    entries.sort(key=lambda entry: entry.stat().st_mtime)
    for entry in entries[: len(entries) - CHART_CACHE_LIMIT]:
        try:
            os.remove(entry.path)
        except OSError:
            pass


#: Сколько разных дней с тестами ещё рисуем отдельными точками (без нулей
#: между ними). Если дней больше — ось бьётся на равные интервалы.
SPARSE_DAYS_LIMIT = 14


class _ChartData:
    #: Поля, которые нужны панели графиков. Ими же заполняется локальный кэш.
    CACHE_FIELDS = (
        "sol_left", "pct_left", "pct_right", "students",
        "class_names", "class_avgs", "class_test_names", "class_test_counts",
        "skill_names", "skill_values", "dyn_dates", "dyn_counts",
        "theory_names", "theory_counts",
        "total_tasks", "top_student", "top_tests", "total_tests",
    )
    #: Значения, если поле не удалось собрать (сбой базы) — в кэш и из кэша
    #: они попадают как безопасные пустые, а не как ``None``.
    CACHE_DEFAULTS = {
        "sol_left": [], "pct_left": [], "pct_right": [], "students": [],
        "class_names": [], "class_avgs": [], "class_test_names": [],
        "class_test_counts": [], "skill_names": [], "skill_values": [],
        "dyn_dates": [], "dyn_counts": [], "theory_names": [],
        "theory_counts": [], "total_tasks": 0, "top_student": "Нет данных",
        "top_tests": 0, "total_tests": 0,
    }
    # 2 — ось динамики строится по фактическим тестам, а не по всему периоду.
    # 3 — при редких тестах точки ставятся только по дням с тестами.
    CACHE_VERSION = 3

    #: Причина, по которой база не читается (заполняет :meth:`collect`).
    #: Пустая строка — чтение прошло успешно.
    load_error = ""

    def empty_text(self, default: str) -> str:
        """Текст заглушки: при сбое чтения базы важнее причина, а не пустота."""
        return self.load_error or default

    def collect(self):
        self.stats_db = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        # Период из настроек — единственный фильтр по датам. Учебный год
        # больше не сужает выборку, иначе данные внутри периода могли бы
        # пропадать из-за несовпадения поля academic_year.
        self.academic_year = ""
        self.today = datetime.now().date()

        fs, fe = None, None
        if _state.GRAPH_START_DATE:
            try:
                fs = datetime.strptime(_state.GRAPH_START_DATE, "%Y-%m-%d").date()
            except ValueError:
                pass
        if _state.GRAPH_END_DATE:
            try:
                fe = datetime.strptime(_state.GRAPH_END_DATE, "%Y-%m-%d").date()
            except ValueError:
                pass
        self.filter_start, self.filter_end = fs, fe

        range_start = fs or (self.today - timedelta(days=60))
        range_end = fe or self.today
        if range_end < range_start:
            range_start, range_end = range_end, range_start
        mid = range_start + (range_end - range_start) / 2
        self.period_60 = range_start
        self.period_30 = mid
        self.period_end = range_end

        # Кэш на локальном диске: данные графиков пересчитываются только когда
        # меняется файл базы. На сетевой папке чтение истории (1,3 МБ JSON)
        # занимает почти две секунды — при повторном открытии главного экрана
        # этих секунд не будет.
        self._records = []
        self._student_rows = []
        self._active_student_ids = set()
        # Признак сбоя чтения базы: такие данные остаются в памяти, но в
        # локальный кэш не пишутся.
        self._load_failed = False
        # Текст заглушки на случай сбоя: пустой график без причины выглядит
        # как «данных нет», хотя на самом деле база не читается.
        self.load_error = ""
        # Ошибка сборки динамики: график покажет причину, а не пустоту.
        self.dyn_error = ""
        if self._restore_from_cache():
            return

        # Записи читаются один раз в диапазоне, покрывающем фильтры графиков;
        # дальше графики фильтруют их в памяти.
        if self.stats_db and os.path.exists(self.stats_db):
            # В SQL отдаём диапазон, покрывающий все фильтры графиков,
            # чтобы не разбирать JSON задач для записей вне периода.
            sql_to = max(self.filter_end, self.today) if self.filter_end else None
            try:
                self._records = load_chart_records(
                    self.stats_db, self.filter_start, sql_to
                )
            except Exception as ex:
                # Сбой чтения базы: пустые данные нельзя записывать в кэш,
                # иначе главный экран будет показывать «Нет данных», пока
                # не изменится сам файл базы (ключ кэша — его mtime).
                log_ui_error("Не удалось прочитать историю тестов", ex)
                self._records = []
                self._load_failed = True
                self.load_error = _load_error_text(ex)
            try:
                self._student_rows = read_students_from_db(
                    self.stats_db,
                    academic_year=self.academic_year or None,
                    raise_on_error=True,
                )
            except Exception as ex:
                log_ui_error("Не удалось прочитать список учеников для графиков", ex)
                self._student_rows = []
                self._load_failed = True
                self.load_error = _load_error_text(ex)

        self._active_student_ids = self._gather_active_ids()

        self.sol_left, self.pct_left, self.pct_right = [], [], []
        self.students = []
        self.class_names, self.class_avgs = [], []
        self.class_test_names, self.class_test_counts = [], []
        self.skill_names, self.skill_values = [], []
        self.dyn_dates, self.dyn_counts = [], []
        self.theory_names, self.theory_counts = [], []

        self._solutions()
        self._students()
        self._class_averages()
        self._class_skills()
        self._dynamics()
        self._top_bar_stats()
        # Кэш обновляется только по полной выборке: неполные данные со сбоя
        # чтения закэшировались бы под текущим mtime базы и пережили бы её
        # исправление.
        if not self._load_failed:
            self._save_to_cache()

    # ------------------------------------------------------- локальный кэш

    def _cache_key(self):
        try:
            stat = os.stat(self.stats_db)
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = (None, None)
        return [
            os.path.normcase(self.stats_db),
            stamp[0],
            stamp[1],
            str(_state.GRAPH_START_DATE or ""),
            str(_state.GRAPH_END_DATE or ""),
        ]

    def _restore_from_cache(self) -> bool:
        try:
            with open(_cache_path(), "r", encoding="utf-8") as stream:
                payload = json.load(stream)
        except (OSError, ValueError):
            return False
        if not isinstance(payload, dict):
            return False
        if payload.get("version") != self.CACHE_VERSION:
            return False
        if payload.get("key") != self._cache_key():
            return False
        values = payload.get("values")
        if not isinstance(values, dict):
            return False
        if any(name not in values for name in self.CACHE_FIELDS):
            return False
        for name in self.CACHE_FIELDS:
            value = values.get(name)
            if value is None:
                value = self.CACHE_DEFAULTS[name]
            setattr(self, name, value)
        return True

    def _save_to_cache(self) -> None:
        path = _cache_path()
        payload = {
            "version": self.CACHE_VERSION,
            "key": self._cache_key(),
            "values": {
                name: (
                    self.CACHE_DEFAULTS[name]
                    if getattr(self, name, None) is None
                    else getattr(self, name)
                )
                for name in self.CACHE_FIELDS
            },
        }
        temporary = f"{path}.{os.getpid()}.tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(temporary, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False)
            os.replace(temporary, path)
        except (OSError, TypeError, ValueError):
            try:
                os.remove(temporary)
            except OSError:
                pass


    def _records_in_period(self, date_from, date_to):
        if not (date_from or date_to):
            return self._records
        return [
            record
            for record in self._records
            if record.in_period(date_from, date_to)
        ]

    def _gather_active_ids(self):
        if not (self.filter_start or self.filter_end):
            return set()
        active_names = {
            record.fio_full
            for record in self._records_in_period(self.filter_start, self.filter_end)
            if record.fio_full
        }
        if not active_names:
            return set()
        return {
            int(student["id"])
            for student in self._student_rows
            if f"{student['lname']} {student['fname']} {student['och']}".strip()
            in active_names
        }

    def _gather_solutions(self, date_from, date_to):
        records = self._records_in_period(date_from, date_to)
        num_tasks = max(
            (len(record.scores) for record in records),
            default=current_profile().task_count,
        )
        solved, total = [0] * num_tasks, [0] * num_tasks
        for record in records:
            for i, value in enumerate(record.scores):
                if i >= num_tasks or value is None:
                    continue
                total[i] += 1
                if value == 1:
                    solved[i] += 1
        return (
            list(range(1, num_tasks + 1)),
            [round(s / t * 100, 1) if t else 0 for s, t in zip(solved, total)],
        )

    def _solutions(self):
        self.sol_left, self.pct_left = self._gather_solutions(self.period_60, self.period_30)
        _, self.pct_right = self._gather_solutions(self.period_30, self.period_end)

    def _students(self):
        if not self.stats_db:
            return
        records = self._records_in_period(self.filter_start, self.filter_end)
        counts_by_id = Counter(
            record.student_id for record in records if record.student_id
        )
        # Запасной путь для очень старых записей без student_id.
        counts_by_fio = Counter(
            record.fio_full for record in records if record.fio_full
        )
        students = []
        for s in self._student_rows:
            sid = int(s["id"])
            if (self.filter_start or self.filter_end) and sid not in self._active_student_ids:
                continue
            fio_full = f"{s['lname']} {s['fname']} {s['och']}".strip()
            students.append({
                "name": f"{s['lname']} {s['fname']}".strip(),
                "class": s["klass"],
                "avg": float(s["avg"]),
                "count": counts_by_id.get(sid, 0)
                or counts_by_fio.get(fio_full, 0),
                "level": int(s["level"]),
            })
        if students:
            ml = max(s["level"] for s in students) or 1
            mc = max(s["count"] for s in students) or 1
            ma = max(s["avg"] for s in students) or 5.0
            for s in students:
                s["score"] = (s["level"]/ml)*0.5 + (s["count"]/mc)*0.25 + (s["avg"]/ma)*0.25
            students.sort(key=lambda x: x["score"], reverse=True)
        self.students = students

    def _class_averages(self):
        if not self.stats_db:
            return
        class_scores = defaultdict(list)
        for student in self._student_rows:
            klass = str(student.get("klass") or "").strip()
            if not klass:
                continue
            sid = int(student["id"])
            if (self.filter_start or self.filter_end) and sid not in self._active_student_ids:
                continue
            class_scores[klass].append(float(student.get("avg") or 0.0))
        if class_scores:
            avgs = {cls: round(sum(values) / len(values), 2) for cls, values in class_scores.items()}
            keys = sorted(avgs)
            self.class_names = keys
            self.class_avgs = [avgs[k] for k in keys]

        counts = Counter(
            record.klass
            for record in self._records_in_period(self.filter_start, self.filter_end)
            if record.klass
        )
        if counts:
            pairs = sorted(counts.items())
            self.class_test_names = [x[0] for x in pairs]
            self.class_test_counts = [x[1] for x in pairs]

    def _class_skills(self):
        if not self.stats_db:
            return
        classes: dict[str, list[int]] = {}
        for student in self._student_rows:
            sid = int(student["id"])
            if (self.filter_start or self.filter_end) and sid not in self._active_student_ids:
                continue
            klass = str(student.get("klass") or "").strip()
            if klass:
                classes.setdefault(klass, []).append(sid)
        if not classes:
            return

        skills_by_id: dict[int, str] = {}
        try:
            with read_connection(self.stats_db, timeout=SCREEN_TIMEOUT) as conn:
                skills_by_id = {
                    int(sid): raw
                    for sid, raw in conn.execute("SELECT id, skills FROM students")
                }
        except sqlite3.Error as exc:
            log_ui_error("Не удалось прочитать навыки учеников", exc)
            return
        by_class: dict[str, float] = {}
        for klass, ids in classes.items():
            progress = 0.0
            with_skills = 0
            for sid in ids:
                raw = skills_by_id.get(sid)
                if not raw:
                    continue
                try:
                    data = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if not isinstance(data, dict):
                    continue
                active = {}
                for key, value in data.items():
                    try:
                        number = float(value)
                    except (TypeError, ValueError):
                        continue
                    if number > 0:
                        active[key] = number
                if active:
                    progress += sum(active.values()) / len(active) * 100
                    with_skills += 1
            by_class[klass] = progress / with_skills if with_skills else 0
        if by_class:
            pairs = sorted(by_class.items())
            self.skill_names = [x[0] for x in pairs]
            self.skill_values = [x[1] for x in pairs]

    def _dynamics(self):
        if not self.stats_db: return
        try:
            daily = {}
            theory = {}
            dyn_start = self.filter_start or (self.today - timedelta(days=29))
            dyn_end = self.filter_end or self.today
            # Даты фактических тестов: по ним сужается ось графика.
            test_days = []
            for record in self._records:
                if (
                    record.record_date is not None
                    and dyn_start <= record.record_date <= dyn_end
                ):
                    # Ключ — сама дата, а не «дд.мм»: иначе тесты разных лет
                    # с одинаковым днём и месяцем складывались в один столбик.
                    day = record.record_date
                    daily[day] = daily.get(day, 0) + 1
                    test_days.append(day)
                    if record.klass:
                        theory[record.klass] = theory.get(record.klass, 0) + record.theory_total
            # Ось — от первого теста периода до последнего: раньше график
            # тянулся до конца учебного года (31.08) и половина карточки
            # оставалась пустой. Период из настроек остаётся рамкой.
            if test_days:
                dyn_start = max(dyn_start, min(test_days))
                dyn_end = min(dyn_end, max(test_days))
            # Разреженные данные: тестов мало и они стоят отдельными днями.
            # Бакеты тогда дают «равнину» из нулей и график выглядит пустым,
            # поэтому показываем ровно дни с тестами (ось — подписи дат).
            if len(daily) <= SPARSE_DAYS_LIMIT:
                days = sorted(daily)
                dates = [day.strftime("%d.%m") for day in days]
                cnts = [daily[day] for day in days]
            else:
                total_days = (dyn_end - dyn_start).days + 1
                step = max(1, total_days // 10)
                dates, cnts = [], []
                # Бакет — интервал из ``step`` дней: суммируем все дни внутри,
                # иначе теряются все дни кроме первого в каждом интервале.
                for start in range(0, total_days, step):
                    day = dyn_start + timedelta(days=start)
                    total = 0
                    for offset in range(step):
                        moment = day + timedelta(days=offset)
                        if moment > dyn_end:
                            break
                        total += daily.get(moment, 0)
                    # Подпись — начало интервала: по ней видно, откуда бакет.
                    dates.append(day.strftime("%d.%m"))
                    cnts.append(total)
            self.dyn_dates, self.dyn_counts = dates, cnts
            if theory:
                pairs = sorted(theory.items())
                self.theory_names = [x[0] for x in pairs]
                self.theory_counts = [x[1] for x in pairs]
        except Exception as ex:
            # Пустой график без объяснения хуже ошибки: сохраняем причину,
            # её покажет карточка динамики.
            self.dyn_error = str(ex)
            log_ui_error("Не удалось собрать динамику тестов и теории", ex)

    def _top_bar_stats(self):
        self.total_tasks = 0
        self.top_student = "Нет данных"
        self.top_tests = 0
        self.total_tests = 0
        try:
            # Тренажёр считает только задания, которые реально выпадают в тестах.
            self.total_tasks = max(0, count_tasks(_state.filepath, active_only=True))
        except Exception as ex:
            log_ui_error("Не удалось посчитать число заданий", ex)
        if not self.stats_db:
            return
        try:
            counts = Counter(
                record.fio_full
                for record in self._records_in_period(self.filter_start, self.filter_end)
                if record.fio_full
            )
            if counts:
                self.top_student, self.top_tests = max(counts.items(), key=lambda x: x[1])
            self.total_tests = count_records(self.stats_db)
        except Exception as ex:
            log_ui_error("Не удалось собрать показатели главного экрана", ex)


#: Со скольких тестов средний балл считается устойчивым для топа.
TOP_AVG_MIN_TESTS = 2


def top_avg_students(students, limit: int = 5) -> list[dict]:
    """Ученики для графика «Топ учеников (ср. балл)».

    Средний балл по единственному тесту — случайность: такая работа легко
    выводит ученика на первое место, обгоняя тех, кто решил несколько.
    Поэтому берём только учеников с :data:`TOP_AVG_MIN_TESTS` и более
    тестами, а если таких пока нет — всех, чтобы график не был пустым.
    """
    prepared = [
        s
        for s in students or ()
        if int(s.get("count") or 0) >= TOP_AVG_MIN_TESTS
    ] or list(students or ())
    return sorted(prepared, key=lambda x: x["avg"], reverse=True)[:limit]


class ChartPanel(QWidget):
    profile_requested = Signal()
    testing_requested = Signal()
    #: Клик по значку луны/солнца в сводке — переключение темы.
    theme_toggle_requested = Signal()
    #: Данные графиков пересчитаны в фоновом потоке — можно обновить карточки.
    _data_collected = Signal()

    def __init__(self, parent=None, *, data=None, incremental: bool = False):
        super().__init__(parent)
        page_background(self)
        initial_load = data is None
        self.data = data if data is not None else _ChartData()
        # При первой загрузке подпись вычислит refresh(): повторный stat по
        # сетевой папке до запуска фонового чтения здесь не нужен.
        self._data_signature = None if initial_load else self._signature()
        self._incremental = incremental
        self._card_builders: list = []
        self._build_pending = False
        self._building = False
        self._refresh_thread = None
        self._pending_data = None
        self._data_collected.connect(self._apply_pending_data)
        if initial_load:
            # Тот же путь, что и refresh(): даже первый collect с SQL и чтением
            # локального кэша не должен задерживать построение главного окна.
            self.refresh()
        else:
            self._setup_ui()

    @staticmethod
    def _signature():
        """Быстрый признак «данные для графиков не менялись»."""
        path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        try:
            stat = os.stat(path)
            db_part = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            db_part = (None, None)
        # Тема входит в подпись: палитры лидеров и средних у неё разные,
        # и после переключения график перерисовывается.
        return (
            path,
            *db_part,
            _state.GRAPH_START_DATE,
            _state.GRAPH_END_DATE,
            Theme.mode,
        )

    @staticmethod
    def _current_computer_name() -> str:
        """Понятное имя этого компьютера для верхней сводки.

        Берётся только копия имён ``computer_names.json``: главная страница
        не должна ждать базу, которую в этот момент может держать другой
        компьютер. Если переименования нет, показывается системное имя.
        """
        base = getattr(_state, "filepath", "") or ""
        if not base:
            return ""
        try:
            from app.core import computer_names

            real = os.environ.get("COMPUTERNAME") or socket.gethostname()
            if not real:
                return ""
            names = computer_names.cached_names(base)
            return computer_names.lookup(names, real) or real
        except Exception:
            return ""

    def refresh(self):
        signature = self._signature()
        if hasattr(self, "grid") and signature == self._data_signature:
            return
        # Пересчёт читает всю историю тестов (на сетевой папке — секунды),
        # поэтому выполняется в фоновом потоке: окно не замирает.
        thread = self._refresh_thread
        if thread is not None and thread.is_alive():
            return
        self._refresh_thread = threading.Thread(
            target=self._collect_in_background,
            args=(signature,),
            name="chart-refresh",
            daemon=True,
        )
        self._refresh_thread.start()

    def _collect_in_background(self, signature) -> None:
        from app.core.db_pool import close_thread_resources

        error = ""
        try:
            try:
                data = _ChartData()
                data.collect()
            except Exception as ex:
                error = log_ui_error("Не удалось собрать данные графиков", ex)
                data = _ChartData()
                # None не совпадёт со следующей подписью: повторный вход на
                # главную разрешит новую попытку вместо постоянной заглушки.
                signature = None
            self._pending_data = (data, signature, error)
            try:
                self._data_collected.emit()
            except RuntimeError:
                pass
        finally:
            close_thread_resources()

    @gui_metrics.measure("charts.apply")
    def _apply_pending_data(self) -> None:
        pending, self._pending_data = self._pending_data, None
        if pending is None:
            return
        data, signature, error = pending
        # Если карточки ещё строились по одной, прекращаем эту очередь:
        # панель перестроится целиком по свежим данным.
        self._card_builders = []
        self._build_pending = False
        self.data = data
        self._data_signature = signature
        if not hasattr(self, "grid"):
            self._setup_ui()
            created = True
        else:
            self.summary_strip.update_data(self.data)
            self.summary_strip.set_computer_name(self._current_computer_name())
            created = False
        if error:
            self.grid.clear()
            self.grid.addWidget(
                self._error_card(error or "Не удалось собрать данные графиков")
            )
            return
        if created:
            return
        self.grid.clear()
        self._rebuild_cards()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._build_pending and self._card_builders:
            self._build_pending = False
            QTimer.singleShot(0, self._build_next_card)
        overlay = getattr(self, "_effect_overlay", None)
        if overlay is not None:
            overlay.setGeometry(self.rect())
            overlay.start()
            overlay.raise_()
        self._schedule_redraw()

    def hideEvent(self, event):  # noqa: N802
        overlay = getattr(self, "_effect_overlay", None)
        if overlay is not None:
            overlay.stop()
        super().hideEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        overlay = getattr(self, "_effect_overlay", None)
        if overlay is not None:
            overlay.setGeometry(self.rect())
            overlay.raise_()
        self._schedule_redraw()

    def _schedule_redraw(self) -> None:
        # Окно с системной рамкой получает финальный размер уже после показа,
        # и canvas успевает отрисоваться с «схлопнутыми» осями.
        if not hasattr(self, "grid"):
            return
        timer = getattr(self, "_redraw_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(150)
            timer.timeout.connect(self._redraw_canvases)
            self._redraw_timer = timer
        timer.start()

    def _redraw_canvases(self) -> None:
        if self._building:
            return
        for canvas in self.grid.findChildren(_ChartCanvas):
            # resizeEvent matplotlib уже перерисовывает canvas; повторный
            # проход нужен только если размер изменился после последней
            # отрисовки (окно получило финальную геометрию). Готовый кадр
            # подходящего размера берётся с диска — Agg не пересчитывается.
            if canvas._last_draw_size != canvas.size():
                self._paint_canvas(canvas)

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(12)

        self.summary_strip = SummaryStrip(_state.vers or "")
        self.summary_strip.update_data(self.data)
        self.summary_strip.set_computer_name(self._current_computer_name())
        self.start_test_btn = self.summary_strip.add_action(
            "Начать тест", "fa5s.play", kind="primary"
        )
        self.start_test_btn.clicked.connect(
            lambda _checked=False: self.testing_requested.emit()
        )
        self.profile_btn = self.summary_strip.add_action(
            "Мой прогресс", "fa5s.user-graduate", kind="soft"
        )
        self.profile_btn.clicked.connect(
            lambda _checked=False: self.profile_requested.emit()
        )
        # Значок смены темы: только символ, без текста. Луна — включить
        # тёмную, солнце — вернуть светлую. Зимнюю и розовую тему назначает
        # администратор, поэтому снежинки на кнопке нет: быстрая кнопка
        # меняет только светлую и тёмную.
        if Theme.mode == "pink":
            theme_icon, theme_hint = (
                "fa5s.lock",
                "Розовую тему меняет только администратор",
            )
        elif Theme.mode in {"dark", "winter"}:
            theme_icon, theme_hint = "fa5s.sun", "Включить светлую тему"
        else:
            theme_icon, theme_hint = "fa5s.moon", "Включить тёмную тему"
        self.theme_btn = self.summary_strip.add_icon_action(
            theme_icon, theme_hint, kind="secondary"
        )
        self.theme_btn.clicked.connect(
            lambda _checked=False: self.theme_toggle_requested.emit()
        )
        root.addWidget(self.summary_strip)

        # Сетка сама подбирает число колонок и по ширине, и по высоте:
        # при нехватке места карточки ужимаются, а прокрутка не появляется.
        # Прокрутку сюда не ставим: у главной страницы все графики должны
        # быть видны сразу, без перемотки.
        self.grid = ResponsiveGrid(
            min_column_width=380,
            spacing=18,
            max_columns=3,
            min_row_height=120,
        )
        root.addWidget(self.grid, 1)
        if self._incremental:
            self._start_incremental_cards()
        else:
            self._rebuild_cards()

        # Прозрачный слой поверх карточек: снег, бабочки, солнышко или «барби».
        # Мышь он не перехватывает, поэтому кнопки и графики остаются рабочими.
        self._effect_overlay = EffectOverlay(
            self,
            load_effect(getattr(_state, "filepath", "")),
            load_snowman(getattr(_state, "filepath", "")),
        )
        self._effect_overlay.setGeometry(self.rect())
        self._effect_overlay.raise_()
        if self.isVisible():
            self._effect_overlay.start()

    def set_effect(self, effect: str) -> None:
        """Меняет эффект на уже открытом дашборде."""
        overlay = getattr(self, "_effect_overlay", None)
        if overlay is not None:
            overlay.set_effect(effect)
            overlay.raise_()

    def reload_effect(self) -> None:
        """Перечитывает эффект и режим Деда Мороза из общей базы."""
        path = getattr(_state, "filepath", "")
        self.set_effect(load_effect(path))
        overlay = getattr(self, "_effect_overlay", None)
        if overlay is not None:
            overlay.set_snowman(load_snowman(path))

    @gui_metrics.measure("charts.rebuild")
    def _rebuild_cards(self):
        self._begin_build()
        try:
            for card in (
                self._build_solutions(),
                self._build_top_rating(),
                self._build_class_averages(),
                self._build_skills(),
                self._build_top_avg(),
                self._build_dynamics(),
            ):
                self.grid.addWidget(card)
        finally:
            self._end_build()
        # Новые карточки могли подняться выше слоя — возвращаем эффект наверх.
        overlay = getattr(self, "_effect_overlay", None)
        if overlay is not None:
            overlay.raise_()

    def _begin_build(self) -> None:
        """Собираем карточки без промежуточных отрисовок.

        Каждая отрисовка Agg занимает десятки миллисекунд, а добавление
        карточки в сетку меняет геометрию у соседей — без этой паузы
        один экран рисуется по три-четыре раза на график.
        """
        self._building = True
        self.setUpdatesEnabled(False)

    def _end_build(self) -> None:
        self._building = False
        self.setUpdatesEnabled(True)
        visible = self.isVisible()
        for canvas in self.grid.findChildren(_ChartCanvas):
            canvas._suspended = False
            if not visible:
                continue
            self._paint_canvas(canvas)
        if not visible:
            self._schedule_redraw()

    def _paint_canvas(self, canvas: _ChartCanvas, *, allow_near: bool = True) -> None:
        """Готовый кадр с диска или одна отрисовка Agg с сохранением кадра."""
        if canvas.width() <= 0 or canvas.height() <= 0:
            canvas.draw()
            return
        ratio = canvas.devicePixelRatioF() or 1.0
        frame = ""
        if allow_near:
            frame = _find_chart_frame(
                self._data_signature,
                canvas._slot,
                canvas.width(),
                canvas.height(),
                ratio,
            )
        cached = _load_pixmap(frame, ratio) if frame else None
        if cached is not None:
            canvas.show_cached(cached, frame)
            return
        canvas.draw()
        canvas.store_cache(
            _chart_cache_file(
                self._data_signature,
                canvas._slot,
                canvas.width(),
                canvas.height(),
                ratio,
            )
        )

    def _start_incremental_cards(self) -> None:
        """Строить графики по одному, возвращая управление циклу событий.

        Пока панель не видна (учитель уже ушёл на «Тестирование»), очередь
        приостанавливается и не отнимает процессор у других страниц.
        """
        self._card_builders = [
            self._build_solutions,
            self._build_top_rating,
            self._build_class_averages,
            self._build_skills,
            self._build_top_avg,
            self._build_dynamics,
        ]
        self._begin_build()
        QTimer.singleShot(0, self._build_next_card)

    def _build_next_card(self) -> None:
        if not self._card_builders:
            self._build_pending = False
            self._end_build()
            return
        if not self.isVisible():
            self._build_pending = True
            return
        builder = self._card_builders.pop(0)
        try:
            card = builder()
        except Exception as exc:  # noqa: BLE001 — одна карточка не должна ломать экран
            message = log_ui_error(
                "Не удалось построить график статистики", exc, show=True
            )
            card = self._error_card(message)
        if card is not None:
            self.grid.addWidget(card)
            overlay = getattr(self, "_effect_overlay", None)
            if overlay is not None:
                overlay.raise_()
        QTimer.singleShot(0, self._build_next_card)

    def _error_card(self, text: str):
        """Карточка-заглушка: видно, что график не построен, и почему."""
        card, fig, _ = self._card("График недоступен", "fa5s.exclamation-triangle")
        show_empty(fig.add_subplot(111), text or "Не удалось построить график")
        return card

    def _card(self, title, icon, slot="", subtitle=""):
        card = ChartCard(title, icon, subtitle=subtitle, elevated=True)
        card.setMinimumHeight(0)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        fig, canvas = _create_canvas()
        canvas._suspended = self._building
        canvas._slot = slot
        card.addWidget(canvas, 1)
        return card, fig, canvas

    # ------------------------------------------------------------------ #
    def _build_solutions(self):
        d = self.data
        card, fig, _ = self._card("Решаемость заданий", "fa5s.chart-bar", "solutions")
        ax = fig.add_subplot(111)
        if not d.sol_left or (not any(d.pct_left) and not any(d.pct_right)):
            show_empty(ax, d.empty_text("Нет данных за выбранный период"))
            return card

        x = np.arange(len(d.sol_left))
        width = 0.38
        label_left = f"{d.period_60.strftime('%d.%m')}–{d.period_30.strftime('%d.%m')}"
        label_right = f"{d.period_30.strftime('%d.%m')}–{d.period_end.strftime('%d.%m')}"
        ax.bar(
            x - width / 2, d.pct_left, width,
            color=Theme.CHART_PERIOD_LEFT, edgecolor="none", label=label_left,
        )
        ax.bar(
            x + width / 2, d.pct_right, width,
            color=Theme.CHART_PERIOD_RIGHT, edgecolor="none", label=label_right,
        )
        step = max(1, (len(x) + 11) // 12)
        ax.set_xticks(x[::step])
        ax.set_xticklabels([str(v) for v in d.sol_left[::step]], fontsize=8)
        ax.set_ylim(0, 120)
        ax.set_ylabel("Решаемость, %", fontsize=9)
        ax.legend(fontsize=8, loc="upper right", frameon=False, ncol=2)
        polish_axes(ax)
        return card

    def _build_top_rating(self):
        d = self.data
        card, fig, _ = self._card("Топ учеников (рейтинг)", "fa5s.trophy", "rating")
        ax = fig.add_subplot(111)
        students = d.students[:5]
        if not students:
            show_empty(ax, d.empty_text("Нет данных об учениках"))
            return card

        ordered = list(reversed(students))
        names = [truncate_label(s["name"], 18) for s in ordered]
        scores = [s["score"] for s in ordered]
        colors = [
            Theme.CHART_LEADERS[(len(ordered) - 1 - i) % len(Theme.CHART_LEADERS)]
            for i in range(len(ordered))
        ]
        bars = gradient_barh(
            ax,
            range(len(ordered)),
            scores,
            height=0.66,
            colors=colors,
            darken=0.3,
        )
        ax.set_yticks(range(len(ordered)))
        ax.set_yticklabels(names, fontsize=8)
        top = max(scores) if scores else 0
        ax.set_xlim(0, top * 1.9 if top else 1)
        for bar, student in zip(bars, ordered):
            ax.text(
                bar.get_width() + (top * 0.02 if top else 0.01),
                bar.get_y() + bar.get_height() / 2,
                f"{student['score']:.2f} · ур.{student['level']} · {student['count']} тест.",
                va="center", fontsize=8, color=Theme.TEXT_SECONDARY,
            )
        polish_axes(ax, grid_axis="x")
        ax.tick_params(axis="x", labelbottom=False)
        ax.spines["bottom"].set_visible(False)
        return card

    def _build_class_averages(self):
        d = self.data
        card, fig, _ = self._card("Классы: средний балл и тесты", "fa5s.layer-group", "classes")
        has_avg = bool(d.class_names)
        has_tests = bool(d.class_test_names)

        if not has_avg and not has_tests:
            show_empty(fig.add_subplot(111), d.empty_text("Нет данных по классам"))
            return card

        axes = fig.subplots(2, 1) if has_avg and has_tests else [fig.add_subplot(111)]
        index = 0

        if has_avg:
            ax = axes[index]
            index += 1
            x = range(len(d.class_avgs))
            ax.plot(
                x, d.class_avgs, color=Theme.CHART_LINE_CLASS_AVG,
                linewidth=2.2, marker="o", markersize=5,
                markerfacecolor=Theme.BG_PANEL, markeredgecolor=Theme.CHART_LINE_CLASS_AVG,
                markeredgewidth=1.6,
            )
            ax.fill_between(x, d.class_avgs, alpha=0.12, color=Theme.CHART_LINE_CLASS_AVG)
            for i, value in enumerate(d.class_avgs):
                ax.text(
                    i, value + 0.08, f"{value:.2f}",
                    ha="center", va="bottom", fontsize=8, color=Theme.TEXT_SECONDARY,
                )
            ax.set_xticks(list(x))
            ax.set_xticklabels(d.class_names, fontsize=8)
            ax.set_ylabel("Ср. балл", fontsize=9)
            ax.set_ylim(0, max(d.class_avgs) * 1.28 or 1)
            polish_axes(ax)

        if has_tests:
            ax = axes[index]
            x = range(len(d.class_test_counts))
            ax.plot(
                x, d.class_test_counts, color=Theme.CHART_LINE_CLASS_TESTS,
                linewidth=2.2, marker="o", markersize=5,
                markerfacecolor=Theme.BG_PANEL, markeredgecolor=Theme.CHART_LINE_CLASS_TESTS,
                markeredgewidth=1.6,
            )
            ax.fill_between(x, d.class_test_counts, alpha=0.12, color=Theme.CHART_LINE_CLASS_TESTS)
            top = max(d.class_test_counts) or 1
            for i, value in enumerate(d.class_test_counts):
                ax.text(
                    i, value + top * 0.06, str(value),
                    ha="center", va="bottom", fontsize=8, color=Theme.TEXT_SECONDARY,
                )
            ax.set_xticks(list(x))
            ax.set_xticklabels(d.class_test_names, fontsize=8)
            ax.set_ylabel("Тесты", fontsize=9)
            ax.set_ylim(0, top * 1.3)
            polish_axes(ax)
        return card

    def _build_skills(self):
        d = self.data
        card, fig, _ = self._card("Навыки (успеваемость)", "fa5s.chart-pie", "skills")
        ax = fig.add_subplot(111)
        if not d.skill_names:
            show_empty(ax, d.empty_text("Нет данных о навыках"))
            return card

        positions = list(range(len(d.skill_names)))
        colors = [Theme.CHART_SKILLS[i % len(Theme.CHART_SKILLS)] for i in positions]
        bars = ax.bar(positions, d.skill_values, color=colors, edgecolor="none", width=0.64, alpha=0.9)
        for bar, value in zip(bars, d.skill_values):
            ax.text(
                bar.get_x() + bar.get_width() / 2, bar.get_height() + 2,
                f"{value:.0f}%", ha="center", va="bottom",
                fontsize=8, color=Theme.TEXT_SECONDARY,
            )
        ax.set_xticks(positions)
        ax.set_xticklabels(
            [truncate_label(name, 14) for name in d.skill_names],
            fontsize=8,
            rotation=30 if len(positions) > 3 else 0,
            ha="right" if len(positions) > 3 else "center",
        )
        ax.set_ylim(0, 110)
        ax.set_ylabel("Прогресс, %", fontsize=9)
        polish_axes(ax)
        return card

    def _build_top_avg(self):
        d = self.data
        qualified = [
            s for s in d.students
            if int(s.get("count") or 0) >= TOP_AVG_MIN_TESTS
        ]
        subtitle = (
            ""
            if qualified or not d.students
            else "За период у всех меньше 2 работ — показаны все ученики"
        )
        card, fig, _ = self._card(
            "Топ учеников (ср. балл)", "fa5s.star", "top_avg", subtitle
        )
        ax = fig.add_subplot(111)
        students = top_avg_students(d.students)
        if not students:
            show_empty(ax, d.empty_text("Нет данных об учениках"))
            return card

        ordered = list(reversed(students))
        names = [truncate_label(s["name"], 18) for s in ordered]
        values = [s["avg"] for s in ordered]
        colors = [
            Theme.CHART_AVG_COLORS[(len(ordered) - 1 - i) % len(Theme.CHART_AVG_COLORS)]
            for i in range(len(ordered))
        ]
        bars = gradient_barh(
            ax,
            range(len(ordered)),
            values,
            height=0.6,
            colors=colors,
            darken=0.3,
        )
        ax.set_yticks(range(len(ordered)))
        ax.set_yticklabels(names, fontsize=8)
        top = max(values) if values else 5
        ax.set_xlim(0, top * 1.35)
        for bar, student in zip(bars, ordered):
            ax.text(
                bar.get_width() + top * 0.02,
                bar.get_y() + bar.get_height() / 2,
                f"{student['avg']:.2f} · {student['count']} тест.",
                va="center", fontsize=8, color=Theme.TEXT_SECONDARY,
            )
        polish_axes(ax, grid_axis="x")
        ax.tick_params(axis="x", labelbottom=False)
        ax.spines["bottom"].set_visible(False)
        return card

    def _build_dynamics(self):
        d = self.data
        card, fig, _ = self._card("Динамика: тесты по дням, теория по классам", "fa5s.chart-line", "dynamics")
        has_dyn = any(c > 0 for c in d.dyn_counts)
        has_theory = bool(d.theory_names)

        if not has_dyn and not has_theory:
            error = getattr(d, "dyn_error", "")
            if error:
                show_empty(
                    fig.add_subplot(111),
                    "Не удалось построить динамику: " + error,
                )
            else:
                show_empty(fig.add_subplot(111), "Нет активности за выбранный период")
            return card

        axes = fig.subplots(2, 1) if has_dyn and has_theory else [fig.add_subplot(111)]
        index = 0

        if has_dyn:
            ax = axes[index]
            index += 1
            x = range(len(d.dyn_counts))
            ax.plot(
                x, d.dyn_counts, color=Theme.CHART_LINE_DYN_TESTS,
                linewidth=2.2, marker="o", markersize=4,
                markerfacecolor=Theme.BG_PANEL, markeredgecolor=Theme.CHART_LINE_DYN_TESTS,
                markeredgewidth=1.4,
            )
            ax.fill_between(x, d.dyn_counts, alpha=0.16, color=Theme.CHART_LINE_DYN_TESTS)
            top = max(d.dyn_counts) or 1
            for i, value in enumerate(d.dyn_counts):
                if value > 0:
                    ax.text(
                        i, value + top * 0.06, str(value),
                        ha="center", va="bottom", fontsize=7, color=Theme.TEXT_SECONDARY,
                    )
            tick_step = max(1, (len(d.dyn_dates) + 7) // 8)
            ax.set_xticks(list(x)[::tick_step])
            ax.set_xticklabels(d.dyn_dates[::tick_step], fontsize=8)
            ax.set_ylabel("Тесты", fontsize=9)
            ax.set_ylim(0, top * 1.3)
            polish_axes(ax)

        if has_theory:
            ax = axes[index]
            x = range(len(d.theory_counts))
            ax.plot(
                x, d.theory_counts, color=Theme.CHART_LINE_DYN_THEORY,
                linewidth=2.2, marker="s", markersize=4,
                markerfacecolor=Theme.BG_PANEL, markeredgecolor=Theme.CHART_LINE_DYN_THEORY,
                markeredgewidth=1.4,
            )
            ax.fill_between(x, d.theory_counts, alpha=0.16, color=Theme.CHART_LINE_DYN_THEORY)
            top = max(d.theory_counts) or 1
            for i, value in enumerate(d.theory_counts):
                if value > 0:
                    ax.text(
                        i, value + top * 0.06, str(value),
                        ha="center", va="bottom", fontsize=7, color=Theme.TEXT_SECONDARY,
                    )
            ax.set_xticks(list(x))
            ax.set_xticklabels(
                [truncate_label(name, 14) for name in d.theory_names],
                fontsize=8, rotation=25 if len(d.theory_names) > 5 else 0,
                ha="right" if len(d.theory_names) > 5 else "center",
            )
            ax.set_ylabel("Теория", fontsize=9)
            ax.set_ylim(0, top * 1.3)
            polish_axes(ax)
        return card
