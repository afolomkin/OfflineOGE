"""Чистая логика Flet-модуля «Тестирование».

Здесь нет Flet-контролов: только работа с SQLite, банком заданий, активными
сессиями и подсчётом результата. Это повторяет legacy-логику из
``app/testing/training.py`` и ``app/testing/oge_variant.py``, но без tk/ctk.
"""
from __future__ import annotations

import json
import os
import random
import socket
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date

from app.core import log_repo, settings_repo, test_history_repo
from app.core.tasks_repository import get_answer_map


@dataclass(frozen=True)
class Student:
    id: int
    klass: str
    lname: str
    fname: str
    och: str
    avg: float
    level: int

    @property
    def key(self) -> str:
        return f"{self.klass}_{self.lname}_{self.fname}_{self.och}"

    @property
    def fio(self) -> str:
        return " ".join(x for x in [self.lname, self.fname, self.och] if x)


@dataclass
class TestingSession:
    student: Student
    variant: str
    test_date: str
    images: list[str]
    answers: list[str]
    elapsed_times: dict[int, float]
    theory_total: int = 0
    total_spent_before: float = 0.0
    restored: bool = False


@dataclass(frozen=True)
class FinishResult:
    total_score: int
    grade: int
    duration: str
    task_results: list[tuple[int, str, bool]]
    task_marks: list[int]


PRIORITY_COEFFICIENTS = {
    "высокий": 1.5,
    "средний": 1.0,
    "низкий": 0.5,
}

_DIR_CACHE: dict[str, tuple[float, list[str]]] = {}
_DIR_CACHE_LOCK = threading.Lock()


def db_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db")


def list_students(base_path: str) -> list[Student]:
    database_path = db_path(base_path)
    if not os.path.exists(database_path):
        return []
    try:
        conn = sqlite3.connect(database_path)
        try:
            rows = conn.execute(
                "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
                "COALESCE(avg, 0.0), COALESCE(level, 0), id "
                "FROM students ORDER BY klass, lname, fname"
            ).fetchall()
        finally:
            conn.close()
    except Exception as exc:
        print(f"Ошибка при чтении students из database.db: {exc}")
        return []

    return [
        Student(
            id=int(row[6]),
            klass=str(row[0] or ""),
            lname=str(row[1] or ""),
            fname=str(row[2] or ""),
            och=str(row[3] or ""),
            avg=float(row[4] or 0.0),
            level=int(row[5] or 0),
        )
        for row in rows
    ]


def group_students(students: list[Student]) -> dict[str, dict[str, dict[str, list[Student]]]]:
    grouped: dict[str, dict[str, dict[str, list[Student]]]] = {}
    for student in students:
        if not student.klass:
            continue
        grouped.setdefault(student.klass, {}).setdefault(student.lname, {}).setdefault(
            student.fname, []
        ).append(student)
    return grouped


def get_sessions(base_path: str) -> dict:
    path = os.path.join(base_path, "active_sessions.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def get_cached_sessions(base_path: str) -> dict:
    """Возвращает active_sessions.json через state.extra."""
    from fapp.state import state

    if not base_path:
        return {}
    if (
        state.extra.get("testing_sessions_path") == base_path
        and "testing_sessions" in state.extra
    ):
        return state.extra["testing_sessions"]
    sessions = get_sessions(base_path)
    state.extra["testing_sessions"] = sessions
    state.extra["testing_sessions_path"] = base_path
    return sessions


def refresh_cached_sessions(base_path: str) -> dict:
    """Перечитывает active_sessions.json и обновляет state.extra."""
    from fapp.state import state

    sessions = get_sessions(base_path) if base_path else {}
    state.extra["testing_sessions"] = sessions
    state.extra["testing_sessions_path"] = base_path
    return sessions


def save_sessions(base_path: str, sessions: dict) -> None:
    path = os.path.join(base_path, "active_sessions.json")
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(sessions, fp, ensure_ascii=False, indent=4)
    from fapp.state import state
    state.extra["testing_sessions"] = sessions
    state.extra["testing_sessions_path"] = base_path


def delete_session(base_path: str, student_key: str) -> None:
    sessions = get_cached_sessions(base_path)
    if student_key in sessions:
        del sessions[student_key]
        save_sessions(base_path, sessions)


def generate_variant_number(base_path: str) -> str:
    used_numbers = test_history_repo.used_variant_ids(db_path(base_path))
    for _ in range(1000):
        new_number = random.randint(1_000_000, 9_999_999)
        if new_number not in used_numbers:
            return str(new_number)
    raise RuntimeError("Не удалось подобрать уникальный номер варианта")


def _weighted_choice_with_skills(
    files_with_names: list[tuple[str, str]],
    student_skills: dict[str, float],
    preloaded_skills: dict[str, list[tuple[str, float, str]]],
    task_number: int,
) -> str | None:
    if not files_with_names:
        return None

    file_scores: list[tuple[str, float]] = []
    for filepath_item, filename in files_with_names:
        task_skills = preloaded_skills.get(f"{task_number}/{filename}", [])
        if not task_skills:
            file_scores.append((filepath_item, 1.0))
            continue

        total_priority = 0.0
        for skill_id, skill_weight, skill_priority in task_skills:
            student_skill_value = student_skills.get(str(skill_id), 0.0)
            priority_coeff = PRIORITY_COEFFICIENTS.get(skill_priority, 1.0)
            total_priority += (1.0 - student_skill_value) * skill_weight * priority_coeff

        final_weight = max(0.1, total_priority / len(task_skills))
        file_scores.append((filepath_item, final_weight))

    total_weight = sum(weight for _, weight in file_scores)
    if total_weight <= 0:
        return random.choice([path for path, _weight in file_scores])

    marker = random.uniform(0, total_weight)
    cumulative = 0.0
    for filepath_item, weight in file_scores:
        cumulative += weight
        if marker <= cumulative:
            return filepath_item
    return file_scores[-1][0]


def _get_task_cache(base_path: str) -> dict:
    """Кэширует tasks + task_skills в state.extra (данные меняются редко)."""
    from fapp.state import state

    cache_key = f"_task_cache_{base_path}"
    cached = state.extra.get(cache_key)
    if cached is not None:
        return cached

    tasks_by_level: dict[int, dict[int, list[str]]] = {}
    all_task_skills: dict[str, list[tuple[str, float, str]]] = {}

    try:
        conn = sqlite3.connect(db_path(base_path))
        try:
            # Все задания одним запросом
            rows = conn.execute("SELECT image_path, level FROM tasks").fetchall()
            for image_path, level in rows:
                normalized = str(image_path).strip().replace("\\", "/").lstrip("/")
                parts = normalized.split("/")
                if len(parts) >= 2:
                    try:
                        task_num = int(parts[0])
                        if 1 <= task_num <= 10:
                            fname = parts[1]
                            tasks_by_level.setdefault(int(level), {}).setdefault(task_num, []).append(fname)
                    except ValueError:
                        pass

            # Все task_skills одним запросом
            rows = conn.execute(
                """
                SELECT ts.task_id, ts.skill_id, ts.weight, s.priority
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                """
            ).fetchall()
            for task_id, skill_id, weight, priority in rows:
                all_task_skills.setdefault(str(task_id), []).append(
                    (str(skill_id), float(weight or 0.0), str(priority or "средний"))
                )
        finally:
            conn.close()
    except Exception:
        pass

    cache = {"tasks_by_level": tasks_by_level, "all_task_skills": all_task_skills}
    state.extra[cache_key] = cache
    return cache


def invalidate_task_cache(base_path: str) -> None:
    """Вызывать после изменения заданий/навыков в админке."""
    from fapp.state import state
    state.extra.pop(f"_task_cache_{base_path}", None)
    prefix = os.path.abspath(base_path) + os.sep
    with _DIR_CACHE_LOCK:
        for path in list(_DIR_CACHE):
            if os.path.abspath(path).startswith(prefix):
                _DIR_CACHE.pop(path, None)


def _list_dir_cached(directory_path: str) -> list[str]:
    try:
        mtime = os.path.getmtime(directory_path)
    except OSError:
        return []

    with _DIR_CACHE_LOCK:
        cached = _DIR_CACHE.get(directory_path)
        if cached and cached[0] == mtime:
            return list(cached[1])

    try:
        files = [
            f for f in os.listdir(directory_path)
            if os.path.isfile(os.path.join(directory_path, f))
        ]
    except OSError:
        files = []

    with _DIR_CACHE_LOCK:
        _DIR_CACHE[directory_path] = (mtime, files)
    return list(files)


def _generate_variant_images_batch(base_path: str, student: Student) -> list[str]:
    """Генерирует вариант: кэш задач + 1 запрос навыков + параллельный os.listdir."""
    from concurrent.futures import ThreadPoolExecutor

    # 1. Кэш tasks + task_skills (из state.extra или 1 коннект)
    task_cache = _get_task_cache(base_path)
    tasks_by_level = task_cache["tasks_by_level"]
    all_task_skills = task_cache["all_task_skills"]

    # 2. Навыки студента (1 коннект)
    student_skills: dict[str, float] = {}
    try:
        conn = sqlite3.connect(db_path(base_path))
        row = conn.execute(
            "SELECT skills FROM students WHERE id = ?",
            (student.id,),
        ).fetchone()
        conn.close()
        if row and row[0]:
            parsed = json.loads(row[0])
            if isinstance(parsed, dict):
                student_skills = {str(k): float(v) for k, v in parsed.items()}
    except Exception:
        pass

    # 3. Параллельный os.listdir для всех 10 папок
    dir_contents: dict[int, list[str]] = {}
    def _list_dir(task_number: int) -> tuple[int, list[str]]:
        directory_path = os.path.join(base_path, str(task_number))
        return task_number, _list_dir_cached(directory_path)

    missing_tasks = [
        tn
        for tn in range(1, 11)
        if os.path.join(base_path, str(tn)) not in _DIR_CACHE
    ]
    if missing_tasks:
        with ThreadPoolExecutor(max_workers=min(10, len(missing_tasks))) as pool:
            futures = [pool.submit(_list_dir, tn) for tn in missing_tasks]
            for f in futures:
                tn, files = f.result()
                dir_contents[tn] = files
    for tn in range(1, 11):
        if tn not in dir_contents:
            dir_contents[tn] = _list_dir_cached(os.path.join(base_path, str(tn)))

    # 4. Выбор заданий
    images: list[str] = []
    student_level = int(student.level)
    level_tasks = tasks_by_level.get(student_level, {})

    for task_number in range(1, 11):
        files_list = dir_contents.get(task_number, [])
        level_filenames = level_tasks.get(task_number, [])
        candidates = sorted(set(level_filenames) & set(files_list))

        directory_path = os.path.join(base_path, str(task_number))

        if not candidates:
            if files_list:
                images.append(os.path.join(directory_path, random.choice(files_list)))
            continue

        files_with_names = [
            (os.path.join(directory_path, filename), filename)
            for filename in candidates
        ]
        preloaded_skills = {
            f"{task_number}/{fn}": all_task_skills.get(f"{task_number}/{fn}", [])
            for fn in candidates
        }
        selected = _weighted_choice_with_skills(
            files_with_names,
            student_skills,
            preloaded_skills,
            task_number,
        )
        if selected:
            images.append(selected)

    return images


def generate_variant_images(base_path: str, student: Student) -> list[str]:
    return _generate_variant_images_batch(base_path, student)


def build_session(
    base_path: str,
    student: Student,
    restore: bool = False,
    test_date: date | None = None,
) -> TestingSession:
    sessions = get_cached_sessions(base_path)
    saved = sessions.get(student.key) if restore else None
    if saved:
        return TestingSession(
            student=student,
            variant=str(saved.get("variant", generate_variant_number(base_path))),
            test_date=str(saved.get("date", date.today().isoformat())),
            images=[str(path) for path in saved.get("images", [])],
            answers=[str(value) for value in saved.get("answers", [])],
            elapsed_times={
                int(k): float(v) for k, v in dict(saved.get("elapsed_times", {})).items()
            },
            theory_total=int(saved.get("theory_total", 0) or 0),
            total_spent_before=float(saved.get("total_spent_before", 0) or 0.0),
            restored=True,
        )

    return TestingSession(
        student=student,
        variant=generate_variant_number(base_path),
        test_date=(test_date or date.today()).isoformat(),
        images=generate_variant_images(base_path, student),
        answers=[""] * 10,
        elapsed_times={},
    )


def save_for_later(
    base_path: str,
    session: TestingSession,
    answers: list[str],
    elapsed_times: dict[int, float],
    session_duration: float,
) -> None:
    sessions = get_cached_sessions(base_path)
    sessions[session.student.key] = {
        "variant": session.variant,
        "date": session.test_date,
        "images": list(session.images),
        "answers": list(answers),
        "elapsed_times": {str(k): float(v) for k, v in elapsed_times.items()},
        "theory_total": int(session.theory_total),
        "total_spent_before": float(session.total_spent_before + session_duration),
    }
    save_sessions(base_path, sessions)


def can_show_theory(base_path: str, student: Student) -> bool:
    try:
        permission_level = settings_repo.get_int_setting(
            base_path, "theory_perm_level", -1
        )
    except Exception:
        permission_level = -1
    return permission_level != -1 and student.level <= permission_level


def theory_path(base_path: str, task_number: int) -> str:
    return os.path.join(base_path, "teoriya", f"{task_number}.jpg")


def finish_session(
    base_path: str,
    session: TestingSession,
    answers: list[str],
    elapsed_times: dict[int, float],
    duration_seconds: float,
    theory_used_tasks: dict[int, int],
) -> FinishResult:
    answer_map = get_answer_map(base_path)
    image_names = [os.path.basename(path) for path in session.images[:10]]

    task_results: list[tuple[int, str, bool]] = []
    task_marks: list[int] = []
    total_score = 0

    for idx in range(10):
        image_name = image_names[idx] if idx < len(image_names) else ""
        user_answer = answers[idx].strip().lower() if idx < len(answers) else ""
        right_answer = answer_map.get(image_name)
        is_solved = bool(right_answer and user_answer == right_answer)
        task_results.append((idx + 1, image_name, is_solved))
        task_marks.append(1 if is_solved else 0)
        if is_solved:
            total_score += 1
        elif image_name:
            log_repo.append_mistake(base_path, f"/{idx + 1}/{image_name}")

    _update_student_skills_after_test(
        session.student.key,
        task_results,
        base_path,
        theory_used_tasks,
    )

    grade = _calculate_grade(total_score)
    duration = _format_duration(duration_seconds)
    per_task_times = [_format_task_time(elapsed_times.get(idx, 0.0)) for idx in range(10)]
    tasks_payload = {
        str(idx + 1): {
            "image": image_names[idx] if idx < len(image_names) else "",
            "answer": answers[idx].strip() if idx < len(answers) and answers[idx].strip() else "0",
            "is_solved": task_marks[idx],
            "time": per_task_times[idx],
            "theory_used": int(theory_used_tasks.get(idx + 1, 0)),
        }
        for idx in range(10)
    }

    delete_session(base_path, session.student.key)
    test_history_repo.insert_test_record(
        db_path(base_path),
        student_id=session.student.id,
        test_date=session.test_date,
        duration=duration,
        total_score=total_score,
        grade=grade,
        theory_total=session.theory_total,
        computer_name=os.environ.get("COMPUTERNAME", socket.gethostname()),
        tasks=tasks_payload,
        explicit_id=int(session.variant) if str(session.variant).isdigit() else None,
    )

    _update_student_average_marks(base_path)
    _update_student_levels(base_path)

    return FinishResult(
        total_score=total_score,
        grade=grade,
        duration=duration,
        task_results=task_results,
        task_marks=task_marks,
    )


def _format_duration(seconds: float) -> str:
    safe_seconds = max(0, int(seconds))
    return f"{safe_seconds // 60:02d}:{safe_seconds % 60:02d}"


def _format_task_time(seconds: float) -> str:
    safe_seconds = max(0, int(seconds))
    return f"{safe_seconds // 60}.{safe_seconds % 60:02d}"


def _calculate_grade(total_score: int) -> int:
    if total_score >= 9:
        return 5
    if total_score >= 6:
        return 4
    if total_score >= 4:
        return 3
    return 2


def _update_student_average_marks(base_path: str) -> None:
    database_path = db_path(base_path)
    students = list_students(base_path)
    if not students:
        return
    student_index = {
        f"{student.klass} {student.lname} {student.fname} {student.och}": student
        for student in students
    }
    sums = {key: {"sum": 0.0, "count": 0} for key in student_index}

    for line in test_history_repo.read_legacy_lines(database_path):
        fields = line.strip().split("|")
        if len(fields) < 49:
            continue
        student_key = (
            f"{fields[3].strip()} {fields[4].strip()} "
            f"{fields[5].strip()} {fields[6].strip()}"
        )
        try:
            mark = float(fields[48])
        except ValueError:
            continue
        if student_key in sums:
            sums[student_key]["sum"] += mark
            sums[student_key]["count"] += 1

    try:
        conn = sqlite3.connect(database_path)
        try:
            for key, totals in sums.items():
                avg_mark = (
                    round(totals["sum"] / totals["count"], 2)
                    if totals["count"] > 0
                    else 3.0
                )
                conn.execute(
                    "UPDATE students SET avg = ? WHERE id = ?",
                    (avg_mark, student_index[key].id),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        print(f"Ошибка при обновлении среднего балла в database.db: {exc}")


def _update_student_levels(base_path: str) -> None:
    database_path = db_path(base_path)
    if not os.path.exists(database_path):
        return
    try:
        conn = sqlite3.connect(database_path)
        try:
            conn.execute(
                "UPDATE students SET level = CASE "
                "WHEN COALESCE(avg, 0) <= 4 THEN 0 "
                "WHEN COALESCE(avg, 0) <= 4.5 THEN 1 "
                "ELSE 2 END"
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        print(f"Ошибка при обновлении уровня учеников: {exc}")


def _update_student_skills_after_test(
    student_key: str,
    task_results: list[tuple[int, str, bool]],
    base_path: str,
    theory_used_tasks: dict[int, int],
) -> None:
    parts = student_key.split("_")
    if len(parts) < 4:
        return
    database_path = db_path(base_path)
    if not os.path.exists(database_path):
        return

    try:
        conn = sqlite3.connect(database_path)
        try:
            row = conn.execute(
                "SELECT id, skills FROM students "
                "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                "AND COALESCE(och, '') = ? LIMIT 1",
                (parts[0], parts[1], parts[2], parts[3]),
            ).fetchone()
            if not row:
                return
            student_id = int(row[0])
            try:
                student_skills = json.loads(row[1]) if row[1] else {}
            except json.JSONDecodeError:
                student_skills = {}
            if not isinstance(student_skills, dict):
                student_skills = {}

            for task_num, filename, is_solved in task_results:
                task_id = f"{task_num}/{filename}"
                skill_rows = conn.execute(
                    "SELECT skill_id FROM task_skills WHERE task_id = ?",
                    (task_id,),
                ).fetchall()
                used_in_task: set[str] = set()
                for (skill_id,) in skill_rows:
                    skill_key = str(skill_id)
                    if skill_key in used_in_task:
                        continue
                    used_in_task.add(skill_key)
                    current_value = float(student_skills.get(skill_key, 0.0) or 0.0)
                    if is_solved:
                        delta = 0.15 if task_num in theory_used_tasks else 0.2
                        new_value = min(1.0, current_value + delta)
                    else:
                        new_value = current_value
                    student_skills[skill_key] = round(new_value, 2)

            conn.execute(
                "UPDATE students SET skills = ? WHERE id = ?",
                (json.dumps(student_skills, ensure_ascii=False), student_id),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        print(f"Ошибка обновления навыков ученика: {exc}")
