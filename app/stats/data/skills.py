"""Данные для разделов «Навыки ученика» и «Навыки класса».

Повторяет выборку legacy-панелей ``app/skills/student_panel.py`` и
``app/skills/class_panel.py``: прогресс микронавыков вместе с метаданными из
таблицы ``skills``. Без учебного года значения берутся из JSON-поля
``students.skills``; с годом навыки восстанавливаются из тестов этого года,
потому что поле копится за все годы и после перевода в следующий класс
показывает прошлогодние успехи.

Пороги статусов как в ``SkillReports._get_report_data``:
>= 0.85 — «Освоен», >= 0.4 — «В процессе», иначе «Не начат».
Порог «Освоено» в панели класса — тот же 0.85, чтобы все экраны
показывали одинаковое число освоенных навыков.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass

from app.core import ref_cache, test_history_repo
from app.core.data_manager import read_students_from_db
from app.core.db_pool import SCREEN_TIMEOUT, open_read_connection
from app.core.student_profile_repo import (
    _skills_from_mapping,
    _solved_skill_items,
    _task_skill_map,
)

STATUS_MASTERED = "Освоен"
STATUS_IN_PROGRESS = "В процессе"
STATUS_NOT_STARTED = "Не начат"


def status_for(value: float) -> str:
    if value >= 0.85:
        return STATUS_MASTERED
    if value >= 0.4:
        return STATUS_IN_PROGRESS
    return STATUS_NOT_STARTED


@dataclass(frozen=True)
class SkillInfo:
    """Микронавык с прогрессом ученика."""

    skill_id: str
    task_type: int
    skill_name: str
    priority: str
    value: float
    percent: float
    status: str


@dataclass(frozen=True)
class StudentSkillsReport:
    """Полный отчёт по навыкам одного ученика."""

    student_id: int
    lname: str
    fname: str
    och: str
    avg: float
    level: int
    skills: dict[str, SkillInfo]


def read_classes(db_path: str, academic_year: str | None = None) -> dict:
    """Классы → фамилии → [(имя, отчество, id)], как в SkillReports."""
    classes: dict[str, dict[str, list[tuple[str, str, int]]]] = {}
    for student in read_students_from_db(db_path, academic_year=academic_year):
        klass = str(student.get("klass", "") or "")
        lname = str(student.get("lname", "") or "")
        if not klass or not lname:
            continue
        classes.setdefault(klass, {}).setdefault(lname, []).append(
            (
                str(student.get("fname", "") or ""),
                str(student.get("och", "") or ""),
                int(student.get("id") or 0),
            )
        )
    return classes


def _year_skills(
    db_path: str,
    academic_year: str,
    *,
    klass: str | None = None,
    student_id: int | None = None,
) -> dict[int, dict[int, float]]:
    """Навыки учеников по тестам одного учебного года: id → {skill_id: 0..1}.

    Набор кэшируется по :mod:`app.core.ref_cache`; запись нового теста
    сбрасывает кэш вместе с остальными справочниками.
    """
    if not academic_year or not os.path.isfile(db_path):
        return {}
    name = f"skills_year:{academic_year}:{klass or ''}:{student_id or ''}"
    return ref_cache.get(
        db_path,
        name,
        lambda: _read_year_skills(db_path, academic_year, klass, student_id),
    )


def _read_year_skills(
    db_path: str,
    academic_year: str,
    klass: str | None,
    student_id: int | None,
) -> dict[int, dict[int, float]]:
    """Считает навыки по решённым заданиям тестов указанного года."""
    items_by_student: dict[int, list[tuple[str, bool]]] = {}
    try:
        for record in test_history_repo.iter_records(
            db_path,
            klass=klass,
            academic_year=academic_year,
            student_id=student_id,
            include_blocked=True,
        ):
            # Тренировки (blocked=1, 1–9 заданий) дают те же навыки, что и
            # решённые задания теста. Полные заблокированные тесты и
            # проблемные записи в отчёт не идут.
            if record.get("blocked") and not test_history_repo.is_practice_record(
                record
            ):
                continue
            sid = int(record.get("student_id") or 0)
            tasks = record.get("tasks")
            if not sid or not isinstance(tasks, dict):
                continue
            items_by_student.setdefault(sid, []).extend(_solved_skill_items(tasks))
    except Exception as exc:  # noqa: BLE001 — отчёт не должен ронять экран
        print(
            f"[skills] не удалось прочитать историю за {academic_year}: {exc}",
            file=sys.stderr,
        )
        return {}
    if not items_by_student:
        return {}

    conn = None
    try:
        conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
        mapping = _task_skill_map(
            conn,
            [task_id for items in items_by_student.values() for task_id, _ in items],
        )
    except sqlite3.Error as exc:
        print(
            f"[skills] не удалось прочитать навыки заданий: {exc}",
            file=sys.stderr,
        )
        return {}
    finally:
        if conn is not None:
            conn.close()

    return {
        sid: _skills_from_mapping(items, mapping)
        for sid, items in items_by_student.items()
    }


def load_student_skills(
    db_path: str, student_id: int, academic_year: str | None = None
) -> StudentSkillsReport | None:
    """Отчёт по навыкам ученика: его JSON + метаданные всех навыков.

    ``academic_year`` ограничивает прогресс тестами этого года. Без года
    используются накопленные значения ``students.skills``.

    Чтение идёт только на чтение и с таймаутом экрана: прямой
    ``sqlite3.connect`` на сетевой папке создавал пустую базу при
    отсутствии файла и вешал страницу на пять секунд.
    """
    if not os.path.isfile(db_path):
        return None
    year = str(academic_year or "").strip()
    conn = None
    try:
        conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
        row = conn.execute(
            "SELECT id, lname, fname, och, avg, level, skills FROM students WHERE id=?",
            (student_id,),
        ).fetchone()
        if not row:
            return None
        sid, lname, fname, och, avg, level, skills_json = row
        try:
            raw_skills = json.loads(skills_json or "{}")
        except (json.JSONDecodeError, TypeError):
            raw_skills = {}

        meta_rows = conn.execute(
            "SELECT skill_id, skill_name, task_type, priority FROM skills"
        ).fetchall()
    except sqlite3.Error as exc:
        print(
            f"[skills] не удалось прочитать навыки ученика: {exc}",
            file=sys.stderr,
        )
        return None
    finally:
        if conn is not None:
            conn.close()

    if year:
        raw_skills = _year_skills(db_path, year, student_id=student_id).get(
            int(student_id), {}
        )

    meta = {
        str(r[0]): {"skill_name": r[1], "task_type": r[2], "priority": r[3]}
        for r in meta_rows
    }

    skills: dict[str, SkillInfo] = {}
    for sk_id, value in raw_skills.items():
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0.0
        info = meta.get(
            str(sk_id),
            {"skill_name": f"Навык {sk_id}", "task_type": 0, "priority": "средний"},
        )
        skills[str(sk_id)] = SkillInfo(
            skill_id=str(sk_id),
            task_type=int(info.get("task_type") or 0),
            skill_name=str(info.get("skill_name") or ""),
            priority=str(info.get("priority") or ""),
            value=value,
            percent=round(value * 100, 1),
            status=status_for(value),
        )

    for sk_id, info in meta.items():
        if sk_id not in skills:
            skills[sk_id] = SkillInfo(
                skill_id=sk_id,
                task_type=int(info.get("task_type") or 0),
                skill_name=str(info.get("skill_name") or ""),
                priority=str(info.get("priority") or ""),
                value=0.0,
                percent=0.0,
                status=STATUS_NOT_STARTED,
            )

    return StudentSkillsReport(
        student_id=int(sid or 0),
        lname=str(lname or ""),
        fname=str(fname or ""),
        och=str(och or ""),
        avg=float(avg or 0.0),
        level=int(level or 0),
        skills=skills,
    )


@dataclass(frozen=True)
class ClassSkillsRow:
    """Строка таблицы «Навыки класса» по одному ученику."""

    fio: str
    level: int
    avg_grade: float
    mastered: int
    in_progress: int
    avg_percent: float
    skills: dict[str, float]


def load_class_skills(
    db_path: str, klass: str, academic_year: str | None = None
) -> list[ClassSkillsRow]:
    """Сводка по навыкам учеников класса (только начавшие навыки).

    ``academic_year`` ограничивает выборку текущим учебным годом из
    админ-настроек — иначе в один класс («9а») попадают и прошлогодние
    ученики с их навыками.
    """
    if not os.path.isfile(db_path):
        return []
    year = str(academic_year or "").strip()
    conn = None
    try:
        conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
        sql = (
            "SELECT id, lname, fname, skills, level, avg FROM students "
            "WHERE klass = ?"
        )
        params: list = [klass]
        if year:
            sql += " AND academic_year = ?"
            params.append(year)
        sql += " ORDER BY lname, fname"
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error as exc:
        print(
            f"[skills] не удалось прочитать навыки класса: {exc}",
            file=sys.stderr,
        )
        return []
    finally:
        if conn is not None:
            conn.close()

    year_skills = _year_skills(db_path, year, klass=klass) if year else {}
    result: list[ClassSkillsRow] = []
    for student_id, lname, fname, skills_json, level, avg in rows:
        if year:
            raw = {
                str(skill_id): value
                for skill_id, value in year_skills.get(int(student_id), {}).items()
            }
        else:
            try:
                raw = json.loads(skills_json) if skills_json else {}
            except (json.JSONDecodeError, TypeError):
                raw = {}
        active = {k: v for k, v in raw.items() if isinstance(v, (int, float)) and v > 0}
        if not active:
            continue

        mastered = sum(1 for p in active.values() if p >= 0.85)
        in_progress = sum(1 for p in active.values() if 0 < p < 0.85)
        avg_percent = sum(active.values()) / len(active) * 100
        result.append(
            ClassSkillsRow(
                fio=f"{str(lname or '')} {str(fname or '')}".strip(),
                level=int(level or 0),
                avg_grade=float(avg or 0.0),
                mastered=mastered,
                in_progress=in_progress,
                avg_percent=avg_percent,
                skills=active,
            )
        )
    return result


def load_skill_names(db_path: str) -> dict[str, str]:
    """Имена всех навыков: skill_id → skill_name."""
    if not os.path.isfile(db_path):
        return {}
    conn = None
    try:
        conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
        rows = conn.execute(
            "SELECT skill_id, skill_name FROM skills"
        ).fetchall()
    except sqlite3.Error as exc:
        print(
            f"[skills] не удалось прочитать справочник навыков: {exc}",
            file=sys.stderr,
        )
        return {}
    finally:
        if conn is not None:
            conn.close()
    return {str(r[0]): str(r[1] or f"Навык {r[0]}") for r in rows}


def _skill_id_order(skill_id: str):
    """Ключ сортировки навыков: числовые id — по возрастанию."""
    try:
        return (0, int(skill_id), "")
    except (TypeError, ValueError):
        return (1, 0, str(skill_id))


@dataclass(frozen=True)
class ClassSkillRow:
    """Строка матрицы навыков: навык и его значения по ученикам (0..1)."""

    skill_id: str
    skill_name: str
    task_type: int
    values: tuple[float, ...]

    @property
    def best(self) -> float:
        """Максимальная сформированность навыка в классе."""
        return max(self.values) if self.values else 0.0


@dataclass(frozen=True)
class ClassSkillsMatrix:
    """Матрица «навык × ученик» с долей сформированности (0..1)."""

    students: tuple[str, ...]
    skills: tuple[ClassSkillRow, ...]


def load_class_skills_matrix(
    db_path: str, klass: str, academic_year: str | None = None
) -> ClassSkillsMatrix:
    """Сводная матрица навыков класса: строки — навыки, столбцы — ученики.

    В отличие от ``load_class_skills`` в столбцы попадают все ученики
    класса (даже без начатых навыков) — так видно картину по всему
    классу, а не только по активным ученикам.
    """
    if not os.path.isfile(db_path):
        return ClassSkillsMatrix((), ())
    year = str(academic_year or "").strip()
    conn = None
    try:
        conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
        sql = "SELECT id, lname, fname, skills FROM students WHERE klass = ?"
        params: list = [klass]
        if year:
            sql += " AND academic_year = ?"
            params.append(year)
        sql += " ORDER BY lname, fname"
        rows = conn.execute(sql, params).fetchall()
        catalog = conn.execute(
            "SELECT skill_id, skill_name, task_type FROM skills"
        ).fetchall()
    except sqlite3.Error as exc:
        print(
            f"[skills] не удалось прочитать матрицу навыков: {exc}",
            file=sys.stderr,
        )
        return ClassSkillsMatrix((), ())
    finally:
        if conn is not None:
            conn.close()

    year_skills = _year_skills(db_path, year, klass=klass) if year else {}
    students: list[str] = []
    per_student: list[dict[str, float]] = []
    active_ids: set[str] = set()
    for student_id, lname, fname, skills_json in rows:
        fio = f"{str(lname or '').strip()} {str(fname or '').strip()}".strip()
        if not fio:
            continue
        if year:
            raw = {
                str(skill_id): value
                for skill_id, value in year_skills.get(int(student_id), {}).items()
            }
        else:
            try:
                raw = json.loads(skills_json) if skills_json else {}
            except (json.JSONDecodeError, TypeError):
                raw = {}
        values: dict[str, float] = {}
        if isinstance(raw, dict):
            for key, value in raw.items():
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                if number > 0:
                    skill_id = str(key)
                    values[skill_id] = number
                    active_ids.add(skill_id)
        students.append(fio)
        per_student.append(values)

    if not active_ids:
        return ClassSkillsMatrix((), ())

    meta: dict[str, tuple[str, int]] = {}
    for skill_id, skill_name, task_type in catalog:
        try:
            task_type = int(task_type or 0)
        except (TypeError, ValueError):
            task_type = 0
        meta[str(skill_id)] = (
            str(skill_name or f"Навык {skill_id}"),
            task_type,
        )

    known_ids = [sid for sid in meta if sid in active_ids]
    known_ids.sort(key=lambda sid: (meta[sid][1], _skill_id_order(sid), meta[sid][0]))
    extra_ids = sorted(active_ids.difference(known_ids), key=_skill_id_order)
    ordered_ids = known_ids + extra_ids

    skills = tuple(
        ClassSkillRow(
            skill_id=sid,
            skill_name=meta.get(sid, (f"Навык {sid}", 0))[0],
            task_type=meta.get(sid, (f"Навык {sid}", 0))[1],
            values=tuple(values.get(sid, 0.0) for values in per_student),
        )
        for sid in ordered_ids
    )
    return ClassSkillsMatrix(tuple(students), skills)


__all__ = [
    "STATUS_IN_PROGRESS",
    "STATUS_MASTERED",
    "STATUS_NOT_STARTED",
    "ClassSkillRow",
    "ClassSkillsMatrix",
    "ClassSkillsRow",
    "SkillInfo",
    "StudentSkillsReport",
    "load_class_skills",
    "load_class_skills_matrix",
    "load_skill_names",
    "load_student_skills",
    "read_classes",
    "status_for",
]
