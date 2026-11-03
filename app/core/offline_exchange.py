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
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from app.core import drafts_repo, test_history_repo
from app.core.task_storage import TaskStorage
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
    variant: str = ""
    test_date: str = ""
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


# --------------------------------------------------------------------------- export test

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
        abs_path = str(img)
        # Пробуем извлечь относительный путь из абсолютного
        rel = storage.safe_task_rel_path(abs_path)
        if not rel:
            # Если не получилось — пробуем использовать как есть
            rel = abs_path
        images_rel.append(rel)

    pkg = OfflineTestPackage(
        student_klass=student[0],
        student_lname=student[1],
        student_fname=student[2],
        student_och=student[3],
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
    pkg = OfflineResultPackage(**result_data)
    _write_zip(pkg, output_path)
    return output_path


def _write_zip(pkg: Any, output_path: str) -> None:
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        meta: dict[str, Any] = asdict(pkg)
        zf.writestr("package.json", json.dumps(meta, ensure_ascii=False, indent=2))


# --------------------------------------------------------------------------- import test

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

    student = meta.get("student", ["", "", "", "", "", ""])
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

def import_result_from_file(
    package_path: str,
    filepath: str,
) -> dict:
    """Читает .oge-пакет с результатом и записывает его в общую БД учителя.

    Возвращает словарь с основными данными результата.
    """
    with zipfile.ZipFile(package_path, "r") as zf:
        with zf.open("package.json") as f:
            meta = json.loads(f.read().decode("utf-8"))

    student = meta.get("student", ["", "", "", "", "", ""])
    answers = meta.get("answers", [])
    scores = meta.get("scores", [])
    tasks_payload = meta.get("tasks_payload", {})
    drafts = meta.get("drafts", {})
    theory_used = meta.get("theory_used", {})

    # Преобразуем ключи drafts из строк в int (JSON хранит их как строки)
    drafts_by_task: dict[int, dict] = {}
    for k, v in drafts.items():
        try:
            drafts_by_task[int(k)] = v
        except (TypeError, ValueError):
            continue

    db_path = os.path.join(filepath, "database.db")
    saved_test_id = test_history_repo.insert_test_record(
        db_path,
        student_id=0,
        test_date=student[5] or datetime.now().strftime("%Y-%m-%d"),
        duration=meta.get("time_str", "00:00"),
        total_score=meta.get("total_score", 0),
        grade=meta.get("grade", 0),
        theory_total=meta.get("theory_total", 0),
        computer_name="Офлайн-импорт",
        tasks=tasks_payload,
        explicit_id=None,
        academic_year="",
    )

    if drafts_by_task and saved_test_id is not None:
        try:
            drafts_repo.save_test_drafts(
                filepath=filepath,
                test_id=saved_test_id,
                student_id=0,
                student_name=f"{student[1]} {student[2]} {student[3]}".strip(),
                klass=student[0],
                variant_num=str(student[4]),
                test_date=student[5] or "",
                drafts_by_task=drafts_by_task,
            )
        except Exception as ex:  # noqa: BLE001
            print(f"[offline_exchange] Не удалось сохранить черновики: {ex}")

    return {
        "test_id": saved_test_id,
        "student_fio": f"{student[1]} {student[2]} {student[3]}".strip(),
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
    }
