"""Раскладка файлов заданий: ``tasks/1..N`` и старая ``1..N``.

В базе путь задания хранится логически — ``"3/3_1.jpg"``. Физически
файл может лежать как в новой раскладке ``<base>/tasks/3/3_1.jpg``,
так и в старой ``<base>/3/3_1.jpg``. Резолвер сначала смотрит в
основную раскладку профиля, затем в альтернативную, поэтому старые
базы продолжают работать без миграции.
"""

from __future__ import annotations

import os

from app.core.subject_profile import (
    SUBJECT_PROFILE_FILENAME,
    current_profile,
    load_subject_profile,
)

LAYOUT_TASKS = "tasks"
LAYOUT_NUMBERED = "numbered"
LAYOUTS = (LAYOUT_TASKS, LAYOUT_NUMBERED)


def normalize_task_rel_path(path) -> str:
    """Нормализует логический путь задания (без ведущего слэша)."""
    return str(path).strip().replace("\\", "/").lstrip("/")


def safe_task_rel_path(path) -> str:
    """Нормализует путь и отбрасывает выход за пределы каталога данных."""
    rel = normalize_task_rel_path(path)
    parts = [part for part in rel.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        return ""
    return "/".join(parts)


def _numeric_subdirs(directory: str) -> set[int]:
    numbers: set[int] = set()
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_dir() and entry.name.isdigit():
                    numbers.add(int(entry.name))
    except OSError:
        pass
    return numbers


def detect_layout(base_path: str) -> str:
    """Определяет основную раскладку каталога данных.

    Явный ``subject.json`` важнее эвристики; без профиля новая папка
    ``tasks/`` или её отсутствие при наличии старых ``1..N`` решают дело.
    """
    if not base_path:
        return LAYOUT_TASKS

    profile_path = os.path.join(base_path, SUBJECT_PROFILE_FILENAME)
    if os.path.exists(profile_path):
        layout = load_subject_profile(base_path).layout
        return layout if layout in LAYOUTS else LAYOUT_TASKS

    if os.path.isdir(os.path.join(base_path, LAYOUT_TASKS)):
        return LAYOUT_TASKS
    if _numeric_subdirs(base_path):
        return LAYOUT_NUMBERED
    return LAYOUT_TASKS


class TaskStorage:
    """Резолвер физических путей заданий для одного каталога данных."""

    def __init__(self, base_path: str, layout: str | None = None, task_numbers=None):
        self.base_path = os.path.abspath(base_path) if base_path else ""
        self.layout = layout if layout in LAYOUTS else detect_layout(self.base_path)
        if task_numbers is None:
            task_numbers = current_profile().task_numbers()
        self.task_numbers = tuple(int(number) for number in task_numbers)

    @property
    def alternate_layout(self) -> str:
        return LAYOUT_NUMBERED if self.layout == LAYOUT_TASKS else LAYOUT_TASKS

    def task_dir(self, number, layout: str | None = None) -> str:
        """Каталог задания для выбранной раскладки (может не существовать)."""
        number = int(number)
        if (layout or self.layout) == LAYOUT_TASKS:
            return os.path.join(self.base_path, LAYOUT_TASKS, str(number))
        return os.path.join(self.base_path, str(number))

    def existing_task_dir(self, number) -> str:
        """Существующий каталог задания: основная раскладка, затем старая."""
        for layout in (self.layout, self.alternate_layout):
            directory = self.task_dir(number, layout)
            if os.path.isdir(directory):
                return directory
        return self.task_dir(number)

    def discover_task_numbers(self) -> tuple[int, ...]:
        """Все номера заданий: профиль + реально существующие папки."""
        numbers = set(self.task_numbers)
        numbers |= _numeric_subdirs(self.base_path)
        numbers |= _numeric_subdirs(os.path.join(self.base_path, LAYOUT_TASKS))
        return tuple(sorted(numbers))

    def logical_path(self, number, filename: str) -> str:
        return f"{int(number)}/{os.path.basename(str(filename))}"

    def _candidates(self, rel_path: str) -> list[tuple[str, str]]:
        """Пары ``(логический путь, физический путь)`` в порядке приоритета."""
        rel = safe_task_rel_path(rel_path)
        if not rel:
            return []

        if "/" in rel:
            number_text, rest = rel.split("/", 1)
            if number_text.isdigit():
                candidates = []
                for layout in (self.layout, self.alternate_layout):
                    candidates.append(
                        (
                            rel,
                            os.path.join(self.task_dir(number_text, layout), rest),
                        )
                    )
                return candidates
            return [(rel, os.path.join(self.base_path, rel.replace("/", os.sep)))]

        candidates = [(rel, os.path.join(self.base_path, rel))]
        for number in self.discover_task_numbers():
            for layout in (self.layout, self.alternate_layout):
                candidates.append(
                    (
                        f"{number}/{rel}",
                        os.path.join(self.task_dir(number, layout), rel),
                    )
                )
        return candidates

    def resolve_abs(self, rel_path: str) -> str | None:
        """Физический путь существующего файла или ``None``."""
        for _logical, physical in self._candidates(rel_path):
            if os.path.isfile(physical):
                return physical
        return None

    def resolve_rel(self, rel_path: str) -> str | None:
        """Логический путь существующего файла или ``None``."""
        for logical, physical in self._candidates(rel_path):
            if os.path.isfile(physical):
                return logical
        return None

    def preferred_abs(self, rel_path: str) -> str:
        """Физический путь для чтения/записи: существующий или основной."""
        existing = self.resolve_abs(rel_path)
        if existing:
            return existing
        rel = safe_task_rel_path(rel_path)
        if not rel:
            return ""
        if "/" in rel:
            number_text, rest = rel.split("/", 1)
            if number_text.isdigit():
                return os.path.join(self.task_dir(number_text), rest)
        return os.path.join(self.base_path, rel.replace("/", os.sep))

    def ensure_task_dir(self, number) -> str:
        """Создаёт каталог задания в основной раскладке."""
        directory = self.task_dir(number)
        os.makedirs(directory, exist_ok=True)
        return directory

    def task_files(self, number) -> list[tuple[str, str]]:
        """Файлы задания ``(имя файла, физический путь)``.

        Основная раскладка имеет приоритет; одинаковые имена из старой
        раскладки не дублируются.
        """
        number = int(number)
        seen: set[str] = set()
        result: list[tuple[str, str]] = []
        for layout in (self.layout, self.alternate_layout):
            directory = self.task_dir(number, layout)
            try:
                with os.scandir(directory) as scanned:
                    entries = sorted(scanned, key=lambda item: item.name)
            except OSError:
                continue
            for entry in entries:
                name = entry.name
                if name in seen:
                    continue
                try:
                    if not entry.is_file():
                        continue
                except OSError:
                    continue
                seen.add(name)
                result.append((name, entry.path))
        return result

    def scan_entries(self) -> list[tuple[str, str]]:
        """Все файлы для индекса: корень и обе раскладки папок заданий.

        Возвращает ``(логический путь, физический путь)``. Дубликаты из
        альтернативной раскладки отбрасываются в пользу основной.
        """
        return [
            (logical, physical)
            for logical, physical, _mtime in self.scan_entries_with_stat()
        ]

    def scan_entries_with_stat(self) -> list[tuple[str, str, float | None]]:
        """Как ``scan_entries``, но сразу с временем изменения файла.

        ``DirEntry.stat()`` берёт данные из перечисления каталога, поэтому
        для сетевых папок это заметно дешевле отдельного ``os.stat`` на
        каждый файл. ``None`` — размер/время получить не удалось.
        """
        seen_paths: set[str] = set()
        seen_logical: set[str] = set()
        result: list[tuple[str, str, float | None]] = []

        def add(logical: str, physical: str, mtime: float | None) -> None:
            key = os.path.normcase(os.path.abspath(physical))
            if key in seen_paths or logical in seen_logical:
                return
            seen_paths.add(key)
            seen_logical.add(logical)
            result.append((logical, physical, mtime))

        def entry_mtime(entry: os.DirEntry) -> float | None:
            try:
                return entry.stat().st_mtime
            except OSError:
                return None

        try:
            with os.scandir(self.base_path) as entries:
                for entry in entries:
                    try:
                        if entry.is_file():
                            add(entry.name, entry.path, entry_mtime(entry))
                    except OSError:
                        continue
        except OSError:
            pass

        for layout in (self.layout, self.alternate_layout):
            for number in self.discover_task_numbers():
                directory = self.task_dir(number, layout)
                try:
                    with os.scandir(directory) as entries:
                        for entry in entries:
                            try:
                                if entry.is_file():
                                    add(
                                        f"{number}/{entry.name}",
                                        entry.path,
                                        entry_mtime(entry),
                                    )
                            except OSError:
                                continue
                except OSError:
                    continue
        return result
