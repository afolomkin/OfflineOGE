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
    db_guard,
    db_pool,
    drafts_repo,
    pending_sessions,
    presence,
    settings_repo,
    test_history_repo,
)
from app.core.subject_profile import current_profile
from app.core.tasks_repository import get_answer_map
from app.core.utils import Utils
from app.testing.compliments import pick_compliment
from app.testing.recommendations import generate_recommendations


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
        self.offline_answer_map: dict[str, str] = {
            str(k): str(v) for k, v in pending.get("answer_map", {}).items()
        }

        self.answers = [""] * self.total_tasks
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
        self.total_spent_before = 0.0
        self.start_time = time.perf_counter()
        self.restored = False
        self.finished = False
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
        """Подхватывает отложенную сессию, если вариант совпадает."""
        if self.no_save:
            # Разбор не должен ни читать, ни затирать чужие черновики.
            _state.task_elapsed_time = {}
            _state.task_start_times = {}
            return
        try:
            saved = pending_sessions.load_session(self.filepath, self.student_key)
        except Exception:
            saved = None

        if not saved or str(saved.get("variant", "")) != str(self.variant):
            # Свежий тест: не тащим времена из предыдущего прохождения.
            _state.task_elapsed_time = {}
            _state.task_start_times = {}
            return

        self.restored = True
        images = list(saved.get("images") or self.images)
        if images:
            self.images = [str(x) for x in images[: self.task_count]]
            self.total_tasks = max(1, min(self.task_count, len(self.images)))
            self.images = self.images[: self.total_tasks]

        answers = list(saved.get("answers") or [])
        self.answers = [str(answers[i]) if i < len(answers) else "" for i in range(self.total_tasks)]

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
        for stroke in strokes or []:
            item = tuple(stroke)
            if item not in known:
                seen.append(item)
                known.add(item)

    def _load_student_meta(self) -> None:
        self.student_id = self._lookup_student_id()
        if not os.path.exists(self.db_path):
            return
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            try:
                c.execute(
                    "SELECT COALESCE(level, 0), COALESCE(plant_stage, 0) FROM students "
                    "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                    "AND COALESCE(och, '') = ? LIMIT 1",
                    (self.klass, self.lname, self.fname, self.och),
                )
                row = c.fetchone()
            except sqlite3.OperationalError:
                c.execute(
                    "SELECT COALESCE(level, 0) FROM students "
                    "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                    "AND COALESCE(och, '') = ? LIMIT 1",
                    (self.klass, self.lname, self.fname, self.och),
                )
                row = c.fetchone()
                if row:
                    row = (row[0], 0)
            conn.close()
            if row:
                self.level = int(row[0] or 0)
                self.plant_stage = int(row[1] or 0)
        except Exception as ex:
            print(f"[TestSession] Не удалось прочитать данные ученика: {ex}")

        try:
            perm = settings_repo.get_int_setting(self.filepath, "theory_perm_level", -1)
            self.theory_available = perm != -1 and self.level <= perm
        except Exception:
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
    def theory_path(self, index: int) -> str | None:
        task_num = index + 1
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
        task_num = index + 1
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
            "elapsed_times": {
                str(i): self.per_task_seconds[i] for i in range(self.total_tasks)
            },
            "theory_total": self.theory_total,
            "theory_used": {str(k): int(v) for k, v in self.theory_used.items()},
            "total_spent_before": total_spent,
            "focus_lost_count": int(self.focus_lost_count),
            "focus_away_seconds": round(float(self.focus_away_seconds), 1),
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
        only_if_missing: bool = False,
    ) -> bool:
        """Пишет отложенную сессию. Ошибка записи не прерывает сдачу."""
        if self.no_save:
            return False
        try:
            if only_if_missing and os.path.exists(
                pending_sessions.session_path(self.filepath, self.student_key)
            ):
                # Уже есть полная отложенная сессия (с рисунками) — не
                # затираем её облегчённой копией.
                return False
            payload = self._session_payload(
                include_drawings=include_drawings, total_spent=total_spent
            )
            return pending_sessions.save_session(
                self.filepath, self.student_key, payload
            )
        except Exception as ex:
            print(f"[TestSession] Ошибка сохранения отложенной сессии: {ex}")
            return False

    def save_for_later(
        self,
        focus_lost_count: int | None = None,
        focus_away_seconds: float | None = None,
    ) -> None:
        self._accumulate()
        self.stop_timer()
        total = self.elapsed_total()
        if self.no_save:
            return
        if focus_lost_count is not None:
            self.focus_lost_count = max(0, int(focus_lost_count))
        if focus_away_seconds is not None:
            self.focus_away_seconds = max(0.0, float(focus_away_seconds))

        self._write_pending(include_drawings=True, total_spent=total)
        self.total_spent_before = total
        self.start_time = 0.0
        try:
            self.utils.filelog(
                f"Тест отложен: {self.lname} {self.fname} ({self.klass}), "
                f"вариант №{self.variant}"
            )
        except Exception:
            pass

    # ------------------------------------------------------------------ finish
    def _lookup_student_id(self) -> int:
        if not os.path.exists(self.db_path):
            return 0
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute(
                "SELECT id FROM students "
                "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                "AND COALESCE(och, '') = ? LIMIT 1",
                (self.klass, self.lname, self.fname, self.och),
            )
            row = c.fetchone()
            conn.close()
            return int(row[0]) if row else 0
        except Exception as ex:
            print(f"[TestSession] Ошибка поиска student_id: {ex}")
            return 0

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
    ) -> TestResult:
        if self.finished:
            raise RuntimeError("Тест уже завершён")

        if focus_lost_count is not None:
            self.focus_lost_count = max(0, int(focus_lost_count))
        if focus_away_seconds is not None:
            self.focus_away_seconds = max(0.0, float(focus_away_seconds))

        self._accumulate()
        self.stop_timer()

        total_seconds = self.elapsed_total()
        self.time_str = f"{int(total_seconds // 60):02d}:{int(total_seconds % 60):02d}"

        # Страховочная копия ответов — до первого обращения к базе.
        # Чтение списка заданий и запись результата на сетевой базе могут
        # ждать блокировку; если окно придётся закрыть, ответы останутся
        # в pending_sessions.
        if not self.offline_mode and not self.no_save:
            self._write_pending(
                include_drawings=False,
                total_spent=total_seconds,
                only_if_missing=True,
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
                except Exception:
                    pass
            raise RuntimeError(f"Не удалось загрузить ответы к заданиям: {ex}") from ex

        task_results: list[tuple[int, str, bool]] = []
        self.scores = []
        for i in range(self.total_tasks):
            user_ans = self.answers[i].strip().lower()
            img_name = image_names[i]
            right_ans = correct_answers.get(img_name)
            is_solved = bool(right_ans) and user_ans == str(right_ans).lower()
            self.scores.append(1 if is_solved else 0)
            task_results.append(
                (self._task_number_for_image(i, self.images[i]), img_name, is_solved)
            )

        total_score = sum(self.scores)
        grade = self.utils.calculate_grade(total_score)

        user_ans_log = [ans.strip() if ans.strip() else "0" for ans in self.answers]
        computer_name = os.environ.get("COMPUTERNAME", socket.gethostname())

        per_task_times = [
            f"{int(seconds // 60)}.{int(seconds % 60):02d}"
            for seconds in self.per_task_seconds
        ]

        tasks_payload: dict[str, dict] = {}
        for i in range(self.total_tasks):
            tasks_payload[str(i + 1)] = {
                "image": image_names[i],
                "answer": user_ans_log[i],
                "is_solved": int(self.scores[i]),
                "time": per_task_times[i],
                "theory_used": int(self.theory_used.get(i + 1, 0)),
            }

        flags = anti_cheat.build_report(
            tasks_payload=tasks_payload,
            per_task_seconds=self.per_task_seconds,
            duration_seconds=total_seconds,
            duration_minutes=self.duration_minutes,
            theory_used=self.theory_used,
            focus_lost_count=self.focus_lost_count,
            focus_away_seconds=self.focus_away_seconds,
        )

        current_ay = getattr(_state, "current_academic_year", "") or ""
        saved_test_id: int | None = None
        drafts_to_save: dict | None = None

        if not self.offline_mode and not self.no_save:
            # Онлайн-режим (школа): пишем в общую базу одной транзакцией.
            mistakes = [
                f"/{task_num}/{img_name}"
                for task_num, img_name, is_solved in task_results
                if not is_solved
            ]
            solved_count = sum(1 for _, _, is_solved in task_results if is_solved)
            try:
                saved_test_id = self._save_result(
                    task_results=task_results,
                    tasks_payload=tasks_payload,
                    total_score=total_score,
                    grade=grade,
                    solved_count=solved_count,
                    current_ay=current_ay,
                    computer_name=computer_name,
                    anti_cheat_json=anti_cheat.to_json(flags),
                    mistakes=mistakes,
                )
            except Exception as ex:
                try:
                    self.save_for_later()
                except Exception:
                    pass
                raise RuntimeError(f"Не удалось сохранить результат теста: {ex}") from ex

            # Результат уже в БД — сразу удаляем отложенную сессию, чтобы
            # после сбоя её нельзя было сдать повторно.
            try:
                self.utils.delete_student_session(self.student_key)
            except Exception as ex:
                print(f"[TestSession] Ошибка удаления сессии: {ex}")

            drafts_to_save = self._collect_drafts(image_names, user_ans_log)
            if drafts_to_save and saved_test_id is not None:
                try:
                    drafts_repo.save_test_drafts(
                        filepath=self.filepath,
                        test_id=saved_test_id,
                        student_id=self.student_id or 0,
                        student_name=self.student_fio,
                        klass=self.klass,
                        variant_num=str(self.variant),
                        test_date=str(self.test_date).strip(),
                        drafts_by_task=drafts_to_save,
                    )
                except Exception as ex:
                    print(f"[TestSession] Ошибка сохранения черновиков: {ex}")
                    try:
                        self.utils.filelog(f"Ошибка сохранения черновиков: {ex}")
                    except Exception:
                        pass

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
                    print(f"[TestSession] Ошибка обновления навыков: {ex}")
                    try:
                        self.utils.filelog(f"Ошибка обновления навыков: {ex}")
                    except Exception:
                        pass
            drafts_to_save = self._collect_drafts(image_names, user_ans_log)

        if not self.no_save and self.offline_mode:
            try:
                self.utils.filelog(self._finish_log_text(total_score, grade))
            except Exception:
                pass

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
            practice=self.practice,
            no_save=self.no_save,
            mode_title=self.mode_title,
            result_title=self.result_title,
            anti_cheat=flags,
        )

    def _finish_log_text(self, total_score: int, grade: int) -> str:
        focus = (
            f", уходов из окна: {self.focus_lost_count}"
            if self.focus_lost_count
            else ""
        )
        return (
            f"Тест завершён: {self.lname} {self.fname} ({self.klass}), "
            f"вариант №{self.variant}, "
            f"балл {total_score}/{self.total_tasks}, оценка {grade}{focus}"
        )

    @staticmethod
    def _best_effort(conn: sqlite3.Connection, label: str, action) -> None:
        """Выполняет необязательный шаг внутри общей транзакции.

        Ошибка шага откатывается до savepoint и не отменяет уже записанный
        результат теста. Без savepoint в SQLite после ошибки транзакция
        остаётся рабочей, но так надёжнее и понятнее.
        """
        try:
            conn.execute("SAVEPOINT optional_step")
            action()
            conn.execute("RELEASE optional_step")
        except Exception as ex:
            print(f"[TestSession] {label}: {ex}")
            try:
                conn.execute("ROLLBACK TO optional_step")
                conn.execute("RELEASE optional_step")
            except sqlite3.Error:
                pass

    def _save_result(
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
    ) -> int:
        """Пишет результат теста, навыки, ошибки и прогресс одной транзакцией.

        Раньше сдача работы делала 5–7 отдельных commit'ов, и каждый из них
        мог столкнуться с блокировкой сетевой базы. Теперь блокировка
        берётся один раз (``BEGIN IMMEDIATE``), а все изменения фиксируются
        вместе. Если что-то пойдёт не так, вызывающий сохранит сессию в
        ``pending_sessions``.
        """
        conn = db_pool.get_connection(self.db_path)
        saved_test_id = 0
        try:
            # Убираем возможную «повисшую» транзакцию этого потока, затем
            # один раз ждём освобождения базы.
            if conn.in_transaction:
                conn.rollback()
            with db_guard.track_write(conn, "Сохранение результата теста"):
                conn.execute("BEGIN IMMEDIATE")

                # Навыки — не критично для сохранения результата.
                self._best_effort(
                    conn,
                    "навыки",
                    lambda: self.utils.update_student_skills_after_test(
                        self.student_key,
                        task_results,
                        self.filepath,
                        self.theory_used,
                        student_id=self.student_id or None,
                        connection=conn,
                    ),
                )

                saved_test_id = test_history_repo.insert_test_record(
                    self.db_path,
                    student_id=self.student_id or 0,
                    test_date=str(self.test_date).strip(),
                    duration=self.time_str,
                    total_score=total_score,
                    grade=grade,
                    theory_total=self.theory_total,
                    computer_name=computer_name,
                    tasks=tasks_payload,
                    explicit_id=(
                        int(self.variant) if str(self.variant).isdigit() else None
                    ),
                    academic_year=current_ay,
                    blocked=self.practice,
                    anti_cheat=anti_cheat_json,
                    connection=conn,
                )

                if mistakes:
                    self._best_effort(
                        conn,
                        "ошибки",
                        lambda: self.utils.oshibki_many(
                            mistakes, connection=conn
                        ),
                    )
                self._best_effort(
                    conn,
                    "средний балл",
                    lambda: self.utils.refresh_student_progress(
                        self.student_id or 0, connection=conn
                    ),
                )
                self._best_effort(
                    conn,
                    "стадия растения",
                    lambda: self._update_plant_stage(
                        grade,
                        solved=solved_count,
                        total=self.total_tasks,
                        connection=conn,
                    ),
                )
                self._best_effort(
                    conn,
                    "журнал",
                    lambda: self.utils.filelog(
                        self._finish_log_text(total_score, grade),
                        connection=conn,
                    ),
                )
                conn.commit()
        except Exception:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
            # Разрешаем повторное обновление навыков при следующей попытке.
            _state.skills_updated_flag = False
            raise
        return saved_test_id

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
                print(
                    "[TestSession] автокорректировка уровней пропущена: "
                    "работают другие копии программы"
                )
                return
        except Exception:
            pass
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
                except Exception:
                    pass
        except Exception as ex:
            print(f"[TestSession] Ошибка автокорректировки уровней: {ex}")

    def _update_plant_stage(
        self,
        grade: int,
        solved: int | None = None,
        total: int | None = None,
        connection=None,
    ) -> None:
        """Растёт за усилие: решена хотя бы половина заданий (минимум 3).

        Раньше стадия зависела только от оценки > 2, и слабый ученик с
        четырьмя решёнными заданиями не видел роста. Теперь ростят именно
        решённые задания, а стадия никогда не уменьшается.
        """
        if not self.student_id:
            return
        owns_connection = connection is None
        try:
            conn = connection if connection is not None else sqlite3.connect(self.db_path)
        except Exception as ex:
            print(f"[TestSession] Ошибка обновления plant_stage: {ex}")
            return
        try:
            c = conn.cursor()
            c.execute("SELECT plant_stage FROM students WHERE id = ?", (self.student_id,))
            row = c.fetchone()
            stage = int(row[0]) if row and row[0] is not None else 0
            if solved is None or total is None:
                effort_ok = grade > 2
            else:
                need = max(3, (int(total) + 1) // 2)
                effort_ok = int(solved) >= need
            if effort_ok and stage < 7:
                stage += 1
                c.execute(
                    "UPDATE students SET plant_stage = ? WHERE id = ?",
                    (stage, self.student_id),
                )
                if owns_connection:
                    conn.commit()
            self.plant_stage = stage
            _state.plant_stage = stage
        except Exception as ex:
            print(f"[TestSession] Ошибка обновления plant_stage: {ex}")
            if owns_connection:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass
        finally:
            if owns_connection:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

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
            print(f"[TestSession] Ошибка комплимента: {ex}")
            return ""

    def _build_recommendations(
        self, tasks_payload: dict, total_score: int, grade: int
    ) -> list[str]:
        current_tasks = {
            str(i + 1): {
                "image": tasks_payload[str(i + 1)]["image"],
                "is_solved": self.scores[i],
                "theory_used": self.theory_used.get(i + 1, 0),
            }
            for i in range(self.total_tasks)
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
            )
        except Exception as ex:
            print(f"[TestSession] Ошибка рекомендаций: {ex}")
            return []
