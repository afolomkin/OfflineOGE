"""«Тест для учителя»: варианты, собранные учителем в редакторе заданий.

Вариант — просто отобранный список заданий (логические пути ``image_path``
плюс подписи для показа в списке). Хранится рядом с базой в
``teacher_tests.json``: отдельная таблица в ``database.db`` не нужна, а файл
пишется атомарно (временный файл + ``os.replace``).
"""

from __future__ import annotations

import datetime
import json
import os
import uuid

#: Имя файла с вариантами учителя в папке данных.
FILENAME = "teacher_tests.json"
_FORMAT_VERSION = 1


def teacher_tests_path(base_path: str) -> str:
    """Путь к файлу с вариантами учителя для папки данных ``base_path``."""
    return os.path.join(base_path, FILENAME)


def _read_all(base_path: str) -> dict:
    data: object = None
    try:
        with open(teacher_tests_path(base_path), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("tests"), list):
        return {"version": _FORMAT_VERSION, "tests": []}
    tests = [
        test
        for test in data["tests"]
        if isinstance(test, dict) and test.get("id")
    ]
    return {"version": _FORMAT_VERSION, "tests": tests}


def _write_all(base_path: str, data: dict) -> None:
    """Атомарная запись: временный файл рядом и ``os.replace``."""
    path = teacher_tests_path(base_path)
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass


def list_teacher_tests(base_path: str) -> list[dict]:
    """Все сохранённые варианты, сначала свежие."""
    tests = _read_all(base_path)["tests"]
    return sorted(
        (dict(test) for test in tests),
        key=lambda test: str(test.get("created_at", "")),
        reverse=True,
    )


def get_teacher_test(base_path: str, test_id: str) -> dict | None:
    for test in _read_all(base_path)["tests"]:
        if str(test.get("id")) == str(test_id):
            return dict(test)
    return None


def save_teacher_test(
    base_path: str,
    title: str,
    tasks: list[dict],
) -> dict:
    """Сохраняет новый вариант учителя.

    ``tasks`` — словари заданий редактора; сохраняем только нужное для списка
    и прохождения: путь, номер, имя файла, уровень, ответ и названия навыков.
    """
    clean: list[dict] = []
    images: list[str] = []
    seen: set[str] = set()
    for task in tasks:
        path = str(task.get("image_path", "") or "").strip()
        if not path or path in seen:
            continue
        seen.add(path)
        images.append(path)
        clean.append(
            {
                "path": path,
                "num": path.split("/")[0] if "/" in path else "",
                "filename": os.path.basename(path),
                "level": int(task.get("level", 0) or 0),
                "answer": str(task.get("answer", "") or ""),
                "skills": [
                    str(name) for name in (task.get("skill_names") or ())
                ],
            }
        )
    if not clean:
        raise ValueError("Не выбрано ни одного задания")
    now = datetime.datetime.now()
    entry = {
        "id": uuid.uuid4().hex[:12],
        "title": (title or "").strip()
        or f"Тест учителя от {now.strftime('%d.%m.%Y %H:%M')}",
        "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "images": images,
        "tasks": clean,
    }
    data = _read_all(base_path)
    data["tests"].append(entry)
    _write_all(base_path, data)
    return dict(entry)


def delete_teacher_test(base_path: str, test_id: str) -> bool:
    """Удаляет вариант по id. Возвращает True, если что-то удалили."""
    data = _read_all(base_path)
    before = len(data["tests"])
    data["tests"] = [
        test for test in data["tests"] if str(test.get("id")) != str(test_id)
    ]
    if len(data["tests"]) == before:
        return False
    _write_all(base_path, data)
    return True


def resolve_teacher_test_images(base_path: str, test: dict) -> list[str]:
    """Абсолютные пути к файлам варианта (существующие на диске), по порядку."""
    from app.core.task_storage import TaskStorage

    storage = TaskStorage(base_path)
    resolved: list[str] = []
    for path in test.get("images") or ():
        full = storage.resolve_abs(str(path))
        if full and os.path.isfile(full):
            resolved.append(full)
    return resolved
