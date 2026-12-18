"""«Варианты учителя»: варианты, собранные учителем в редакторе заданий.

Вариант — просто отобранный список заданий (логические пути ``image_path``
плюс подписи для показа в списке). Хранится рядом с базой в
``teacher_tests.json``: отдельная таблица в ``database.db`` не нужна, а файл
пишется атомарно (временный файл + ``os.replace``).

Вариант может быть предназначен всему классу (открывается в списке
«Варианты учителя») или конкретному ученику (появляется в его кабинете
«Мой прогресс» и проходится как обычный тест).
"""

from __future__ import annotations

import datetime
import json
import os
import uuid

#: Имя файла с вариантами учителя в папке данных.
FILENAME = "teacher_tests.json"
_FORMAT_VERSION = 2

#: Адресаты варианта.
TARGET_CLASS = "class"
TARGET_STUDENT = "student"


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
    tests: list[dict] = []
    for raw in data["tests"]:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        test = dict(raw)
        # Старые записи (до появления адресата) считались вариантами класса.
        if str(test.get("target") or "") not in (TARGET_CLASS, TARGET_STUDENT):
            test["target"] = TARGET_CLASS
        if not isinstance(test.get("completions"), list):
            test["completions"] = []
        #: Отложенное прохождение: вариант остаётся в списках, но помечен.
        test["postponed"] = bool(test.get("postponed"))
        tests.append(test)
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


def list_student_teacher_tests(base_path: str, student_id: int) -> list[dict]:
    """Варианты, предназначенные конкретному ученику."""
    sid = int(student_id or 0)
    if sid <= 0:
        return []
    return [
        test
        for test in list_teacher_tests(base_path)
        if test.get("target") == TARGET_STUDENT
        and int(test.get("target_student_id") or 0) == sid
    ]


def student_completion(test: dict, student_id: int) -> dict | None:
    """Результат прохождения варианта учеником или ``None``."""
    sid = int(student_id or 0)
    for item in test.get("completions") or ():
        if not isinstance(item, dict):
            continue
        if int(item.get("student_id") or 0) == sid:
            return item
    return None


def get_teacher_test(base_path: str, test_id: str) -> dict | None:
    for test in _read_all(base_path)["tests"]:
        if str(test.get("id")) == str(test_id):
            return dict(test)
    return None


def save_teacher_test(
    base_path: str,
    title: str,
    tasks: list[dict],
    *,
    target: str = TARGET_CLASS,
    student_id: int = 0,
    student_fio: str = "",
    target_class: str = "",
) -> dict:
    """Сохраняет новый вариант учителя.

    ``tasks`` — словари заданий редактора; сохраняем только нужное для списка
    и прохождения: путь, номер, имя файла, уровень, ответ и названия навыков.
    ``target='student'`` вместе с ``student_id`` делает вариант личным: он
    появится в кабинете «Мой прогресс» выбранного ученика.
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
    sid = int(student_id or 0)
    personal = str(target) == TARGET_STUDENT and sid > 0
    now = datetime.datetime.now()
    entry = {
        "id": uuid.uuid4().hex[:12],
        "title": (title or "").strip()
        or f"Вариант учителя от {now.strftime('%d.%m.%Y %H:%M')}",
        "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "target": TARGET_STUDENT if personal else TARGET_CLASS,
        "target_student_id": sid if personal else 0,
        "target_student_fio": (student_fio or "").strip() if personal else "",
        "target_class": (target_class or "").strip() if personal else "",
        "completions": [],
        "postponed": False,
        "postponed_at": "",
        "images": images,
        "tasks": clean,
    }
    data = _read_all(base_path)
    data["tests"].append(entry)
    _write_all(base_path, data)
    return dict(entry)


def mark_teacher_test_completed(
    base_path: str,
    test_id: str,
    student_id: int,
    *,
    grade: int = 0,
    score: int = 0,
    total: int = 0,
    date: str = "",
) -> bool:
    """Запоминает, что ученик прошёл вариант учителя.

    Повторное прохождение перезаписывает прошлый результат. Возвращает
    ``True``, если вариант найден и файл обновлён.
    """
    sid = int(student_id or 0)
    if sid <= 0:
        return False
    data = _read_all(base_path)
    changed = False
    for test in data["tests"]:
        if str(test.get("id")) != str(test_id):
            continue
        completions = [
            dict(item)
            for item in (test.get("completions") or ())
            if isinstance(item, dict)
        ]
        entry = {
            "student_id": sid,
            "date": str(date or "").strip()
            or datetime.datetime.now().strftime("%Y-%m-%d"),
            "grade": int(grade or 0),
            "score": int(score or 0),
            "total": int(total or 0),
        }
        for index, item in enumerate(completions):
            if int(item.get("student_id") or 0) == sid:
                completions[index] = entry
                break
        else:
            completions.append(entry)
        test["completions"] = completions
        changed = True
        break
    if changed:
        _write_all(base_path, data)
    return changed


def set_teacher_test_postponed(
    base_path: str, test_id: str, postponed: bool
) -> bool:
    """Помечает вариант как отложенный или возвращает его в работу.

    Отложенный вариант остаётся в списках: учитель и ученик видят, что
    прохождение можно отложить на потом. Возвращает ``True``, если вариант
    найден и флаг изменился.
    """
    data = _read_all(base_path)
    flag = bool(postponed)
    changed = False
    for test in data["tests"]:
        if str(test.get("id")) != str(test_id):
            continue
        if bool(test.get("postponed")) != flag:
            test["postponed"] = flag
            test["postponed_at"] = (
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                if flag
                else ""
            )
            changed = True
        break
    if changed:
        _write_all(base_path, data)
    return changed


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
