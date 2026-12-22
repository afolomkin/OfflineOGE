"""Генератор рекомендаций — анализ сформированности навыков по заданиям."""

import json
import os
import sqlite3

from app.core import test_history_repo
from app.core.skill_rules import level_label, task_number as slot_task_number

#: Размер пачки в ``IN (...)``: SQLite ограничивает число параметров, а один
#: вариант — это единицы заданий, так что на практике цикл делает один запрос.
SQL_CHUNK_SIZE = 500

# ──────────────────────────────────────────────────────── Состояния навыка
_FALLBACK_SKILL_NAMES: dict[int, list[str]] = {
    1: ["Поиск информации в тексте", "Анализ текстовых данных"],
    2: ["IP-адресация", "Сетевые протоколы"],
    3: ["Логические таблицы", "Истинность высказываний"],
    4: ["Пути в графах", "Поиск кратчайшего пути"],
    5: ["Формулы в электронных таблицах"],
    6: ["Исполнители алгоритмов", "Анализ программ"],
    7: ["Кодирование информации", "ASCII / Unicode"],
    8: ["Поиск в базах данных", "Фильтрация записей"],
    9: ["Обработка числовых массивов"],
    10: ["Системы счисления", "Перевод между системами"],
}


def _fallback_skill_names(task_num: int) -> list[str]:
    """Имена-заглушки для заданий без привязки навыков.

    Набор названий относится к информатике, поэтому для других предметов
    используется нейтральное «Задание №N».
    """
    try:
        from app.core.subject_profile import current_profile
        subject = current_profile().name.strip().lower()
    except Exception:
        subject = ""
    if not subject or subject.startswith("информатик"):
        names = _FALLBACK_SKILL_NAMES.get(task_num, [])
        if names:
            return names
    return [f"Задание №{task_num}"]


# =====================================================================
# Подготовка данных
# =====================================================================

def _load_skills_data(db_path: str, task_ids: list[str] | None = None) -> dict:
    """Загружает task_skills, skills и students.skills JSON.

    ``task_ids`` — задания текущего варианта. Рекомендации строятся только по
    ним, поэтому полная таблица ``task_skills`` (тысячи строк) не читается:
    выборка сужается до этих заданий пачками по ``SQL_CHUNK_SIZE``.
    ``None`` — читать таблицу целиком (прежнее поведение для вызовов без
    известного набора заданий).

    Возвращает:
        {
            "skill_map": {skill_id: skill_name},
            "task_skills": {task_id: [(skill_id, weight), ...]},
            "type_skills": {task_type: [(skill_id, skill_name), ...]},
        }
    """
    result: dict = {
        "skill_map": {},
        "task_skills": {},
        "type_skills": {},
    }
    if not os.path.exists(db_path):
        return result
    try:
        from app.core.db_pool import read_connection

        with read_connection(db_path, timeout=5.0) as conn:
            c = conn.cursor()

            # skills table
            try:
                c.execute("SELECT skill_id, task_type, skill_name FROM skills")
                for sid, tt, sname in c.fetchall():
                    result["skill_map"][sid] = sname
                    result["type_skills"].setdefault(tt, []).append((sid, sname))
            except sqlite3.OperationalError:
                pass

            # task_skills table
            try:
                if task_ids is None:
                    # ORDER BY rowid — порядок навыков внутри задания не должен
                    # зависеть от плана запроса (раньше его задавал скан таблицы).
                    c.execute(
                        "SELECT task_id, skill_id, weight FROM task_skills ORDER BY rowid"
                    )
                    for tid, sid, w in c.fetchall():
                        result["task_skills"].setdefault(tid, []).append((sid, w))
                else:
                    unique_ids = list(dict.fromkeys(task_ids))
                    for start in range(0, len(unique_ids), SQL_CHUNK_SIZE):
                        chunk = unique_ids[start : start + SQL_CHUNK_SIZE]
                        placeholders = ",".join("?" for _ in chunk)
                        c.execute(
                            "SELECT task_id, skill_id, weight FROM task_skills "
                            f"WHERE task_id IN ({placeholders}) ORDER BY rowid",
                            chunk,
                        )
                        for tid, sid, w in c.fetchall():
                            result["task_skills"].setdefault(tid, []).append((sid, w))
            except sqlite3.OperationalError:
                pass
    except Exception:
        pass
    return result


def _load_student_skills(db_path: str, student_id: int) -> dict[str, float]:
    """Загружает JSON навыков ученика из students.skills."""
    if not os.path.exists(db_path):
        return {}
    try:
        from app.core.db_pool import read_connection

        with read_connection(db_path, timeout=5.0) as conn:
            c = conn.cursor()
            c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
            row = c.fetchone()
        if row and row[0]:
            return json.loads(row[0])
    except Exception:
        pass
    return {}


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def task_microskills(
    db_path: str,
    student_id: int,
    task_id: str,
    number: int,
) -> list[tuple[str, float]]:
    """Микронавыки одного задания и освоенность ученика: слабые первыми.

    ``task_id`` — ``"номер/файл"``. Если к заданию не привязаны микронавыки,
    возвращается общий уровень задания (``task_N`` из ``students.skills``).
    """
    if not task_id:
        return []
    data = _load_skills_data(db_path, [task_id])
    student_skills = _load_student_skills(db_path, student_id)
    skill_map = data["skill_map"]

    skills: list[tuple[str, float]] = []
    seen: set[int] = set()
    for skill_id, _weight in data["task_skills"].get(task_id, []):
        if skill_id in seen:
            continue
        seen.add(skill_id)
        try:
            value = _clamp(float(student_skills.get(str(skill_id), 0.0)))
        except (TypeError, ValueError):
            value = 0.0
        skills.append((skill_map.get(skill_id) or f"Навык №{skill_id}", value))

    if not skills:
        try:
            fallback = _clamp(float(student_skills.get(f"task_{number}", 0.0)))
        except (TypeError, ValueError):
            fallback = 0.0
        if f"task_{number}" in student_skills:
            skills.append((f"Задание №{number}", fallback))

    skills.sort(key=lambda item: item[1])
    return skills


def _get_skill_name(
    skill_id: int,
    task_type: int,
    skill_map: dict,
    used_names: set,
) -> str:
    """Возвращает имя навыка: из БД или fallback, без повторов."""
    if skill_id in skill_map:
        return skill_map[skill_id]
    for fb in _fallback_skill_names(task_type):
        if fb not in used_names:
            return fb
    return f"Задание №{task_type}"


# =====================================================================
# Основной анализ навыков по заданиям теста
# =====================================================================

def _skill_analysis(
    db_path: str,
    student_id: int,
    current_tasks: dict[str, dict],
    scores: list[int],
) -> list[str]:
    """Главный блок: по каждому заданию теста показывает какие навыки
    оно формирует и на сколько они сейчас сформированы."""

    recs: list[str] = []
    numbered: list[tuple[int, dict]] = []
    for task_num_str, task_data in current_tasks.items():
        number = slot_task_number(task_num_str, task_data)
        if number is not None:
            numbered.append((number, task_data))
    numbered.sort(key=lambda item: item[0])

    # Рекомендации читают навыки только тех заданий, что есть в варианте,
    # поэтому в загрузку уходит ровно этот набор task_id.
    variant_task_ids = [
        f"{number}/{task_data.get('image', '')}"
        for number, task_data in numbered
    ]
    sd = _load_skills_data(db_path, variant_task_ids)
    student_skills = _load_student_skills(db_path, student_id)
    skill_map = sd["skill_map"]
    task_skills = sd["task_skills"]
    used_names: set = set()

    for tn, task_data in numbered:
        image = task_data.get("image", "")
        is_solved = task_data.get("is_solved", 0)
        task_id = f"{tn}/{image}"
        solved_skills = task_skills.get(task_id, [])

        if not solved_skills:
            # Нет привязки навыков — используем названия-заглушки
            fb_names = _fallback_skill_names(tn)
            for fb in fb_names:
                if fb not in used_names:
                    used_names.add(fb)
                    val = student_skills.get(f"task_{tn}", 0.0)
                    pct = min(int(val * 100), 100)
                    label = level_label(val)
                    icon = "✅" if is_solved else "❌"
                    recs.append(
                        f"{icon} Задание №{tn} — {fb}: сформирован на {pct}% ({label})"
                    )
                    if is_solved and val <= 0.4:
                        recs.append(
                            f"   ➜ Рекомендация: продолжай решать задания №{tn} для закрепления навыка"
                        )
                    elif not is_solved and val <= 0.6:
                        recs.append(
                            f"   ➜ Рекомендация: повтори тему и потренируйся на заданиях №{tn}"
                        )
            continue

        # Есть привязка к навыкам — показываем каждый
        seen_sids = set()
        for sid, weight in solved_skills:
            if sid in seen_sids:
                continue
            seen_sids.add(sid)
            skey = str(sid)
            name = _get_skill_name(sid, tn, skill_map, used_names)
            used_names.add(name)
            val = student_skills.get(skey, 0.0)
            pct = min(int(val * 100), 100)
            label = level_label(val)
            icon = "✅" if is_solved else "❌"

            if is_solved:
                recs.append(
                    f"{icon} Задание №{tn} — навык «{name}»: {pct}% ({label})"
                )
                if val <= 0.4:
                    recs.append(
                        f"   ➜ Совет: навык ещё не закреплён — повторяй задания этого типа"
                    )
            else:
                recs.append(
                    f"{icon} Задание №{tn} — навык «{name}»: {pct}% ({label})"
                )
                if val <= 0.6:
                    recs.append(
                        f"   ➜ Рекомендация: удели внимание навыку «{name}» — уровень низкий"
                    )
                else:
                    recs.append(
                        f"   ➜ Рекомендация: потренируйся дополнительно, чтобы закрепить"
                    )

    return recs


# =====================================================================
# Вспомогательные блоки
# =====================================================================

def _load_history(db_path: str, student_id: int) -> list[dict]:
    """Одна проходка по истории ученика.

    Данные нужны двум блокам сразу — сравнению с прошлым тестом и
    накопительному счёту, — поэтому читаются один раз и передаются дальше.
    """
    try:
        return list(test_history_repo.iter_records(db_path, student_id=student_id))
    except Exception:
        return []


def _improvement_feedback(
    db_path: str,
    student_id: int,
    current_score: int,
    scores: list[int],
    records: list[dict] | None = None,
    task_numbers: list[int] | None = None,
) -> list[str]:
    """Сравнение с предыдущим тестом."""
    recs: list[str] = []
    if not os.path.exists(db_path):
        return recs
    try:
        my_records = (
            list(records) if records is not None else _load_history(db_path, student_id)
        )
        my_records.sort(key=lambda r: r.get("test_date", ""), reverse=True)

        if len(my_records) >= 2:
            prev = my_records[1]
            prev_score = prev.get("total_score", 0)
            diff = current_score - prev_score
            if diff > 0:
                recs.append(
                    f"📈 Результат выше на {diff} балл(а) по сравнению с прошлым тестом!"
                )
                prev_tasks = prev.get("tasks", {})
                if not isinstance(prev_tasks, dict):
                    prev_tasks = {}
                numbers = (
                    list(task_numbers)
                    if task_numbers is not None
                    else [i + 1 for i in range(len(scores))]
                )
                improved_tasks = []
                for i, number in enumerate(numbers):
                    if i >= len(scores) or scores[i] != 1:
                        continue
                    prev_solved = False
                    for key, slot in prev_tasks.items():
                        if not isinstance(slot, dict):
                            continue
                        if slot_task_number(key, slot) != number:
                            continue
                        try:
                            if int(slot.get("is_solved", 0) or 0):
                                prev_solved = True
                                break
                        except (TypeError, ValueError):
                            continue
                    if not prev_solved:
                        improved_tasks.append(str(number))
                if improved_tasks:
                    recs.append(
                        f"   ➜ Улучшил(а) результат в заданиях №{', '.join(improved_tasks)}"
                    )
            elif diff < 0:
                recs.append(
                    f"📉 Результат ниже на {abs(diff)} балл(а), чем в прошлый раз. "
                    "Проанализируй ошибки!"
                )
            if scores and current_score == len(scores):
                recs.append("🏆 Идеальный результат! Все задания решены верно!")
    except Exception:
        pass
    return recs


def _time_feedback(time_str: str, duration_minutes: int = 150) -> list[str]:
    """По времени прохождения — пороги относительно длительности варианта."""
    recs: list[str] = []
    parts = time_str.split(":")
    if len(parts) == 2:
        try:
            minutes = int(parts[0])
            if int(parts[1]) > 0:
                minutes += 1
        except ValueError:
            minutes = 0
    else:
        minutes = 0

    fast_limit = max(1, round(int(duration_minutes) / 15))
    slow_limit = max(1, round(int(duration_minutes) / 5))
    if minutes < fast_limit:
        recs.append(f"⏱ Уложился(ась) в {time_str} — отличный темп!")
    elif minutes > slow_limit:
        recs.append(f"⏱ Постарайся уложиться быстрее {time_str} — это сэкономит время на экзамене")
    return recs


def _theory_feedback(
    theory_used_tasks: dict[int, int],
    theory_available: bool,
) -> list[str]:
    """По использованию теории."""
    recs: list[str] = []
    used = sum(theory_used_tasks.values())
    if theory_available and used == 0:
        recs.append("📖 Ты ни разу не открыл(а) теорию — а она помогла бы в сложных заданиях")
    elif used > 0:
        recs.append(f"📖 Использовал(а) теорию в {used} задании(ях) — правильный подход!")
    return recs


def _cumulative_feedback(
    db_path: str,
    student_id: int,
    records: list[dict] | None = None,
) -> list[str]:
    """Суммарный счёт правильных ответов."""
    recs: list[str] = []
    if not os.path.exists(db_path):
        return recs
    try:
        total_correct = 0
        history_iter = (
            records if records is not None else _load_history(db_path, student_id)
        )
        for record in history_iter:
            total_correct += record.get("total_score", 0)
        if total_correct >= 10:
            milestone = (total_correct // 10) * 10
            recs.append(f"🎯 Уже {milestone} правильно решённых заданий за всё время!")
    except Exception:
        pass
    return recs


# =====================================================================
# Главная функция
# =====================================================================

def generate_recommendations(
    db_path: str,
    student_id: int,
    scores: list[int],
    grade: int,
    time_str: str,
    theory_used_tasks: dict[int, int],
    current_tasks: dict[str, dict],
    level: int = 0,
    theory_available: bool = False,
    duration_minutes: int = 150,
    task_numbers: list[int] | None = None,
) -> list[str]:
    """Генерирует список рекомендаций на основе данных теста.

    Основной упор — на сформированность навыков по каждому заданию.
    """
    recs: list[str] = []

    # 1. Оценка
    if grade >= 4:
        recs.append(f"Оценка {grade} — хороший результат! Так держать!")
    elif grade == 3:
        recs.append(f"Оценка {grade} — есть куда расти, проанализируй ошибки")
    else:
        recs.append(f"Оценка {grade} — не расстраивайся, в следующий раз будет лучше!")

    # 2. Анализ навыков по заданиям (главный блок)
    skill_recs = _skill_analysis(db_path, student_id, current_tasks, scores)
    recs.extend(skill_recs)

    # 3. Сравнение с прошлым
    # История читается один раз на оба блока (3 и 6): сравнение с прошлым
    # тестом и накопительный счёт считают по одним и тем же записям.
    history = _load_history(db_path, student_id)
    try:
        recs.extend(
            _improvement_feedback(
                db_path,
                student_id,
                sum(scores),
                scores,
                history,
                task_numbers=task_numbers,
            )
        )
    except Exception:
        pass

    # 4. Время
    recs.extend(_time_feedback(time_str, duration_minutes))

    # 5. Теория
    recs.extend(_theory_feedback(theory_used_tasks, theory_available))

    # 6. Накопления
    try:
        recs.extend(_cumulative_feedback(db_path, student_id, history))
    except Exception:
        pass

    return recs
