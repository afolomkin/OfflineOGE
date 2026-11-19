"""Зеркалирование папки программы из сетевой папки данных.

Схема без манифеста: **сеть — эталон**. Что лежит в
``<данные>/update/program`` (``start.exe`` и ``_internal``), то и должно быть
у клиента. Версии не сравниваются: если в сети старее, чем у клиента, —
всё равно ставим сетевую (это же и способ откатиться).

Правила синхронизации:

* файл есть в сети и отличается у клиента (размер или время) — заменяем;
* файла нет у клиента — догружаем;
* файла нет в сети, но есть у клиента — оставляем как есть;
* служебные файлы клиента (``set.txt``, ``key.key``, ``settings.txt``,
  ``.start.old.*``) не трогаем никогда.

Замена выполняется не в работающем процессе: скачанное складывается в
``<программа>/.update-staging``, а после выхода программы файлы
переносит маленький ``.cmd``-скрипт. Так не мешают занятые DLL и
PyInstaller-загрузчик: ``move`` по тому же диску — это переименование.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass

PROGRAM_EXE = "start.exe"
INTERNAL_DIR = "_internal"
#: Где в папке данных лежит опубликованная программа.
SOURCE_SUBDIR = ("update", "program")

STAGING_NAME = ".update-staging"
PENDING_NAME = ".update_pending.json"
OLD_PREFIX = ".start.old."

#: Имя манифеста старой схемы (дублирует ``self_update.MANIFEST_NAME``:
#: модуль намеренно не тянет self_update, он вызывается из tools).
MANIFEST_NAME = "manifest.json"
#: Имя опубликованной сборки старой схемы: ``start-<сборка>.exe``.
PUBLISHED_PREFIX = "start-"

#: Памятка в папке обновления: что сюда класть. Сам синхронизатор читает
#: только ``start.exe`` и ``_internal``, поэтому файл ему не мешает.
README_NAME = "ПОЛОЖИТЕ_СЮДА_ОБНОВЛЕНИЕ.txt"

_README_TEXT = """\
ПАПКА ДЛЯ ОБНОВЛЕНИЯ ПРОГРАММЫ

Сюда, в папку update\\program, кладётся новая сборка:
    start.exe
    _internal\\   (вся папка целиком)

Порядок обновления
------------------
1. Закройте программу на всех компьютерах.
2. Скопируйте в эту папку start.exe и папку _internal из новой сборки
   (обычно это содержимое папки output\\start).
3. Запустите программу. При старте она сравнит файлы, скачает отличия
   и применит их после выхода, затем запустится снова.

Что важно
---------
- Сравниваются размер и время файлов, а не номер версии. Старая сборка
  в этой папке означает откат на неё.
- Синхронизируются только start.exe и _internal. set.txt, key.key,
  settings.txt и резервные копии не трогаются.
- Этот текстовый файл программе не мешает и не копируется.

Папка данных: {data_dir}
"""


def prepare_source_folder(data_dir: str) -> str:
    """Создаёт ``<данные>/update/program`` с памяткой о сборке.

    Вызывается при создании/импорте базы, чтобы администратор сразу видел,
    куда класть пакет обновления. Ошибка записи не должна срывать импорт:
    папка нужна только для будущего обновления, поэтому она лишь пишется
    в консоль и возвращается пустая строка.
    """
    try:
        folder = source_program_dir(data_dir)
        os.makedirs(folder, exist_ok=True)
        readme = os.path.join(folder, README_NAME)
        if not os.path.isfile(readme):
            with open(readme, "w", encoding="utf-8", newline="\r\n") as stream:
                stream.write(
                    _README_TEXT.format(data_dir=os.path.abspath(data_dir))
                )
        return folder
    except OSError as exc:
        print(f"[update] не удалось подготовить папку обновления: {exc}")
        return ""

COPY_CHUNK = 1024 * 1024
COPY_ATTEMPTS = 3
#: Время изменения по SMB может округляться — сравниваем с допуском.
MTIME_TOLERANCE_NS = 2_000_000_000

SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".tmp", ".part")


@dataclass(frozen=True)
class Entry:
    """Файл программы: путь относительно её корня, размер и время."""

    rel: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Plan:
    """Что нужно догрузить клиенту."""

    entries: tuple[Entry, ...]
    total_bytes: int

    @property
    def empty(self) -> bool:
        return not self.entries


def source_program_dir(data_dir: str) -> str:
    """Папка с опубликованной программой внутри папки данных."""
    return os.path.join(os.path.abspath(data_dir), *SOURCE_SUBDIR)


def staging_dir(program_dir: str) -> str:
    return os.path.join(program_dir, STAGING_NAME)


def pending_path(program_dir: str) -> str:
    return os.path.join(program_dir, PENDING_NAME)


def _is_skipped(name: str, is_dir: bool) -> bool:
    if is_dir:
        return name in SKIP_DIRS
    return name.lower().endswith(SKIP_SUFFIXES)


def scan(root: str) -> dict[str, Entry]:
    """Список файлов программы: ``start.exe`` и всё внутри ``_internal``."""
    result: dict[str, Entry] = {}
    exe = os.path.join(root, PROGRAM_EXE)
    try:
        stat = os.stat(exe)
    except OSError:
        return result
    result[PROGRAM_EXE] = Entry(PROGRAM_EXE, stat.st_size, stat.st_mtime_ns)

    internal = os.path.join(root, INTERNAL_DIR)
    if not os.path.isdir(internal):
        return result

    stack: list[tuple[str, str]] = [(internal, INTERNAL_DIR)]
    while stack:
        path, rel_base = stack.pop()
        try:
            with os.scandir(path) as items:
                for item in items:
                    rel = os.path.join(rel_base, item.name)
                    try:
                        if item.is_dir(follow_symlinks=False):
                            if _is_skipped(item.name, True):
                                continue
                            stack.append((item.path, rel))
                        elif item.is_file(follow_symlinks=False):
                            if _is_skipped(item.name, False):
                                continue
                            stat = item.stat(follow_symlinks=False)
                            result[rel] = Entry(rel, stat.st_size, stat.st_mtime_ns)
                    except OSError:
                        continue
        except OSError:
            continue
    return result


def plan_update(source_root: str, target_root: str) -> Plan:
    """Что догрузить клиенту, чтобы он совпал с сетевой папкой.

    ``start.exe`` ставится последним: сначала библиотеки, потом сам exe.
    """
    source = scan(source_root)
    target = scan(target_root)
    entries: list[Entry] = []
    total = 0
    for rel, entry in source.items():
        other = target.get(rel)
        if (
            other is None
            or other.size != entry.size
            or abs(other.mtime_ns - entry.mtime_ns) > MTIME_TOLERANCE_NS
        ):
            entries.append(entry)
            total += entry.size
    entries.sort(key=lambda item: (item.rel == PROGRAM_EXE, item.rel.lower()))
    return Plan(tuple(entries), total)


def _copy_file(source: str, target: str, expected_size: int) -> None:
    """Копирует файл с повторами; неполный файл не оставляет.

    ``expected_size`` взят из списка файлов сетевой папки: если файл там
    меняют прямо во время копирования, размер не совпадёт и попытка
    повторится, а не останется обрезанный файл.
    """
    last_error: OSError | None = None
    for attempt in range(COPY_ATTEMPTS):
        try:
            with open(source, "rb") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, COPY_CHUNK)
                dst.flush()
                try:
                    os.fsync(dst.fileno())
                except OSError:
                    pass
            if os.path.getsize(target) != expected_size:
                raise OSError(
                    f"размер не совпал: {os.path.getsize(target)} != {expected_size}"
                )
            return
        except OSError as exc:
            last_error = exc
            try:
                os.remove(target)
            except OSError:
                pass
            if attempt < COPY_ATTEMPTS - 1:
                time.sleep(0.3)
    raise last_error if last_error is not None else OSError("копирование не удалось")


def stage(
    source_root: str,
    program_dir: str,
    plan: Plan,
    on_progress=None,
) -> int:
    """Скачивает файлы в ``.update-staging``. Возвращает число скопированных.

    Уже скачанные файлы не перекачиваются: если обновление прервалось,
    следующий запуск продолжит с того же места.
    """
    staging = staging_dir(program_dir)
    copied = 0
    for index, entry in enumerate(plan.entries, 1):
        source = os.path.join(source_root, entry.rel)
        target = os.path.join(staging, entry.rel)
        try:
            os.makedirs(os.path.dirname(target) or staging, exist_ok=True)
            if not _already_staged(target, entry):
                _copy_file(source, target, entry.size)
                try:
                    os.utime(target, ns=(entry.mtime_ns, entry.mtime_ns))
                except OSError:
                    pass
                copied += 1
        except OSError as exc:
            raise OSError(f"{entry.rel}: {exc}") from exc
        if on_progress is not None:
            on_progress(index, len(plan.entries), entry)
    return copied


def _already_staged(path: str, entry: Entry) -> bool:
    try:
        stat = os.stat(path)
    except OSError:
        return False
    return stat.st_size == entry.size


def plan_is_staged(program_dir: str, plan: Plan) -> bool:
    """Лежит ли всё из плана в ``.update-staging``.

    Нужно, чтобы отличить «установка ещё идёт» от «скрипт уже всё
    перенёс, а маркер не успели снять»: во втором случае staging пуст.
    """
    if not os.path.isdir(staging_dir(program_dir)):
        return False
    for entry in plan.entries:
        if not _already_staged(os.path.join(staging_dir(program_dir), entry.rel), entry):
            return False
    return True


def prepare_targets(program_dir: str, plan: Plan) -> None:
    """Создаёт каталоги, в которые скрипт будет переносить файлы."""
    for entry in plan.entries:
        folder = os.path.dirname(os.path.join(program_dir, entry.rel))
        if folder:
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError:
                pass


def _temp_dir() -> str:
    """Папка для служебных файлов скрипта (не рядом с программой)."""
    return tempfile.gettempdir()


def build_apply_script(
    program_dir: str,
    plan: Plan,
    wait_pid: int,
    *,
    old_exe_name: str,
    launch: bool = True,
    probe_path: str | None = None,
) -> str:
    """Скрипт, который заменит файлы после выхода программы.

    Ждёт завершения процесса, переносит скачанное, сохраняет старый exe
    как ``.start.old.<время>.exe`` и запускает программу заново.

    Ожидание сделано без конвейера (``tasklist | find``): в отсоединённом
    ``cmd`` без консоли такой конвейер зависает навсегда. Поэтому вывод
    ``tasklist`` пишется в файл, а ``find`` читает уже файл.
    """
    staging = staging_dir(program_dir)
    probe = probe_path or os.path.join(
        _temp_dir(), f"offlineoge-pid-{wait_pid}.txt"
    )
    lines = [
        "@echo off",
        "setlocal",
        # Программа перезапускается сама себя: пусть при старте подождёт,
        # пока закроется завершающаяся копия (см. single_instance).
        "set OFFLINEOGE_UPDATE_RESTART=1",
        ":wait",
        f'tasklist /FI "PID eq {wait_pid}" /NH > "{probe}" 2>nul',
        f'find "{wait_pid}" "{probe}" >nul',
        "if not errorlevel 1 (",
        # ping вместо timeout: timeout без консоли ведёт себя непредсказуемо.
        "  ping -n 2 127.0.0.1 >nul",
        "  goto wait",
        ")",
    ]
    for entry in plan.entries:
        if entry.rel == PROGRAM_EXE:
            continue
        source = os.path.join(staging, entry.rel)
        target = os.path.join(program_dir, entry.rel)
        lines.append(f'move /Y "{source}" "{target}" >nul 2>&1')
    # Сам exe трогаем только если он есть в обновлении: иначе после
    # переименования старого файла новый было бы неоткуда взять.
    if any(entry.rel == PROGRAM_EXE for entry in plan.entries):
        current = os.path.join(program_dir, PROGRAM_EXE)
        backup = os.path.join(program_dir, old_exe_name)
        staged_exe = os.path.join(staging, PROGRAM_EXE)
        lines.append(f'move /Y "{current}" "{backup}" >nul 2>&1')
        lines.append(f'move /Y "{staged_exe}" "{current}" >nul 2>&1')
        # Не оставляем папку без exe, если второй move не сработал.
        lines.append(f'if not exist "{current}" move /Y "{backup}" "{current}" >nul 2>&1')
    lines.append(f'rmdir /S /Q "{staging}" >nul 2>&1')
    lines.append(f'del "{probe}" >nul 2>&1')
    if launch:
        lines.append(f'start "" "{os.path.join(program_dir, PROGRAM_EXE)}"')
    lines.append("exit /b 0")
    return "\r\n".join(lines) + "\r\n"


def write_script(script: str, path: str) -> None:
    """Пишет ``.cmd`` в системной кодировке: пути могут быть кириллицей."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    encoding = "mbcs" if os.name == "nt" else "utf-8"
    # Скрипт уже собран с ``\r\n``, поэтому переводы строк не трогаем:
    # иначе newline="\r\n" превратит их в ``\r\r\n``.
    try:
        with open(path, "w", encoding=encoding, newline="") as stream:
            stream.write(script)
    except UnicodeEncodeError:
        with open(path, "w", encoding="utf-8", newline="") as stream:
            stream.write(script)


def old_exe_name(program_dir: str) -> str:
    """Свободное имя для сохранения текущего exe."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"{OLD_PREFIX}{stamp}.exe"


def latest_old_exe(program_dir: str) -> str:
    """Самый свежий сохранённый exe (для отката), либо пустая строка."""
    try:
        names = [
            name
            for name in os.listdir(program_dir)
            if name.startswith(OLD_PREFIX) and name.lower().endswith(".exe")
        ]
    except OSError:
        return ""
    if not names:
        return ""
    names.sort(key=lambda name: os.path.getmtime(os.path.join(program_dir, name)))
    return names[-1]


def cleanup_staging(program_dir: str) -> None:
    """Удаляет недокачанное. Занятые файлы пропускает."""
    shutil.rmtree(staging_dir(program_dir), ignore_errors=True)


def update_dir(data_dir: str) -> str:
    """Папка публикации обновлений ``<данные>/update``."""
    return os.path.dirname(source_program_dir(data_dir))


def current_exe_path(program_dir: str) -> str:
    """Путь к запущенному сейчас exe (или ``start.exe`` рядом с программой).

    В собранной версии это сам файл процесса; в dev-режиме — ``start.exe``
    в папке программы. Нужно, чтобы уборка никогда не удалила работающий
    файл.
    """
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return os.path.abspath(os.path.join(program_dir, PROGRAM_EXE))


def is_published_exe(name: str) -> bool:
    """``start-<сборка>.exe`` — сборка, опубликованная старой схемой."""
    lowered = name.lower()
    return lowered.startswith(PUBLISHED_PREFIX) and lowered.endswith(".exe")


def manifest_exe_name(update_dir_path: str) -> str:
    """Имя сборки из ``manifest.json`` (её ещё ждут клиенты старой схемы)."""
    try:
        with open(
            os.path.join(update_dir_path, MANIFEST_NAME), "r", encoding="utf-8"
        ) as stream:
            data = json.load(stream)
    except (OSError, ValueError, TypeError):
        return ""
    if not isinstance(data, dict):
        return ""
    exe = data.get("exe")
    if not isinstance(exe, dict):
        return ""
    name = str(exe.get("file") or "")
    # Имя — только имя, без каталогов: защита от выхода из update/.
    return name if name and os.path.basename(name) == name else ""


def _pending_keep_names(program_dir: str) -> set[str]:
    """Имена exe, которые ждёт незавершённое обновление (их не удаляем)."""
    keep: set[str] = set()
    try:
        with open(pending_path(program_dir), "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError, TypeError):
        return keep
    if not isinstance(data, dict):
        return keep
    for key in ("old_exe", "new_exe", "staged_exe"):
        value = str(data.get(key) or "")
        if value and os.path.basename(value) == value:
            keep.add(value.lower())
    return keep


def _log_removed(what: str, names: list[str]) -> None:
    """Пишет в журнал действий, что уборка удалила старые сборки."""
    if not names:
        return
    try:
        from app.core.action_log import log_action

        log_action(f"Уборка «{what}»: удалено {len(names)}: {', '.join(names)}")
    except Exception:  # noqa: BLE001 — журнал не должен мешать уборке
        pass


def cleanup_old_exe(program_dir: str) -> None:
    """Удаляет сохранённые старые exe после успешного запуска.

    Кроме ``.start.old.*`` убираем и опубликованные сборки
    ``start-<версия>.exe``, если они попали в папку программы. Никогда не
    трогаем запущенный сейчас exe и файл, который ждёт незавершённое
    обновление.
    """
    try:
        names = os.listdir(program_dir)
    except OSError:
        return
    running = os.path.normcase(current_exe_path(program_dir))
    keep = _pending_keep_names(program_dir)
    removed: list[str] = []
    for name in names:
        lowered = name.lower()
        old_backup = name.startswith(OLD_PREFIX) and lowered.endswith(".exe")
        if not (old_backup or is_published_exe(name)):
            continue
        path = os.path.join(program_dir, name)
        if os.path.normcase(os.path.abspath(path)) == running:
            continue
        if lowered in keep:
            continue
        try:
            os.remove(path)
        except OSError:
            continue
        removed.append(name)
    _log_removed("программа", sorted(removed))


def keep_published_exe(update_dir_path: str) -> set[str]:
    """Имена сборок в ``update/``, которые удалять нельзя.

    Это сборка из ``manifest.json`` (её ждут клиенты старой схемы) и
    запущенный сейчас файл, если он лежит в папке публикации.
    """
    keep: set[str] = set()
    name = manifest_exe_name(update_dir_path)
    if name:
        keep.add(name.lower())
    if getattr(sys, "frozen", False):
        running = os.path.normcase(os.path.abspath(sys.executable))
        try:
            names = os.listdir(update_dir_path)
        except OSError:
            names = []
        for item in names:
            if os.path.normcase(os.path.abspath(os.path.join(update_dir_path, item))) == running:
                keep.add(item.lower())
    return keep


def list_published_exe(update_dir_path: str) -> list[str]:
    """Старые сборки ``start-<версия>.exe``, которые можно удалить.

    Только чтение: страница админки показывает список до нажатия кнопки.
    """
    keep = keep_published_exe(update_dir_path)
    result: list[str] = []
    try:
        names = sorted(os.listdir(update_dir_path))
    except OSError:
        return result
    for name in names:
        if not is_published_exe(name) or name.lower() in keep:
            continue
        if os.path.isfile(os.path.join(update_dir_path, name)):
            result.append(name)
    return result


def cleanup_published_exe(update_dir_path: str) -> list[str]:
    """Удаляет старые сборки ``start-<версия>.exe`` из папки публикации.

    Папка ``<данные>/update`` копит сборки старой схемы (манифест + exe):
    каждая публикация оставляет новый файл, а прежние никто не убирает —
    сейчас там два файла по ~28 МБ. Удаляем всё, кроме файла из
    ``manifest.json`` и запущенного сейчас exe. Возвращает имена удалённых.
    """
    removed: list[str] = []
    for name in list_published_exe(update_dir_path):
        try:
            os.remove(os.path.join(update_dir_path, name))
        except OSError:
            continue
        removed.append(name)
    _log_removed("папка обновлений", removed)
    return removed


def human_size(value: int) -> str:
    """Размер по-человечески: 512 КБ, 28,4 МБ."""
    size = float(value)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if size < 1024 or unit == "ГБ":
            text = f"{size:.0f}" if unit == "Б" else f"{size:.1f}".replace(".", ",")
            return f"{text} {unit}"
        size /= 1024
    return f"{value} Б"


__all__ = [
    "Entry",
    "INTERNAL_DIR",
    "MANIFEST_NAME",
    "OLD_PREFIX",
    "PENDING_NAME",
    "PROGRAM_EXE",
    "PUBLISHED_PREFIX",
    "Plan",
    "SOURCE_SUBDIR",
    "STAGING_NAME",
    "build_apply_script",
    "cleanup_old_exe",
    "cleanup_published_exe",
    "cleanup_staging",
    "current_exe_path",
    "human_size",
    "is_published_exe",
    "keep_published_exe",
    "latest_old_exe",
    "list_published_exe",
    "manifest_exe_name",
    "old_exe_name",
    "pending_path",
    "plan_is_staged",
    "plan_update",
    "prepare_targets",
    "scan",
    "source_program_dir",
    "stage",
    "staging_dir",
    "update_dir",
    "write_script",
]