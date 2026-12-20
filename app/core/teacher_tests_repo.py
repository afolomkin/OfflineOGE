"""«Варианты учителя»: варианты, собранные учителем в редакторе заданий.

Вариант — просто отобранный список заданий (логические пути ``image_path``
плюс подписи для показа в списке). Хранится рядом с базой в
``teacher_tests.json``: отдельная таблица в ``database.db`` не нужна, а файл
пишется атомарно (временный файл + ``os.replace``).

Вариант может быть предназначен всему классу (открывается в списке
«Варианты учителя») или конкретному ученику (появляется в его кабинете
«Мой прогресс» и проходится как обычный тест).

Вариант можно передать другому учителю: ``export_teacher_test`` собирает
ZIP-пакет ``.ogev`` с метаданными и файлами заданий, а
``import_teacher_test`` добавляет вариант из такого пакета с новым id.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import uuid
import zipfile

#: Имя файла с вариантами учителя в папке данных.
FILENAME = "teacher_tests.json"
_FORMAT_VERSION = 2

#: Адресаты варианта.
TARGET_CLASS = "class"
TARGET_STUDENT = "student"

#: Пакет варианта для передачи другому учителю: ZIP с расширением ``.ogev``.
PACKAGE_TYPE = "teacher_test"
PACKAGE_VERSION = 1
PACKAGE_EXTENSION = ".ogev"
_PACKAGE_TASKS_DIR = "tasks"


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


# ---------------------------------------------------------- обмен вариантами
#
# Пакет варианта — ZIP-архив ``.ogev``: ``package.json`` с метаданными и
# папка ``tasks/`` с файлами заданий (логические пути вида ``3/3_1.jpg``).
# Файлы внутри пакета делают вариант самодостаточным: его можно загрузить
# на ПК с другой версией базы, где этих заданий может не быть.


def _logical_task_path(base_path: str, raw: str) -> str:
    """Приводит путь задания к логическому виду ``"3/3_1.jpg"``.

    В варианте путь обычно уже логический, но старые записи могли сохранить
    абсолютный путь. За пределами каталога данных оставляем хвост
    ``<номер>/<файл>``, чтобы пакет не зависел от раскладки на диске.
    """
    from app.core.task_storage import LAYOUT_TASKS, safe_task_rel_path

    text = str(raw or "").strip()
    if not text:
        return ""
    if not os.path.isabs(text):
        # Обычный случай: путь уже логический ("3/3_1.jpg").
        return safe_task_rel_path(text)
    rel = ""
    base = os.path.abspath(base_path) if base_path else ""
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
        parts = [part for part in text.replace("\\", "/").split("/") if part]
        if len(parts) >= 2 and parts[-2].isdigit():
            rel = f"{parts[-2]}/{parts[-1]}"
        else:
            rel = text
    return safe_task_rel_path(rel)


def _package_task(raw: dict, rel: str) -> dict:
    """Запись задания для пакета — та же, что хранится в варианте."""
    try:
        level = int(raw.get("level", 0) or 0)
    except (TypeError, ValueError):
        level = 0
    skills = raw.get("skills")
    if not isinstance(skills, (list, tuple)):
        skills = ()
    return {
        "path": rel,
        "num": rel.split("/")[0] if "/" in rel else str(raw.get("num") or ""),
        "filename": os.path.basename(rel),
        "level": level,
        "answer": str(raw.get("answer", "") or ""),
        "skills": [str(name) for name in skills],
    }


def export_teacher_test(
    base_path: str, test_id: str, output_path: str
) -> dict:
    """Сохраняет вариант в пакет ``.ogev`` вместе с файлами заданий.

    Результаты прохождения и отметка «отложен» в пакет не попадают: они
    относятся к ученикам этой базы. Возвращает сводку для интерфейса.
    """
    from app.core.task_storage import TaskStorage

    test = get_teacher_test(base_path, test_id)
    if test is None:
        raise ValueError("Вариант не найден — возможно, его уже удалили.")

    storage = TaskStorage(base_path)
    tasks: list[dict] = []
    files: list[tuple[str, str]] = []
    missing: list[str] = []
    seen: set[str] = set()
    for raw in test.get("tasks") or ():
        if not isinstance(raw, dict):
            continue
        rel = _logical_task_path(base_path, raw.get("path") or "")
        if not rel or rel in seen:
            continue
        seen.add(rel)
        tasks.append(_package_task(raw, rel))
        full = storage.resolve_abs(rel)
        if full and os.path.isfile(full):
            files.append((rel, full))
        else:
            missing.append(rel)
    if not tasks:
        raise ValueError("В варианте нет заданий — выгружать нечего.")
    if missing:
        preview = ", ".join(missing[:5])
        tail = f" и ещё {len(missing) - 5}" if len(missing) > 5 else ""
        raise ValueError(
            "Не найдены файлы заданий: "
            f"{preview}{tail}.\nВариант не выгружен."
        )

    title = str(test.get("title") or "").strip()
    meta = {
        "package_type": PACKAGE_TYPE,
        "package_version": PACKAGE_VERSION,
        "exported_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "test": {
            "title": title,
            "created_at": str(test.get("created_at") or ""),
            # Адресат нужен только как подсказка: персональный вариант при
            # импорте станет вариантом для класса, а ФИО ученика в пакет
            # не попадает — это лишние персональные данные.
            "target": str(test.get("target") or TARGET_CLASS),
            "tasks": tasks,
        },
    }

    folder = os.path.dirname(os.path.abspath(output_path)) or "."
    os.makedirs(folder, exist_ok=True)
    temporary = f"{output_path}.{os.getpid()}.tmp"
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "package.json", json.dumps(meta, ensure_ascii=False, indent=2)
            )
            for rel, full in files:
                zf.write(full, f"{_PACKAGE_TASKS_DIR}/{rel}")
        os.replace(temporary, output_path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass
    return {
        "path": output_path,
        "title": title or "Вариант учителя",
        "tasks": len(tasks),
        "files": len(files),
    }


def _read_package_meta(zf: zipfile.ZipFile) -> dict:
    """Читает ``package.json`` из открытого пакета, объясняя ошибки."""
    try:
        raw = zf.read("package.json")
    except KeyError as exc:
        raise ValueError("В файле нет данных варианта.") from exc
    try:
        meta = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Данные варианта в файле повреждены.") from exc
    if not isinstance(meta, dict) or meta.get("package_type") != PACKAGE_TYPE:
        raise ValueError("Это не пакет варианта учителя.")
    try:
        version = int(meta.get("package_version") or 0)
    except (TypeError, ValueError):
        version = 0
    if version > PACKAGE_VERSION:
        raise ValueError(
            "Пакет создан более новой версией программы — обновите программу."
        )
    return meta


def import_teacher_test(base_path: str, package_path: str) -> dict:
    """Добавляет вариант из пакета ``.ogev``.

    Файлы заданий, которых нет в базе, восстанавливаются из пакета; уже
    существующие не перезаписываются. Вариант всегда получает новый id, а
    персональный вариант ученика становится вариантом для класса — id
    ученика в чужой базе может указывать на другого человека.
    Результаты прохождения не импортируются.
    """
    from app.core.task_storage import TaskStorage

    if not os.path.isfile(package_path):
        raise ValueError("Файл не найден.")
    try:
        archive = zipfile.ZipFile(package_path, "r")
    except zipfile.BadZipFile as exc:
        raise ValueError(
            "Файл повреждён или это не пакет варианта учителя."
        ) from exc

    with archive as zf:
        meta = _read_package_meta(zf)
        payload = meta.get("test")
        if not isinstance(payload, dict):
            raise ValueError("В пакете нет данных варианта.")
        raw_tasks = payload.get("tasks")
        if not isinstance(raw_tasks, list):
            raise ValueError("В пакете нет списка заданий.")

        storage = TaskStorage(base_path)
        tasks: list[dict] = []
        missing: list[str] = []
        extracted = 0
        seen: set[str] = set()
        members = set(zf.namelist())
        for raw in raw_tasks:
            if not isinstance(raw, dict):
                continue
            rel = _logical_task_path(base_path, raw.get("path") or "")
            if not rel or rel in seen:
                continue
            seen.add(rel)
            tasks.append(_package_task(raw, rel))
            target = storage.preferred_abs(rel)
            if target and os.path.isfile(target):
                continue
            member = f"{_PACKAGE_TASKS_DIR}/{rel}"
            if member not in members:
                missing.append(rel)
                continue
            folder = os.path.dirname(target)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with zf.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted += 1

    if not tasks:
        raise ValueError("В пакете нет заданий варианта.")

    title = (
        str(payload.get("title") or "").strip()
        or f"Вариант учителя от {datetime.datetime.now():%d.%m.%Y %H:%M}"
    )
    paths = [task["path"] for task in tasks]
    for existing in list_teacher_tests(base_path):
        if str(existing.get("title", "")).strip() != title:
            continue
        existing_paths = [
            _logical_task_path(base_path, task.get("path") or "")
            for task in existing.get("tasks") or ()
            if isinstance(task, dict)
        ]
        if existing_paths == paths:
            return {
                "test": existing,
                "already_present": True,
                "missing_files": [],
                "extracted": extracted,
                "converted_from_student": False,
            }

    now = datetime.datetime.now()
    converted = str(payload.get("target") or "") == TARGET_STUDENT
    entry = {
        "id": uuid.uuid4().hex[:12],
        "title": title,
        "created_at": str(payload.get("created_at") or "").strip()
        or now.strftime("%Y-%m-%d %H:%M:%S"),
        "target": TARGET_CLASS,
        "target_student_id": 0,
        "target_student_fio": "",
        "target_class": "",
        "completions": [],
        "postponed": False,
        "postponed_at": "",
        "images": list(paths),
        "tasks": tasks,
    }
    data = _read_all(base_path)
    data["tests"].append(entry)
    _write_all(base_path, data)
    return {
        "test": entry,
        "already_present": False,
        "missing_files": missing,
        "extracted": extracted,
        "converted_from_student": converted,
    }
