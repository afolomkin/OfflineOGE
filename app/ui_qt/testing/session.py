"""Логика прохождения варианта ОГЭ без привязки к UI.

Модуль повторяет поведение легаси-окна ``OgeVariantWindow``, но не содержит
Tkinter/PySide6-кода.  Вся работа с БД, сессиями, таймерами, подсчётом баллов
и сохранением результата сосредоточена здесь, поэтому Qt-окно остаётся только
представлением.
"""

from __future__ import annotations

import os
import socket
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime

from app import _state
from app.core import (
    adaptive,
    anti_cheat,
    pending_sessions,
    presence,
    result_queue,
    settings_repo,
    writer_lease,
)
from app.core.db_pool import SCREEN_TIMEOUT, get_connection, read_connection
from app.core.error_log import log_ui_error, write as log_line
from app.core.skill_rules import task_number as slot_task_number
from app.core.subject_profile import current_profile
from app.core.tasks_repository import get_answer_map
from app.core.utils import Utils
from app.testing.compliments import pick_compliment
from app.testing.recommendations import generate_recommendations


import re

_HOMOGLYPHS = str.maketrans(
    "abcehkmoptxy",
    "авсенкмортху",
)
_DECIMAL_COMMA_RE = re.compile(r"^-?\d+,\d+$")


def _normalize_answer(value: object) -> str:
    """Приводит ответ к сравнимому виду.

    Регистр и лишние пробелы не важны, а ``ё`` и ``е`` считаются одной буквой:
    в заданиях встречаются оба написания, и ученик не должен страдать из-за
    того, что набрал слово без точек. Десятичная запятая приводится к точке.
    """
    text = str(value).replace("ё", "е").replace("Ё", "Е")
    cleaned = " ".join(text.split()).lower()
    if _DECIMAL_COMMA_RE.match(cleaned):
        cleaned = cleaned.replace(",", ".")
    return cleaned


def _answers_match(user_value: object, right_value: object) -> bool:
    """Сравнивает ответ ученика с эталоном, прощая типовые опечатки раскладки."""
    right_norm = _normalize_answer(right_value)
    if not right_norm:
        return False
    user_norm = _normalize_answer(user_value)
    if user_norm == right_norm:
        return True
    # Пробелы внутри (например «1 0 1» vs «101») и латинские/кириллические двойники.
    if " " not in right_norm:
        user_compact = user_norm.replace(" ", "")
        if user_compact == right_norm:
            return True
        if user_compact.translate(_HOMOGLYPHS) == right_norm.translate(_HOMOGLYPHS):
            return True
    return user_norm.translate(_HOMOGLYPHS) == right_norm.translate(_HOMOGLYPHS)


class _ComboShim:
    """Минимальная замена Tk-комбобоксу, которую читают легаси-функции."""

    def __init__(self, value: str) -> None:
        self._value = value

    def get(self) -> str:
        return self._value


@dataclass
class TestResult:
    """Всё, что нужно странице результата и просмотру черновиков."""

    grade: int
    total_score: int
    total_tasks: int
    time_str: str
    scores: list[int]
    tasks_payload: dict
    drafts: dict
    test_id: int | None
    compliment: str
    recommendations: list[str]
    theory_available: bool
    student_id: int
    student_fio: str
    klass: str
    variant: str
    test_date: str
    duration_seconds: float
    theory_total: int
    plant_stage: int
    level: int
    images: list[str] = field(default_factory=list)
    drawing_data: dict = field(default_factory=dict)
    per_task_seconds: list[float] = field(default_factory=list)
    theory_used: dict[int, int] = field(default_factory=dict)
    correct_answers: list[str] = field(default_factory=list)
    #: Короткая тренировка: результат пишется с blocked=1 и не идёт в журнал.
    practice: bool = False
    #: Разбор проблемных заданий: ничего не пишется ни в базу, ни в черновики.
    no_save: bool = False
    #: Заголовок режима без сохранения: «Разбор проблемных заданий», «Полный вариант».
    mode_title: str = ""
    #: Заголовок страницы результата для этого режима.
    result_title: str = ""
    #: Флаги самостоятельности: быстрые ответы, теория, уходы из окна.
    anti_cheat: dict = field(default_factory=dict)
    #: Результат не записался сразу: лежит в очереди и доедет в базу фоном.
    queued: bool = False
    #: Очередь тоже недоступна: результат лежит в отложенной сессии ученика.
    queued_local: bool = False

    def draft_review_payload(self) -> dict:
        return {
            "test_id": self.test_id,
            "student_id": self.student_id,
            "student_name": self.student_fio,
            "klass": self.klass,
            "variant_num": self.variant,
            "test_date": self.test_date,
            "total_score": self.total_score,
            "grade": self.grade,
            "tasks": self.tasks_payload,
            "drafts": self.drafts,
        }


class TestSession:
    """Состояние одного прохождения варианта."""

    def __init__(self, pending: dict | None = None, filepath: str | None = None) -> None:
        pending = pending or _state.pending_test_data
        if not pending:
            raise ValueError("Нет данных для начала теста")

        student = [str(x).strip() for x in pending.get("student", [])]
        if len(student) < 4:
            raise ValueError("Некорректные данные ученика")

        self.filepath = filepath or _state.filepath
        self.utils = Utils(self.filepath)
        self.db_path = os.path.join(self.filepath, "database.db")

        self.klass = student[0]
        self.lname = student[1]
        self.fname = student[2]
        self.och = student[3]
        self.variant = student[4] if len(student) > 4 else ""
        self.test_date = student[5] if len(student) > 5 else datetime.now().strftime("%Y-%m-%d")
        self.student_key = f"{self.klass}_{self.lname}_{self.fname}_{self.och}"
        self.student_fio = f"{self.lname} {self.fname} {self.och}".strip()

        profile = current_profile()
        self.task_count = profile.task_count
        self.duration_minutes = profile.duration_minutes
        self.images = [str(x) for x in pending.get("images", [])]
        if not self.images:
            raise ValueError("Для варианта не найдено ни одного задания")
        self.total_tasks = max(1, min(self.task_count, len(self.images)))
        self.images = self.images[: self.total_tasks]

        self.offline_mode = bool(pending.get("offline_mode", False))
        self.practice = bool(pending.get("practice", False))
        # Разбор проблемных заданий: результат не сохраняется никуда.
        self.no_save = bool(pending.get("no_save", False))
        self.mode_title = str(pending.get("mode_title", "") or "")
        self.result_title = str(pending.get("result_title", "") or "")
        #: Личный вариант учителя: его id нужен, чтобы отметить прохождение.
        self.teacher_test_id = str(pending.get("teacher_test_id", "") or "")
        self.teacher_test_title = str(
            pending.get("teacher_test_title", "") or ""
        )
        self.offline_answer_map: dict[str, str] = {
            str(k): str(v) for k, v in pending.get("answer_map", {}).items()
        }

        self.answers = [""] * self.total_tasks
        self.flagged_tasks: set[int] = set()
        self.scores = [0] * self.total_tasks
        self.per_task_seconds = [0.0] * self.total_tasks
        self.theory_used: dict[int, int] = {}
        self.drawing_data: dict[int, list] = {}
        self.backup_drafts: dict[int, list] = {}
        self._seen_index: dict[int, set] = {}
        self.canvas_size: tuple[int, int] = (1000, 700)

        self.theory_total = 0
        self.focus_lost_count = 0
        self.focus_away_seconds = 0.0
        #: Уходы из окна по заданиям: ``{номер: {"count", "seconds"}}``.
        self.focus_by_task: dict[int, dict] = {}
        self.total_spent_before = 0.0
        self.start_time = time.perf_counter()
        self.restored = False
        self.finished = False
        #: Результат не удалось записать сразу — он лежит в очереди и доедет фоном.
        self.queued_result = False
        #: Очередь недоступна: результат лёг в отложенную сессию ученика.
        self.queued_local = False
        # Момент последней удачной записи общей или локальной сессии
        # (``time.time()``), чтобы страховочная копия не затирала более новую.
        self._last_saved_at = 0.0
        self._pending_analytics = None

        self.student_id = 0
        self.level = 0
        self.plant_stage = 0
        self.theory_available = False

        self._active_index: int | None = None
        self._task_started: float | None = None

        self._restore()
        self._load_student_meta()
        self._prepare_state()

        # Данные одноразовые: повторно открыть тот же тест нельзя.
        _state.pending_test_data = None

    # ------------------------------------------------------------------ setup
    def _restore(self) -> None:
        """Подхватывает отложенную сессию, если вариант совпадает.

        Источника два: сетевая отложенная сессия и локальное автосохранение
        этого компьютера. Берём более свежую копию — после обрыва связи или
        выключения питания последние ответы есть только локально.
        """
        if self.no_save:
            # Разбор не должен ни читать, ни затирать чужие черновики.
            _state.task_elapsed_time = {}
            _state.task_start_times = {}
            return
        saved, saved_at = self._load_newest_state()

        if not saved or str(saved.get("variant", "")) != str(self.variant):
            # Свежий тест: не тащим времена из предыдущего прохождения.
            _state.task_elapsed_time = {}
            _state.task_start_times = {}
            return

        self.restored = True
        # Версия на диске соответствует нашему состоянию: страховочная копия
        # при сдаче перезапишет её только если её никто не обновил позже.
        self._last_saved_at = saved_at
        images = list(saved.get("images") or self.images)
        if images:
            self.images = [str(x) for x in images[: self.task_count]]
            self.total_tasks = max(1, min(self.task_count, len(self.images)))
            self.images = self.images[: self.total_tasks]

        answers = list(saved.get("answers") or [])
        self.answers = [str(answers[i]) if i < len(answers) else "" for i in range(self.total_tasks)]
        raw_flags = saved.get("flagged_tasks") or []
        if isinstance(raw_flags, (list, tuple, set)):
            self.flagged_tasks = {
                int(idx)
                for idx in raw_flags
                if isinstance(idx, (int, str))
                and str(idx).isdigit()
                and 0 <= int(idx) < self.total_tasks
            }

        self.theory_total = int(saved.get("theory_total", 0) or 0)
        theory_used = saved.get("theory_used") or {}
        if isinstance(theory_used, dict):
            for key, value in theory_used.items():
                try:
                    self.theory_used[int(key)] = int(value)
                except (TypeError, ValueError):
                    continue
        self.total_spent_before = float(saved.get("total_spent_before", 0) or 0)
        self.focus_lost_count = int(saved.get("focus_lost_count", 0) or 0)
        self.focus_away_seconds = float(
            saved.get("focus_away_seconds", 0) or 0
        )
        self._set_focus_by_task(saved.get("focus_by_task"))

        elapsed = saved.get("elapsed_times") or {}
        self.per_task_seconds = [0.0] * self.total_tasks
        for key, value in elapsed.items():
            try:
                idx = int(key)
                if 0 <= idx < self.total_tasks:
                    self.per_task_seconds[idx] = float(value)
            except (TypeError, ValueError):
                continue

        drawings = saved.get("drawings") or {}
        if isinstance(drawings, dict):
            self.drawing_data = {
                int(k): self._clean_strokes(v)
                for k, v in drawings.items()
                if str(k).isdigit()
            }

        backups = saved.get("backup_drafts") or {}
        if isinstance(backups, dict):
            self.backup_drafts = {
                int(k): self._clean_strokes(v)
                for k, v in backups.items()
                if str(k).isdigit()
            }
        # В старых сессиях архива могло не быть — не теряем текущий рисунок.
        for idx, strokes in self.drawing_data.items():
            self.note_strokes(idx, strokes)

        size = saved.get("canvas_size")
        if isinstance(size, (list, tuple)) and len(size) == 2:
            try:
                w, h = int(size[0]), int(size[1])
                if w > 50 and h > 50:
                    self.canvas_size = (w, h)
            except (TypeError, ValueError):
                pass

    @staticmethod
    def _clean_strokes(raw) -> list:
        strokes = []
        for item in raw or []:
            try:
                values = list(item)
                if len(values) >= 5:
                    x1, y1, x2, y2 = (float(v) for v in values[:4])
                    strokes.append((x1, y1, x2, y2, int(values[4])))
                elif len(values) >= 4:
                    x1, y1, x2, y2 = (float(v) for v in values[:4])
                    strokes.append((x1, y1, x2, y2))
            except (TypeError, ValueError):
                continue
        return strokes

    def _set_focus_by_task(self, raw) -> None:
        """Нормализует уходы по заданиям (восстановление или сдача)."""
        self.focus_by_task = {
            int(slot["task"]): {
                "count": int(slot["count"]),
                "seconds": float(slot["seconds"]),
            }
            for slot in anti_cheat.normalize_focus_tasks(raw)
        }

    def note_strokes(self, index: int, strokes) -> None:
        """Пополняет архив «всё, что когда-либо было на холсте».

        Из этого архива при сдаче вычисляется стёртое: было в архиве, но
        пропало из текущего рисунка.
        """
        if not (0 <= index < self.total_tasks):
            return
        seen = self.backup_drafts.setdefault(index, [])
        known = self._seen_index.get(index)
        if known is None:
            known = {tuple(stroke) for stroke in seen}
            self._seen_index[index] = known
        if not hasattr(self, "_noted_cursor"):
            self._noted_cursor: dict[int, tuple[int, tuple | None]] = {}
        items = strokes or []
        prev_len, prev_last = self._noted_cursor.get(index, (0, None))
        cur_len = len(items)
        if (
            cur_len >= prev_len
            and (prev_len == 0 or tuple(items[prev_len - 1]) == prev_last)
        ):
            tail = items[prev_len:]
        else:
            tail = items
        for stroke in tail:
            item = tuple(stroke)
            if item not in known:
                seen.append(item)
                known.add(item)
        self._noted_cursor[index] = (
            cur_len,
            tuple(items[cur_len - 1]) if cur_len > 0 else None,
        )

    def _load_student_meta(self) -> None:
        self.student_id = 0
        if not os.path.exists(self.db_path):
            return
        try:
            # Данные ученика для экрана теста: короткий экранный таймаут.
            with read_connection(self.db_path, timeout=SCREEN_TIMEOUT) as conn:
                c = conn.cursor()
                try:
                    c.execute(
                        "SELECT id, COALESCE(level, 0), COALESCE(plant_stage, 0) FROM students "
                        "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                        "AND COALESCE(och, '') = ? LIMIT 1",
                        (self.klass, self.lname, self.fname, self.och),
                    )
                    row = c.fetchone()
                except sqlite3.OperationalError:
                    c.execute(
                        "SELECT id, COALESCE(level, 0) FROM students "
                        "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                        "AND COALESCE(och, '') = ? LIMIT 1",
                        (self.klass, self.lname, self.fname, self.och),
                    )
                    row = c.fetchone()
                    if row:
                        row = (row[0], row[1], 0)
            if row:
                self.student_id = int(row[0] or 0)
                self.level = int(row[1] or 0)
                self.plant_stage = int(row[2] or 0)
        except Exception as ex:
            log_ui_error(
                "Не удалось прочитать уровень и стадию растения ученика", ex
            )

        try:
            status, perm = settings_repo.read_int_setting(
                self.filepath, "theory_perm_level"
            )
            if status == "found" and perm is not None:
                self.theory_available = perm >= 0 and self.level <= perm
            elif status == "missing":
                # Каноническое значение по умолчанию — 0: доступ только
                # ученикам уровня 0.
                self.theory_available = self.level <= 0
            else:
                # Сбой чтения настроек не должен открывать теорию.
                self.theory_available = False
        except Exception as ex:
            log_ui_error("Не удалось прочитать доступ к теории", ex)
            self.theory_available = False

    def _prepare_state(self) -> None:
        """Синхронизирует глобальное состояние (его читают легаси-функции)."""
        _state.students_data = []
        _state.class_combobox = _ComboShim(self.klass)
        _state.surname_combobox = _ComboShim(self.lname)
        _state.name_combobox = _ComboShim(self.fname)
        _state.patronymic_combobox = _ComboShim(self.och)

        _state.theory_used_tasks.clear()
        _state.theory_used_tasks.update(
            {int(k): int(v) for k, v in self.theory_used.items()}
        )
        self.theory_used = _state.theory_used_tasks

        _state.skills_updated_flag = False
        _state.total_spent_before = self.total_spent_before
        _state.start_time = self.start_time
        _state.task_elapsed_time = {
            i: self.per_task_seconds[i] for i in range(self.total_tasks)
        }
        _state.task_start_times = {}
        _state.active_task = None
        _state.plant_stage = self.plant_stage
        _state.total_score = 0
        _state.grade = 0
        _state.s = []
        _state.time_prohojdenye = "00:00"

    # ------------------------------------------------------------------ state
    @property
    def active_index(self) -> int | None:
        return self._active_index

    def elapsed_total(self) -> float:
        base = self.total_spent_before
        if self.start_time:
            base += time.perf_counter() - self.start_time
        return max(0.0, base)

    def elapsed_text(self) -> str:
        seconds = int(self.elapsed_total())
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def set_answer(self, index: int, text: str) -> None:
        if 0 <= index < self.total_tasks:
            self.answers[index] = text

    def answer_is_filled(self, index: int) -> bool:
        return bool(self.answers[index].strip()) if 0 <= index < self.total_tasks else False

    def switch_to(self, index: int) -> None:
        """Завершает отсчёт старого задания и запускает новое."""
        if not (0 <= index < self.total_tasks):
            return
        now = time.perf_counter()
        self._accumulate(now)
        self._active_index = index
        self._task_started = now
        _state.active_task = index
        _state.task_start_times[index] = now
        _state.task_elapsed_time = {
            i: self.per_task_seconds[i] for i in range(self.total_tasks)
        }

    def _accumulate(self, now: float | None = None) -> None:
        if self._active_index is None or self._task_started is None:
            return
        now = now or time.perf_counter()
        idx = self._active_index
        if 0 <= idx < self.total_tasks:
            self.per_task_seconds[idx] += max(0.0, now - self._task_started)
            _state.task_elapsed_time[idx] = self.per_task_seconds[idx]
        # Сдвигаем отметку: finish()/save_for_later() вызывают _accumulate()
        # и stop_timer(), и без этого текущее задание учитывалось бы дважды.
        self._task_started = now

    def stop_timer(self) -> None:
        self._accumulate()
        self._active_index = None
        self._task_started = None
        _state.active_task = None

    def set_canvas_size(self, width: int, height: int) -> None:
        if width > 50 and height > 50:
            self.canvas_size = (int(width), int(height))

    # ----------------------------------------------------------------- theory
    def task_number(self, position: int) -> int:
        """Номер задания для позиции в варианте.

        В полном тесте позиция совпадает с номером задания, а в разминке и
        тренировке задания идут вперемешку из разных номеров: номер берём
        из папки файла (``9/9_12.jpg`` → 9). Если папка не числовая —
        остаётся позиция.
        """
        if 0 <= position < len(self.images):
            return self._task_number_for_image(position, self.images[position])
        return position + 1

    def theory_path(self, index: int) -> str | None:
        task_num = self.task_number(index)
        base = os.path.join(self.filepath, "teoriya")
        for ext in (".jpg", ".jpeg", ".png"):
            path = os.path.join(base, f"{task_num}{ext}")
            if os.path.exists(path):
                return path
        return None

    def count_theory_open(self, index: int) -> bool:
        """Учитывает просмотр теории только если материал реально существует."""
        if self.theory_path(index) is None:
            return False
        task_num = self.task_number(index)
        self.theory_total += 1
        self.theory_used[task_num] = int(self.theory_used.get(task_num, 0)) + 1
        _state.theory_used_tasks[task_num] = self.theory_used[task_num]
        return True

    # ------------------------------------------------------------------ saving
    def _session_payload(
        self, *, include_drawings: bool, total_spent: float
    ) -> dict:
        """Данные сессии для ``pending_sessions``.

        ``include_drawings=False`` — облегчённая страховочная копия перед
        записью результата: без рисунков она весит килобайты и не создаёт
        лишнюю нагрузку на сетевую папку.
        """
        payload = {
            "variant": self.variant,
            "date": self.test_date,
            "images": list(self.images),
            "answers": list(self.answers),
            "flagged_tasks": sorted(self.flagged_tasks),
            "elapsed_times": {
                str(i): self.per_task_seconds[i] for i in range(self.total_tasks)
            },
            "theory_total": self.theory_total,
            "theory_used": {str(k): int(v) for k, v in self.theory_used.items()},
            "total_spent_before": total_spent,
            "focus_lost_count": int(self.focus_lost_count),
            "focus_away_seconds": round(float(self.focus_away_seconds), 1),
            "focus_by_task": {
                str(task): {
                    "count": int(slot.get("count", 0) or 0),
                    "seconds": round(float(slot.get("seconds", 0.0) or 0.0), 1),
                }
                for task, slot in sorted(self.focus_by_task.items())
                if isinstance(slot, dict)
            },
            # Личный вариант учителя: без этих полей продолженная сессия
            # стала бы обычным тестом — без письма учителю.
            "teacher_test_id": self.teacher_test_id,
            "teacher_test_title": self.teacher_test_title,
            "canvas_size": list(self.canvas_size),
            "drawings": {},
            "backup_drafts": {},
        }
        if include_drawings:
            payload["drawings"] = {
                str(k): list(v) for k, v in self.drawing_data.items() if v
            }
            payload["backup_drafts"] = {
                str(k): list(v) for k, v in self.backup_drafts.items() if v
            }
        return payload

    def _write_pending(
        self,
        *,
        include_drawings: bool,
        total_spent: float,
        prefer_newest: bool = False,
    ) -> bool:
        """Пишет отложенную сессию. Ошибка записи не прерывает сдачу.

        ``prefer_newest=True`` — страховочная копия перед записью результата:
        файл обновляется (в том числе свежими рисунками), но только если его
        никто не сохранил позже нас. Так сдача с другого компьютера не
        затирается устаревшей копией.
        """
        if self.no_save or self.practice:
            # Разбор и тренировка не трогают отложенную сессию ученика:
            # там может лежать недоделанный полный вариант.
            return False
        try:
            if prefer_newest and max(
                self._pending_saved_at(), self._local_saved_at()
            ) > self._last_saved_at:
                return False
            payload = self._session_payload(
                include_drawings=include_drawings, total_spent=total_spent
            )
            saved = pending_sessions.save_session(
                self.filepath, self.student_key, payload
            )
            if saved:
                self._last_saved_at = time.time()
            return saved
        except Exception as ex:
            log_ui_error("Не удалось сохранить отложенную сессию", ex)
            return False

    def _load_newest_state(self) -> tuple[dict | None, float]:
        """Самая свежая копия хода теста и её ``saved_at``.

        Локальное автосохранение новее сетевого — значит, в общую папку
        писали раньше, чем ученик закончил (обрыв, «Отложить» не нажимали).
        Тогда восстановление берёт локальную копию: рисунки и последние
        ответы есть только там.
        """
        try:
            shared_at = self._pending_saved_at()
        except Exception as ex:
            log_ui_error("Не удалось узнать время отложенной сессии", ex)
            shared_at = 0.0
        try:
            local_at = self._local_saved_at()
        except Exception as ex:
            log_ui_error("Не удалось узнать время локального автосохранения", ex)
            local_at = 0.0

        if local_at and (not shared_at or local_at > shared_at):
            try:
                local = pending_sessions.load_autosave(self.student_key)
            except Exception as ex:
                log_ui_error("Не удалось прочитать локальное автосохранение", ex)
                local = None
            if local:
                return local, local_at

        try:
            shared = pending_sessions.load_session(self.filepath, self.student_key)
        except Exception as ex:
            log_ui_error("Не удалось прочитать отложенную сессию", ex)
            shared = None
        if shared:
            return shared, shared_at
        return None, 0.0

    def _pending_saved_at(self) -> float:
        """``saved_at`` файла отложенной сессии или 0, если его нет."""
        return pending_sessions.session_saved_at(self.filepath, self.student_key)

    def _local_saved_at(self) -> float:
        """``saved_at`` локального автосохранения или 0, если его нет."""
        return pending_sessions.autosave_saved_at(self.student_key)

    def save_for_later(
        self,
        focus_lost_count: int | None = None,
        focus_away_seconds: float | None = None,
        focus_by_task: dict | list | None = None,
    ) -> None:
        self._accumulate()
        self.stop_timer()
        total = self.elapsed_total()
        if self.no_save or self.practice:
            # Тренировка не имеет права затереть полный вариант в черновиках.
            return
        if focus_lost_count is not None:
            self.focus_lost_count = max(0, int(focus_lost_count))
        if focus_away_seconds is not None:
            self.focus_away_seconds = max(0.0, float(focus_away_seconds))
        if focus_by_task is not None:
            self._set_focus_by_task(focus_by_task)

        saved = self._write_pending(include_drawings=True, total_spent=total)
        if saved:
            pending_sessions.delete_autosave(self.student_key)
        self.total_spent_before = total
        self.start_time = 0.0
        try:
            self.utils.filelog(
                f"Тест отложен: {self.lname} {self.fname} ({self.klass}), "
                f"вариант №{self.variant}"
            )
        except Exception as ex:
            log_ui_error("Не удалось записать в файловый журнал", ex)

    def _write_autosave(self, total_spent: float) -> bool:
        """Пишет ход теста на диск этого компьютера, не трогая сеть.

        Общая папка на SMB-шаре получает файл с рисунками только при явном
        «Отложить» или при сдаче: автосохранение раз в несколько секунд —
        лишний трафик и нагрузка на каталог.
        """
        if self.no_save or self.practice:
            return False
        try:
            payload = self._session_payload(
                include_drawings=True, total_spent=total_spent
            )
            return pending_sessions.save_autosave(self.student_key, payload)
        except Exception as ex:
            log_ui_error("Не удалось записать автосохранение ответов", ex)
            return False

    def prepare_autosave_snapshot(
        self,
        focus_lost_count: int | None = None,
        focus_away_seconds: float | None = None,
        focus_by_task: dict | list | None = None,
    ) -> tuple[str, dict, float] | None:
        """Собирает неизменяемый снимок сессии для записи автосейва в фоновом потоке."""
        if self.finished or self.no_save or self.practice:
            return None
        self._accumulate()
        total = self.elapsed_total()
        if focus_lost_count is not None:
            self.focus_lost_count = max(0, int(focus_lost_count))
        if focus_away_seconds is not None:
            self.focus_away_seconds = max(0.0, float(focus_away_seconds))
        if focus_by_task is not None:
            self._set_focus_by_task(focus_by_task)
        payload = self._session_payload(
            include_drawings=True, total_spent=total
        )
        return (self.student_key, payload, total)

    def commit_autosave_time(self, total: float) -> None:
        """Фиксирует отметку времени после успешного фонового автосохранения."""
        if self.finished:
            return
        self.total_spent_before = total
        self.start_time = time.perf_counter()
        _state.task_elapsed_time = {
            i: self.per_task_seconds[i] for i in range(self.total_tasks)
        }

    def autosave(
        self,
        focus_lost_count: int | None = None,
        focus_away_seconds: float | None = None,
        focus_by_task: dict | list | None = None,
    ) -> bool:
        """Тихо сохраняет ход теста, не останавливая таймер задания.

        В отличие от :meth:`save_for_later` тест продолжается: свежая копия
        ответов и рисунков уходит на локальный диск (``pending_sessions.
        save_autosave``), а отсчёт времени задания не сбрасывается. Возвращает
        ``True``, если запись удалась.
        """
        if self.finished or self.no_save or self.practice:
            return False
        self._accumulate()
        total = self.elapsed_total()
        if focus_lost_count is not None:
            self.focus_lost_count = max(0, int(focus_lost_count))
        if focus_away_seconds is not None:
            self.focus_away_seconds = max(0.0, float(focus_away_seconds))
        if focus_by_task is not None:
            self._set_focus_by_task(focus_by_task)
        saved = self._write_autosave(total_spent=total)
        if saved:
            # Продолжаем считать время с накопленного значения.
            self.total_spent_before = total
            self.start_time = time.perf_counter()
            _state.task_elapsed_time = {
                i: self.per_task_seconds[i] for i in range(self.total_tasks)
            }
        return saved

    # ------------------------------------------------------------------ finish
    @staticmethod
    def _task_number_for_image(position: int, image_path: str) -> int:
        """Номер задания для обновления навыков.

        В полном тесте позиция совпадает с номером задания, а в тренировке
        задания идут вперемешку из разных номеров. Номер берём из папки
        файла (``9/9_12.jpg`` → 9); если папка не числовая — позиция.
        """
        parent = os.path.basename(os.path.dirname(str(image_path)))
        if parent.isdigit() and int(parent) > 0:
            return int(parent)
        return position + 1

    def finish(
        self,
        focus_lost_count: int | None = None,
        focus_away_seconds: float | None = None,
        focus_by_task: dict | list | None = None,
    ) -> TestResult:
        if self.finished:
            raise RuntimeError("Тест уже завершён")

        if focus_lost_count is not None:
            self.focus_lost_count = max(0, int(focus_lost_count))
        if focus_away_seconds is not None:
            self.focus_away_seconds = max(0.0, float(focus_away_seconds))
        if focus_by_task is not None:
            self._set_focus_by_task(focus_by_task)

        self._accumulate()
        self.stop_timer()

        total_seconds = self.elapsed_total()
        self.time_str = f"{int(total_seconds // 60):02d}:{int(total_seconds % 60):02d}"

        # Страховочная копия ответов — до первого обращения к базе.
        # Чтение списка заданий и запись результата на сетевой базе могут
        # ждать блокировку; если окно придётся закрыть, ответы и рисунки
        # останутся в pending_sessions. Это последний шанс сохранить рисунки,
        # поэтому копия пишется с ними и обновляет существующий файл.
        if not self.offline_mode and not self.no_save:
            self._write_pending(
                include_drawings=True,
                total_spent=total_seconds,
                prefer_newest=True,
            )

        image_names = [os.path.basename(path) for path in self.images]

        # Правильные ответы берём из локальной базы (у ученика та же копия).
        # offline_mode только отключает запись в общую БД.
        try:
            correct_answers = get_answer_map(self.filepath)
        except Exception as ex:
            if not self.no_save:
                try:
                    self.save_for_later()
                except Exception as save_ex:
                    log_ui_error(
                        "Не удалось сохранить ответы перед сдачей", save_ex
                    )
            raise RuntimeError(f"Не удалось загрузить ответы к заданиям: {ex}") from ex

        task_results: list[tuple[int, str, bool]] = []
        correct_list: list[str] = []
        self.scores = []
        for i in range(self.total_tasks):
            img_name = image_names[i]
            right_ans = correct_answers.get(img_name)
            correct_list.append(str(right_ans).strip() if right_ans is not None else "")
            is_solved = _answers_match(self.answers[i], right_ans)
            self.scores.append(1 if is_solved else 0)
            task_results.append(
                (self._task_number_for_image(i, self.images[i]), img_name, is_solved)
            )

        total_score = sum(self.scores)
        # Вариант мог собраться с меньшим числом заданий, чем в профиле
        # предмета. Тогда балл нормируется на полную шкалу, иначе оценка
        # занижается: 3 из 3 — это столько же, сколько 9 из 9.
        grade_score = total_score
        expected_tasks = max(1, int(self.task_count))
        actual_tasks = max(1, len(self.images))
        if actual_tasks < expected_tasks:
            grade_score = int(round(total_score * expected_tasks / actual_tasks))
        grade = self.utils.calculate_grade(grade_score)

        user_ans_log = [ans.strip() for ans in self.answers]
        computer_name = os.environ.get("COMPUTERNAME", socket.gethostname())

        per_task_times = [
            f"{int(seconds // 60)}.{int(seconds % 60):02d}"
            for seconds in self.per_task_seconds
        ]

        tasks_payload: dict[str, dict] = {}
        for i in range(self.total_tasks):
            task_num = self.task_number(i)
            tasks_payload[str(i + 1)] = {
                "image": image_names[i],
                "answer": user_ans_log[i],
                "is_solved": int(self.scores[i]),
                "time": per_task_times[i],
                "task_number": int(task_num),
                "theory_used": int(self.theory_used.get(task_num, 0)),
            }

        flags = anti_cheat.build_report(
            tasks_payload=tasks_payload,
            per_task_seconds=self.per_task_seconds,
            duration_seconds=total_seconds,
            duration_minutes=self.duration_minutes,
            theory_used=self.theory_used,
            focus_lost_count=self.focus_lost_count,
            focus_away_seconds=self.focus_away_seconds,
            focus_by_task=self.focus_by_task,
        )

        current_ay = getattr(_state, "current_academic_year", "") or ""
        saved_test_id: int | None = None
        drafts_to_save: dict | None = None

        if not self.offline_mode and not self.no_save:
            # Онлайн-режим (школа): пишем в общую базу одной транзакцией.
            # Черновики собираем до записи: если база занята и результат уйдёт
            # в очередь, они поедут вместе с ним.
            drafts_to_save = self._collect_drafts(image_names, user_ans_log)
            mistakes = [
                f"/{task_num}/{img_name}"
                for task_num, img_name, is_solved in task_results
                if not is_solved
            ]
            solved_count = sum(1 for _, _, is_solved in task_results if is_solved)
            job = self._build_result_job(
                task_results=task_results,
                tasks_payload=tasks_payload,
                total_score=total_score,
                grade=grade,
                solved_count=solved_count,
                current_ay=current_ay,
                computer_name=computer_name,
                anti_cheat_json=anti_cheat.to_json(flags),
                mistakes=mistakes,
                drafts=drafts_to_save,
            )
            try:
                saved_test_id = self._save_result(job)
            except Exception as ex:
                try:
                    self.save_for_later()
                except Exception as save_ex:
                    log_ui_error(
                        "Не удалось сохранить ответы при сбое записи результата",
                        save_ex,
                    )
                raise RuntimeError(f"Не удалось сохранить результат теста: {ex}") from ex

            if not self.queued_result:
                # База свободна — самое время дослать то, что накопилось.
                result_queue.notify()

            # Результат сохранён (в базе или в очереди) — удаляем отложенную
            # сессию, чтобы после сбоя её нельзя было сдать повторно.
            # Тренировка и результат, лежащий в очереди, сессию не трогают:
            # в ней может быть недоделанный полный вариант, который ещё
            # пригодится ученику.
            if not self.practice and not self.queued_result:
                try:
                    self.utils.delete_student_session(self.student_key)
                except Exception as ex:
                    log_ui_error("Не удалось удалить отложенную сессию", ex)

            self._pending_analytics = (task_results, current_ay, saved_test_id)
        else:
            # Офлайн-режим (ученик дома) или разбор: не пишем в общую БД.
            # Результат будет собран в TestResult.
            if not self.no_save:
                # Навыки обновляем и в локальной копии базы: при импорте
                # результата учитель получит те же изменения.
                try:
                    Utils.update_student_skills_after_test(
                        self.student_key,
                        task_results,
                        self.filepath,
                        self.theory_used,
                        student_id=self.student_id or None,
                    )
                except Exception as ex:
                    log_ui_error("Не удалось обновить навыки ученика", ex)
                    try:
                        self.utils.filelog(f"Ошибка обновления навыков: {ex}")
                    except Exception as log_ex:
                        log_ui_error(
                            "Не удалось записать ошибку навыков в журнал", log_ex
                        )
            drafts_to_save = self._collect_drafts(image_names, user_ans_log)

        if not self.no_save and self.offline_mode:
            try:
                self.utils.filelog(self._finish_log_text(total_score, grade))
            except Exception as ex:
                log_ui_error("Не удалось записать итог теста в журнал", ex)

        # Результат ушёл в базу, в очередь или в отложенную сессию — локальная
        # копия хода больше не нужна. Исключение: queued_local, когда результат
        # лежит только в отложенной сессии и восстанавливать его будут из неё.
        if not self.queued_local:
            pending_sessions.delete_autosave(self.student_key)

        _state.total_score = total_score
        _state.grade = grade
        _state.s = list(self.scores)
        _state.time_prohojdenye = self.time_str
        _state.task_elapsed_time = {
            i: self.per_task_seconds[i] for i in range(self.total_tasks)
        }
        self.finished = True
        self.total_spent_before = total_seconds
        self.start_time = 0.0

        compliment = self._build_compliment()
        recommendations = self._build_recommendations(
            tasks_payload, total_score, grade
        )

        return TestResult(
            grade=grade,
            total_score=total_score,
            total_tasks=self.total_tasks,
            time_str=self.time_str,
            scores=list(self.scores),
            tasks_payload=tasks_payload,
            drafts=drafts_to_save,
            test_id=saved_test_id,
            compliment=compliment,
            recommendations=recommendations,
            theory_available=self.theory_available,
            student_id=self.student_id or 0,
            student_fio=self.student_fio,
            klass=self.klass,
            variant=str(self.variant),
            test_date=str(self.test_date).strip(),
            duration_seconds=total_seconds,
            theory_total=self.theory_total,
            plant_stage=self.plant_stage,
            level=self.level,
            theory_used=self.theory_used,
            images=list(self.images),
            drawing_data=self.drawing_data,
            per_task_seconds=self.per_task_seconds,
            correct_answers=correct_list,
            practice=self.practice,
            no_save=self.no_save,
            mode_title=self.mode_title,
            result_title=self.result_title,
            anti_cheat=flags,
            queued=self.queued_result,
            queued_local=self.queued_local,
        )

    def _finish_log_text(self, total_score: int, grade: int) -> str:
        focus = ""
        if self.focus_lost_count:
            focus = f", уходов из окна: {self.focus_lost_count}"
            top = max(
                self.focus_by_task.items(),
                key=lambda item: int(item[1].get("count", 0) or 0),
                default=None,
            )
            if top is not None and int(top[1].get("count", 0) or 0) > 0:
                focus += f" (чаще всего задание №{top[0]})"
        return (
            f"Тест завершён: {self.lname} {self.fname} ({self.klass}), "
            f"вариант №{self.variant}, "
            f"балл {total_score}/{self.total_tasks}, оценка {grade}{focus}"
        )

    def _build_result_job(
        self,
        *,
        task_results: list[tuple[int, str, bool]],
        tasks_payload: dict,
        total_score: int,
        grade: int,
        solved_count: int,
        current_ay: str,
        computer_name: str,
        anti_cheat_json: str,
        mistakes: list[str],
        drafts: dict | None,
    ) -> dict:
        """Описывает запись о результате так, чтобы её можно было отложить.

        Запись самодостаточна: по ней :mod:`app.core.result_queue` повторит
        вставку и все шаги (навыки, ошибки, прогресс, растение, журнал,
        черновики), даже если база была занята при сдаче.
        """
        job = result_queue.make_job(self.filepath)
        job["record"] = {
            "student_id": self.student_id or 0,
            "test_date": str(self.test_date).strip(),
            "duration": self.time_str,
            "total_score": total_score,
            "grade": grade,
            "theory_total": self.theory_total,
            "computer_name": computer_name,
            "tasks": tasks_payload,
            "explicit_id": (
                int(self.variant) if str(self.variant).isdigit() else None
            ),
            "academic_year": current_ay,
            "blocked": self.practice,
            "anti_cheat": anti_cheat_json,
            # Момент сдачи с точностью до секунды: по нему записи
            # выстраиваются в порядке решения вариантов.
            "finished_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "mistakes": list(mistakes),
        }
        job["skills"] = {
            "student_key": self.student_key,
            "student_id": self.student_id or 0,
            "task_results": [list(item) for item in task_results],
            "theory_used": {str(k): int(v) for k, v in self.theory_used.items()},
        }
        job["plant"] = {
            "student_id": self.student_id or 0,
            "grade": grade,
            "solved": solved_count,
            "total": self.total_tasks,
        }
        job["log"] = self._finish_log_text(total_score, grade)
        # Сведения об ученике нужны самой очереди: без них запись после
        # сбоя сохранения показывалась бы без ФИО. Заполняются всегда,
        # даже когда черновиков нет.
        student_meta = {
            "student_id": self.student_id or 0,
            "student_name": self.student_fio,
            "klass": self.klass,
            "lname": self.lname,
            "fname": self.fname,
            "och": self.och,
            "variant_num": str(self.variant),
            "test_date": str(self.test_date).strip(),
        }
        job["student"] = student_meta
        if drafts:
            job["drafts"] = {str(k): v for k, v in drafts.items()}
            job["drafts_meta"] = dict(student_meta)
        # Личный вариант учителя: писатель при сохранении запишет письмо
        # учителю со ссылкой на разбор этого теста.
        if self.teacher_test_id:
            job["teacher_test"] = {
                "id": self.teacher_test_id,
                "title": self.teacher_test_title,
            }
        return job

    def _save_result(self, job: dict) -> int | None:
        """Пишет результат только через писателя либо в общую очередь.

        Ученическая копия не должна брать блокировку ``database.db``: при
        одновременной сдаче нескольких классов именно такие блокировки и
        превращались в «база занята». Поэтому писать напрямую может только
        владелец ``writer.lock``; остальные кладут запись в ``inbox``.
        Возвращает id записи или ``None``, если результат отложен.
        """
        if writer_lease.is_writer():
            try:
                test_id, plant_stage = result_queue.apply_job(
                    self.db_path, job, timeout=result_queue.FAST_TIMEOUT
                )
            except (sqlite3.Error, OSError, RuntimeError):
                # Писатель тоже может упереться в чужую/зависшую блокировку.
                # Тогда запись уходит в общую очередь и повторится позже.
                pass
            else:
                if plant_stage is not None:
                    self.plant_stage = plant_stage
                    _state.plant_stage = plant_stage
                return test_id

        # Любая ошибка записи — не повод терять работу ученика.
        self.queued_result = True
        # Навыки ещё не применены: пусть их применит писатель.
        _state.skills_updated_flag = False
        try:
            result_queue.enqueue(job)
        except (OSError, sqlite3.Error, RuntimeError) as queue_exc:
            # Общая и локальная очередь недоступны: держим результат в
            # отложенной сессии — она уйдёт в базу при следующем старте.
            self.queued_local = True
            self._write_pending(
                include_drawings=True,
                total_spent=self.elapsed_total(),
            )
            log_ui_error(
                "Очередь результатов недоступна: результат в отложенной "
                "сессии ученика",
                queue_exc,
            )
        # Будим фон: писатель применит запись в ближайшие секунды.
        try:
            result_queue.notify()
        except (OSError, RuntimeError) as notify_exc:
            log_ui_error("Не удалось разбудить очередь результатов", notify_exc)
        return None

    def _collect_drafts(self, image_names: list[str], user_ans_log: list[str]) -> dict:
        """Собирает текущий рисунок и архив стёртого для каждого задания.

        ``backup_drafts`` — это «всё, что когда-либо появлялось на холсте».
        Поэтому стёртое вычисляется как разница: было в архиве, но нет в
        текущем рисунке.  Так сохраняются и ластик, и «Очистить», и рисунок,
        сделанный после очистки.
        """
        drafts: dict[int, dict] = {}
        width, height = self.canvas_size
        for i in range(self.total_tasks):
            current = list(self.drawing_data.get(i) or [])
            seen = list(self.backup_drafts.get(i) or [])
            current_set = {tuple(s) for s in current}
            erased = [s for s in seen if tuple(s) not in current_set]
            if not current and not erased:
                continue
            drafts[i + 1] = {
                "strokes": current,
                "erased_strokes": erased,
                "image_path": image_names[i],
                "student_answer": user_ans_log[i],
                "is_solved": int(self.scores[i]),
                "canvas_width": int(width),
                "canvas_height": int(height),
                "was_erased_by_student": 1 if erased else 0,
            }
        return drafts

    def run_deferred_analytics(self) -> None:
        """Тяжёлый пересчёт уровней заданий — уже после показа результата.

        Полный проход по истории на сетевой базе занимает секунды; результат
        теста к этому моменту уже сохранён, поэтому ждать его в кнопке
        «Сдать работу» не нужно. Пока в сети работают другие копии (идёт
        урок), пересчёт пропускается: он читает всю историю и мешает
        остальным сдавать работы.
        """
        data = self._pending_analytics
        if not data:
            return
        self._pending_analytics = None
        task_results, academic_year, test_id = data
        if not test_id:
            return
        try:
            if len(presence.read_entries(self.filepath)) > 1:
                log_line(
                    "Автокорректировка уровней заданий пропущена: "
                    "работают другие копии программы"
                )
                return
        except Exception as ex:
            log_ui_error("Не удалось проверить активные копии программы", ex)
        try:
            changes = adaptive.recalculate_task_levels_after_test(
                self.filepath,
                task_results,
                academic_year=academic_year,
            )
            if changes:
                summary = ", ".join(
                    f"{c['image_path']}: {c['old_level']}->{c['new_level']}"
                    for c in changes
                )
                try:
                    self.utils.filelog(f"Автокорректировка уровней заданий: {summary}")
                except Exception as log_ex:
                    log_ui_error(
                        "Не удалось записать автокорректировку в журнал", log_ex
                    )
        except Exception as ex:
            log_ui_error("Ошибка автокорректировки уровней заданий", ex)

    def _build_compliment(self) -> str:
        try:
            return pick_compliment(
                name=self.fname,
                grade=_state.grade,
                score=sum(self.scores),
                total=self.total_tasks,
                time_str=self.time_str,
                scores=self.scores,
            )
        except Exception as ex:
            log_ui_error("Не удалось подобрать комплимент", ex)
            return ""

    def _build_recommendations(
        self, tasks_payload: dict, total_score: int, grade: int
    ) -> list[str]:
        current_tasks: dict[str, dict] = {}
        task_numbers: list[int] = []
        for i in range(self.total_tasks):
            slot = tasks_payload.get(str(i + 1)) or {}
            number = slot_task_number(str(i + 1), slot)
            task_numbers.append(int(number) if number is not None else i + 1)
            if number is None:
                continue
            current_tasks[str(number)] = {
                "task_number": int(number),
                "image": slot.get("image", ""),
                "is_solved": self.scores[i],
                "theory_used": self.theory_used.get(number, 0),
            }
        try:
            return generate_recommendations(
                db_path=self.db_path,
                student_id=self.student_id or 0,
                scores=list(self.scores),
                grade=grade,
                time_str=self.time_str,
                theory_used_tasks=self.theory_used,
                current_tasks=current_tasks,
                level=self.level,
                theory_available=self.theory_available,
                duration_minutes=self.duration_minutes,
                task_numbers=task_numbers,
            )
        except Exception as ex:
            log_ui_error("Не удалось построить рекомендации", ex)
            return []
