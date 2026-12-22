"""Офлайн-обмен тестами между учителем и учеником через файлы.

Формат пакета — ZIP-архив с расширением ``.oge``. Внутри только ``package.json``
с метаданными. Изображения и правильные ответы подтягиваются из локальной базы
учителя/ученика (базы идентичны).

Сценарий:
1. Учитель экспортирует тест (выбранный вариант + ученик + список заданий)
   → файл ``.oge``.
2. Ученик импортирует файл, программа подтягивает задания из его базы,
   ученик решает.
3. Ученик экспортирует результат (ответы, черновики, оценка) → файл ``.oge``.
4. Учитель импортирует результат → данные попадают в общую БД.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from typing import Any

from app import _state
from app.core import adaptive, anti_cheat, db_guard, drafts_repo, test_history_repo
from app.core.skill_rules import task_number as slot_task_number
from app.core.task_storage import LAYOUT_TASKS, TaskStorage, safe_task_rel_path
from app.core.utils import Utils


PACKAGE_VERSION = "1.0"
PACKAGE_EXTENSION = ".oge"


@dataclass
class OfflineTestPackage:
    """Метаданные пакета теста (экспорт учителем)."""

    package_type: str = "test"
    version: str = PACKAGE_VERSION
    student_klass: str = ""
    student_lname: str = ""
    student_fname: str = ""
    student_och: str = ""
    # Короткие дубли полей ФИО оставлены для новых и будущих пакетов.
    lname: str = ""
    fname: str = ""
    och: str = ""
    variant: str = ""
    test_date: str = ""
    task_count: int = 0
    # Список логических путей к изображениям заданий в банке (например, "1/1_3.jpg")
    images: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class OfflineResultPackage:
    """Метаданные пакета результата (экспорт учеником)."""

    package_type: str = "result"
    version: str = PACKAGE_VERSION
    student_klass: str = ""
    student_lname: str = ""
    student_fname: str = ""
    student_och: str = ""
    # Короткие дубли полей ФИО оставлены для новых и будущих пакетов.
    lname: str = ""
    fname: str = ""
    och: str = ""
    variant: str = ""
    test_date: str = ""
    academic_year: str = ""
    #: Момент сдачи работы (``YYYY-MM-DDTHH:MM:SS``). В старых пакетах нет.
    finished_at: str = ""
    #: Ключ очереди/сессии: по нему повторный импорт не создаёт дубль.
    client_uid: str = ""
    grade: int = 0
    total_score: int = 0
    total_tasks: int = 0
    time_str: str = ""
    duration_seconds: float = 0.0
    scores: list[int] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)
    tasks_payload: dict = field(default_factory=dict)
    drafts: dict = field(default_factory=dict)
    drawing_data: dict = field(default_factory=dict)
    per_task_seconds: list[float] = field(default_factory=list)
    theory_used: dict[int, int] = field(default_factory=dict)
    theory_total: int = 0
    anti_cheat: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- export test

def _logical_image_path(storage: TaskStorage, path: str) -> str:
    """Приводит путь задания к логическому виду ``"3/3_1.jpg"``.

    В вариант попадают физические пути (``.../tasks/3/3_1.jpg``), а в пакет
    нужно писать логический — он резолвится в базе ученика, где раскладка
    может быть другой. Если файл лежит вне каталога данных, оставляем то, что
    удаётся извлечь из хвоста пути.
    """
    text = str(path or "").strip()
    if not text:
        return ""

    rel = ""
    base = storage.base_path
    if base:
        try:
            candidate = os.path.relpath(os.path.abspath(text), base)
        except ValueError:  # другой диск — relpath невозможен
            candidate = ""
        if candidate and not candidate.startswith(".."):
            rel = candidate.replace("\\", "/")
            if rel.startswith(f"{LAYOUT_TASKS}/"):
                rel = rel[len(LAYOUT_TASKS) + 1 :]

    if not rel:
        # Запасной вариант: ищем хвост «<номер задания>/<файл>».
        parts = [part for part in text.replace("\\", "/").split("/") if part]
        if len(parts) >= 2 and parts[-2].isdigit():
            rel = f"{parts[-2]}/{parts[-1]}"
        else:
            rel = text
    return safe_task_rel_path(rel)


def export_test_to_file(
    filepath: str,
    student: list[str],
    variant: str,
    test_date: str,
    images: list[str],
    output_path: str,
) -> str:
    """Создаёт .oge-пакет с тестом для передачи ученику.

    Внутри только метаданные — изображения подтянутся из базы ученика.
    ``images`` могут быть как логическими путями ("1/1_3.jpg"), так и
    абсолютными — в последнем случае извлекается относительный путь.
    Возвращает путь к созданному файлу.
    """
    storage = TaskStorage(filepath)
    images_rel: list[str] = []
    for img in images:
        rel = _logical_image_path(storage, img)
        if rel:
            images_rel.append(rel)

    pkg = OfflineTestPackage(
        student_klass=student[0],
        student_lname=student[1],
        student_fname=student[2],
        student_och=student[3],
        lname=student[1],
        fname=student[2],
        och=student[3],
        variant=variant,
        test_date=test_date,
        task_count=len(images_rel),
        images=list(images_rel),
    )
    _write_zip(pkg, output_path)
    return output_path


# --------------------------------------------------------------------------- export result

def export_result_to_file(
    result_data: dict,
    output_path: str,
) -> str:
    """Создаёт .oge-пакет с результатом прохождения для передачи учителю."""
    # Лишние ключи не должны ломать экспорт: набор полей пакета расширяется,
    # а вызывающий код может принести больше, чем пакет умеет хранить.
    known = {item.name for item in fields(OfflineResultPackage)}
    unknown = sorted(key for key in result_data if key not in known)
    if unknown:
        print(f"[offline_exchange] поля не попали в пакет: {unknown}")
    pkg = OfflineResultPackage(
        **{key: value for key, value in result_data.items() if key in known}
    )
    # ФИО лежит в пакете и целыми полями, и по частям: по отдельным частям
    # `ensure_student` находит ученика точно, без разбора строки по пробелам.
    if not pkg.lname:
        pkg.lname = str(pkg.student_lname or "")
    if not pkg.fname:
        pkg.fname = str(pkg.student_fname or "")
    if not pkg.och:
        pkg.och = str(pkg.student_och or "")
    if not pkg.student_lname:
        pkg.student_lname = pkg.lname
    if not pkg.student_fname:
        pkg.student_fname = pkg.fname
    if not pkg.student_och:
        pkg.student_och = pkg.och
    if not pkg.academic_year:
        pkg.academic_year = str(getattr(_state, "current_academic_year", "") or "")
    _write_zip(pkg, output_path)
    return output_path


def _write_zip(pkg: Any, output_path: str) -> None:
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        meta: dict[str, Any] = asdict(pkg)
        zf.writestr("package.json", json.dumps(meta, ensure_ascii=False, indent=2))


# --------------------------------------------------------------------------- import test

def _package_student(meta: dict) -> list[str]:
    """Данные ученика из пакета: ``[класс, фамилия, имя, отчество, вариант, дата]``.

    Пакеты пишутся плоскими полями (``student_klass`` и т.д.). Старый ключ
    ``student`` поддерживаем для совместимости. Отдельные ``lname`` /
    ``fname`` / ``och`` точнее длинных полей: по ним ``ensure_student``
    находит ученика, не заводя дубль. В старых пакетах их нет — тогда
    работают длинные поля, как раньше.
    """
    legacy = meta.get("student")
    if isinstance(legacy, list) and legacy:
        student = [str(x) for x in legacy]
        while len(student) < 6:
            student.append("")
        return student[:6]

    def _field(main: str, short: str) -> str:
        # Сначала отдельная часть ФИО из пакета, потом длинное поле.
        return str(meta.get(short) or meta.get(main) or "")

    return [
        str(meta.get("student_klass", "")),
        _field("student_lname", "lname"),
        _field("student_fname", "fname"),
        _field("student_och", "och"),
        str(meta.get("variant", "")),
        str(meta.get("test_date", "")),
    ]


def import_test_from_file(
    package_path: str,
    filepath: str | None = None,
) -> dict:
    """Читает .oge-пакет с тестом и возвращает pending_test_data.

    Изображения хранятся как логические пути — при наличии ``filepath`` они
    резолвятся в полные через TaskStorage, чтобы TestWindow мог открыть
    картинки из локальной базы ученика.
    """
    with zipfile.ZipFile(package_path, "r") as zf:
        with zf.open("package.json") as f:
            meta = json.loads(f.read().decode("utf-8"))

    student = _package_student(meta)
    images_rel = meta.get("images", [])

    images_abs: list[str] = []
    if filepath:
        storage = TaskStorage(filepath)
        for img in images_rel:
            abs_path = storage.resolve_abs(img)
            if abs_path and os.path.exists(abs_path):
                images_abs.append(abs_path)
            else:
                # Путь уже может быть абсолютным — попробуем как есть
                if os.path.exists(img):
                    images_abs.append(img)
                else:
                    images_abs.append(img)  # оставим как есть, пусть будет ошибка позже
    else:
        images_abs = list(images_rel)

    return {
        "student": student,
        "images": images_abs,
        "offline_mode": True,
        "variant": str(student[4]) if len(student) > 4 else "",
        "test_date": student[5] if len(student) > 5 else "",
    }


# --------------------------------------------------------------------------- import result

def _apply_result_to_progress(
    filepath: str,
    student: list[str],
    tasks_payload: dict,
    academic_year: str,
) -> None:
    """Обновляет навыки, средний балл и уровни заданий после импорта.

    Обычный тест делает это в ``TestSession.finish()``; офлайн-результат
    пишется в базу только при импорте, поэтому без этого шага микронавыки
    ученика не менялись бы никогда.
    """
    results: list[tuple[int, str, bool]] = []
    theory_used_tasks: set[int] = set()
    for key, slot in (tasks_payload or {}).items():
        if not isinstance(slot, dict):
            continue
        task_num = slot_task_number(key, slot)
        if task_num is None:
            continue
        image = os.path.basename(str(slot.get("image") or ""))
        if not image:
            continue
        try:
            is_solved = bool(int(slot.get("is_solved", 0) or 0))
        except (TypeError, ValueError):
            is_solved = False
        results.append((task_num, image, is_solved))
        try:
            if int(slot.get("theory_used", 0) or 0) > 0:
                theory_used_tasks.add(task_num)
        except (TypeError, ValueError):
            pass

    if not results:
        return

    student_key = "_".join(str(x) for x in student[:4])
    # Флаг сбрасывается: в этой же сессии ученик мог уже сдать тест,
    # и тогда апдейт навыков молча пропустится.
    _state.skills_updated_flag = False
    try:
        Utils.update_student_skills_after_test(
            student_key, results, filepath, theory_used_tasks
        )
    except Exception as ex:  # noqa: BLE001
        print(f"[offline_exchange] Не удалось обновить навыки: {ex}")

    try:
        Utils(filepath).refresh_student_progress()
    except Exception as ex:  # noqa: BLE001
        print(f"[offline_exchange] Не удалось пересчитать средний балл: {ex}")

    try:
        adaptive.recalculate_task_levels_after_test(
            filepath, results, academic_year=academic_year
        )
    except Exception as ex:  # noqa: BLE001
        print(f"[offline_exchange] Не удалось пересчитать уровни заданий: {ex}")


def _academic_year_for_date(raw: str) -> str:
    """Учебный год по дате теста (сентябрь — граница)."""
    text = str(raw or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            year, month = int(text[:4]), int(text[5:7])
        except ValueError:
            return ""
        return f"{year}-{year + 1}" if month >= 9 else f"{year - 1}-{year}"
    return ""


def _find_imported(db_path: str, client_uid: str) -> int | None:
    """id уже импортированной записи с этим ключом пакета.

    Ошибки базы здесь не смертельны: лучше импортировать результат, чем
    потерять его из-за неудачной проверки.
    """
    if not client_uid:
        return None
    try:
        return test_history_repo.find_by_client_uid(db_path, client_uid)
    except sqlite3.Error as ex:
        print(f"[offline_exchange] Не удалось проверить ключ пакета: {ex}")
        return None


def import_result_from_file(
    package_path: str,
    filepath: str,
) -> dict:
    """Читает .oge-пакет с результатом и записывает его в общую БД учителя.

    Повторный импорт того же пакета (совпал ``client_uid``) ничего не
    добавляет: возвращается словарь с ``already_imported=True`` и id уже
    существующей записи.

    Возвращает словарь с основными данными результата.
    """
    with zipfile.ZipFile(package_path, "r") as zf:
        with zf.open("package.json") as f:
            meta = json.loads(f.read().decode("utf-8"))

    student = _package_student(meta)
    answers = meta.get("answers", [])
    scores = meta.get("scores", [])
    tasks_payload = meta.get("tasks_payload") or {}
    if not isinstance(tasks_payload, dict):
        tasks_payload = {}
    theory_used = meta.get("theory_used") or {}
    if not isinstance(theory_used, dict):
        theory_used = {}
    # Пакет без черновиков — обычное дело: старые версии и офлайн-сдача,
    # где рисунки не передаются вовсе.
    drafts = meta.get("drafts") or {}
    if not isinstance(drafts, dict):
        drafts = {}
    flags = meta.get("anti_cheat") or {}
    if not isinstance(flags, dict):
        flags = {}

    # Преобразуем ключи drafts из строк в int (JSON хранит их как строки)
    drafts_by_task: dict[int, dict] = {}
    for k, v in drafts.items():
        try:
            drafts_by_task[int(k)] = v
        except (TypeError, ValueError):
            continue

    db_path = os.path.join(filepath, "database.db")
    test_date = student[5] or datetime.now().strftime("%Y-%m-%d")
    academic_year = (
        str(meta.get("academic_year") or "")
        or getattr(_state, "current_academic_year", "")
        or _academic_year_for_date(test_date)
        or ""
    )
    student_fio = f"{student[1]} {student[2]} {student[3]}".strip()

    # Один и тот же результат могут импортировать повторно (файл передали
    # дважды, учитель нажал «Импорт» ещё раз). Ключ пакета это ловит.
    client_uid = str(meta.get("client_uid") or "").strip()
    existing_id = _find_imported(db_path, client_uid)
    if existing_id is not None:
        print(
            f"[offline_exchange] результат уже импортирован "
            f"({student_fio or 'без ФИО'}, uid={client_uid})"
        )
        return {
            "test_id": existing_id,
            # Ученик уже заведён прошлым импортом, повторно его не ищем.
            "student_id": 0,
            "student_fio": student_fio,
            "klass": student[0],
            "variant": str(student[4]),
            "grade": meta.get("grade", 0),
            "total_score": meta.get("total_score", 0),
            "total_tasks": meta.get("total_tasks", 0),
            "time_str": meta.get("time_str", "00:00"),
            "answers": answers,
            "scores": scores,
            "tasks_payload": tasks_payload,
            "drafts": drafts_by_task,
            "theory_used": theory_used,
            "theory_total": meta.get("theory_total", 0),
            "anti_cheat": flags,
            "already_imported": True,
        }

    with db_guard.long_operation("импорт результата офлайн-теста"):
        student_id = test_history_repo.ensure_student(
            db_path, student[0], student[1], student[2], student[3], academic_year
        )
        saved_test_id = test_history_repo.insert_test_record(
            db_path,
            student_id=student_id,
            test_date=test_date,
            duration=meta.get("time_str", "00:00"),
            total_score=meta.get("total_score", 0),
            grade=meta.get("grade", 0),
            theory_total=meta.get("theory_total", 0),
            computer_name="Офлайн-импорт",
            tasks=tasks_payload,
            explicit_id=None,
            academic_year=academic_year,
            anti_cheat=anti_cheat.to_json(flags),
            # В старых пакетах поля нет — остаётся пустая строка, как раньше.
            finished_at=str(meta.get("finished_at") or ""),
            client_uid=client_uid,
        )

        if drafts_by_task and saved_test_id is not None:
            try:
                drafts_repo.save_test_drafts(
                    filepath=filepath,
                    test_id=saved_test_id,
                    student_id=student_id,
                    student_name=student_fio,
                    klass=student[0],
                    variant_num=str(student[4]),
                    test_date=student[5] or "",
                    drafts_by_task=drafts_by_task,
                )
            except Exception as ex:  # noqa: BLE001
                print(f"[offline_exchange] Не удалось сохранить черновики: {ex}")

        _apply_result_to_progress(filepath, student, tasks_payload, academic_year)

    return {
        "test_id": saved_test_id,
        "student_id": student_id,
        "student_fio": student_fio,
        "klass": student[0],
        "variant": str(student[4]),
        "grade": meta.get("grade", 0),
        "total_score": meta.get("total_score", 0),
        "total_tasks": meta.get("total_tasks", 0),
        "time_str": meta.get("time_str", "00:00"),
        "answers": answers,
        "scores": scores,
        "tasks_payload": tasks_payload,
        "drafts": drafts_by_task,
        "theory_used": theory_used,
        "theory_total": meta.get("theory_total", 0),
        "anti_cheat": flags,
        "already_imported": False,
    }
