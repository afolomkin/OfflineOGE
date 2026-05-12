"""UI-нейтральная логика админки (модуль «Записи»).

Здесь живут только чистые функции: чтение/запись таблицы ``test_history``,
парсинг и формирование строк legacy-формата (52 поля через ``|``),
фильтрация, пересчёт сумм и оценок, поиск каскадных совпадений по
``image+answer``. Никаких ``flet``/``tk``-зависимостей — UI-слой
(``fapp/views/admin/records_panel.py``) работает только через эти
функции.

Формат записи (list[str]) — наследие ``app/admin/panel.py``:

    [0]  variant id (ведущий ``#`` = «подозрительная»/исключена)
    [1]  duration "MM:SS"
    [2]  test_date "YYYY-MM-DD"
    [3]  klass
    [4]  lname
    [5]  fname
    [6]  och
    [7..16]   images[10]
    [17..26]  answers[10]
    [27..36]  is_solved[10]   (0/1)
    [37]      total_score
    [38..47]  task times "i-time"
    [48]      grade (2..5)
    [49]      computer_name
    [50]      theory_total
    [51]      theory_used_tasks (csv)
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from app.core import test_history_repo
from fapp.services.db import calculate_grade

DELIMITER = "|"
TOTAL_FIELDS = 58

# Семантические индексы — единое место правды на весь админ-модуль.
IDX_VARIANT = 0
IDX_DURATION = 1
IDX_DATE = 2
IDX_KLASS = 3
IDX_LNAME = 4
IDX_FNAME = 5
IDX_OCH = 6
IDX_IMAGES = range(7, 17)
IDX_ANSWERS = range(17, 27)
IDX_SCORES = range(27, 37)
IDX_TOTAL = 37
IDX_TIMES = range(38, 48)
IDX_GRADE = 48
IDX_COMPUTER = 49
IDX_THEORY_TOTAL = 50
IDX_THEORY_USED = 51


@dataclass(frozen=True)
class RecordSummary:
    """Срез записи для отображения в таблице (Дата/Ученик/.../Балл/Время).

    Создаётся через :func:`summarize`, поэтому вся арифметика по
    индексам остаётся в одном месте — UI-слой не знает про ``record[37]``.
    """

    orig_idx: int
    variant: str
    is_blocked: bool
    date: str
    duration: str
    klass: str
    lname: str
    fname: str
    och: str
    student_full_name: str
    total_score: int
    grade: int
    computer_name: str


def db_path_for(filepath: str) -> str:
    """Возвращает путь к ``database.db`` рабочего каталога приложения."""
    return os.path.join(filepath, "database.db") if filepath else ""


def read_records(db_path: str) -> list[list[str]]:
    """Читает все записи из ``test_history`` в legacy-формате (list[str]).

    Каждая запись — список строк длиной до 52 полей. Возвращает пустой
    список, если БД/таблицы нет или произошла ошибка чтения — UI должен
    показать соответствующий empty-state.
    """
    records: list[list[str]] = []
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = [p.strip() for p in line.strip().split(DELIMITER)]
            if parts:
                records.append(parts)
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp.services.admin] read_records error: {exc}")
    return records


def save_records(db_path: str, records: list[list[str]]) -> None:
    """Атомарно перезаписывает ``test_history`` из переданных записей.

    Поднимает исключение наверх — UI решает, как показать ошибку (snackbar
    с :data:`Theme.DANGER` и т. п.).
    """
    test_history_repo.replace_all_from_legacy_lines(db_path, records)


def ensure_field(record: list[str], idx: int) -> None:
    """Дополняет ``record`` пустыми строками до индекса ``idx`` включительно."""
    while len(record) <= idx:
        record.append("")


def get_field(record: list[str], idx: int, default: str = "") -> str:
    """Безопасное чтение поля: если индекса нет — возвращаем ``default``."""
    return record[idx] if 0 <= idx < len(record) else default


def calc_total(record: list[str]) -> int:
    """Сумма ``record[27..36]`` — пересчитывается заново, не доверяем ``[37]``."""
    total = 0
    for i in IDX_SCORES:
        if i < len(record):
            try:
                total += int(record[i])
            except (TypeError, ValueError):
                pass
    return total


def recalculate_totals(record: list[str]) -> None:
    """Пересчитывает ``record[37]`` (сумма) и ``record[48]`` (оценка) на месте.

    Используется и при ручном save из модалки редактирования, и при
    каскадной правке баллов соседних записей с тем же ``image+answer``.
    """
    total = calc_total(record)
    ensure_field(record, IDX_GRADE)
    record[IDX_TOTAL] = str(total)
    record[IDX_GRADE] = str(calculate_grade(total))


def is_blocked(record: list[str]) -> bool:
    """Запись «подозрительная» (исключена из статистики), если variant начинается с ``#``."""
    return get_field(record, IDX_VARIANT).startswith("#")


def variant_id(record: list[str]) -> str:
    """Числовой id варианта без ведущего ``#``."""
    return get_field(record, IDX_VARIANT).lstrip("#")


def student_full_name(record: list[str]) -> str:
    """«Фамилия Имя [Отчество]» — для отображения в таблице записей."""
    parts = [
        get_field(record, IDX_LNAME),
        get_field(record, IDX_FNAME),
        get_field(record, IDX_OCH),
    ]
    return " ".join(p for p in parts if p).strip()


def summarize(record: list[str], orig_idx: int) -> RecordSummary:
    """Превращает legacy-запись в :class:`RecordSummary` для UI-таблицы."""
    grade_raw = get_field(record, IDX_GRADE)
    try:
        grade_val = int(grade_raw) if grade_raw else 0
    except (TypeError, ValueError):
        grade_val = 0
    return RecordSummary(
        orig_idx=orig_idx,
        variant=variant_id(record),
        is_blocked=is_blocked(record),
        date=get_field(record, IDX_DATE),
        duration=get_field(record, IDX_DURATION),
        klass=get_field(record, IDX_KLASS),
        lname=get_field(record, IDX_LNAME),
        fname=get_field(record, IDX_FNAME),
        och=get_field(record, IDX_OCH),
        student_full_name=student_full_name(record),
        total_score=calc_total(record),
        grade=grade_val,
        computer_name=get_field(record, IDX_COMPUTER),
    )


@dataclass(frozen=True)
class FilterCriteria:
    """Условия отбора записей в таблице.

    Все поля — нормализованные строки (``query``/``klass`` уже
    приведены к lower); ``date_from``/``date_to`` сравниваются как
    строки YYYY-MM-DD (лексикографический порядок совпадает с временным).
    """

    query: str = ""  # подстрока, ищется в ФИО, классе, варианте
    klass: str = ""
    date_from: str = ""
    date_to: str = ""


def _matches(record: list[str], criteria: FilterCriteria) -> bool:
    if criteria.klass:
        if get_field(record, IDX_KLASS).strip().lower() != criteria.klass:
            return False
    date = get_field(record, IDX_DATE).strip()
    if criteria.date_from and date < criteria.date_from:
        return False
    if criteria.date_to and date > criteria.date_to:
        return False
    if criteria.query:
        haystack = " ".join(
            [
                student_full_name(record).lower(),
                get_field(record, IDX_KLASS).lower(),
                variant_id(record).lower(),
            ]
        )
        if criteria.query not in haystack:
            return False
    return True


def filter_records(
    records: list[list[str]],
    criteria: FilterCriteria,
) -> list[int]:
    """Возвращает индексы записей, прошедших фильтр, в порядке исходного списка."""
    return [i for i, r in enumerate(records) if _matches(r, criteria)]


def collect_classes(records: list[list[str]]) -> list[str]:
    """Уникальные классы из записей — для дропдауна фильтра."""
    seen: set[str] = set()
    for r in records:
        klass = get_field(r, IDX_KLASS).strip()
        if klass:
            seen.add(klass)
    return sorted(seen)


def normalize_criteria(
    *,
    query: str = "",
    klass: str = "",
    date_from: str = "",
    date_to: str = "",
) -> FilterCriteria:
    """Создаёт :class:`FilterCriteria`, нормализуя пробелы и регистр.

    Пустая строка ``"Все классы"`` /-ish → пустой klass (без фильтра).
    """
    return FilterCriteria(
        query=query.strip().lower(),
        klass=klass.strip().lower(),
        date_from=date_from.strip(),
        date_to=date_to.strip(),
    )


@dataclass
class CascadeChange:
    """Одно изменение балла внутри каскадного дифа по ``image+answer``."""

    task_idx: int  # абсолютный индекс в record (27..36)
    task_num: int  # номер задания 1..10 (для отображения)
    image: str
    answer: str
    new_score: str


@dataclass
class CascadeMatch:
    """Соседняя запись, которой каскад предложит обновить баллы."""

    record: list[str]
    student_name: str
    klass: str
    date: str
    changes: list[dict]


def detect_score_changes(
    original: list[str], edited: list[str]
) -> list[CascadeChange]:
    """Находит изменения баллов 27..36 между двумя версиями одной записи."""
    out: list[CascadeChange] = []
    for i in IDX_SCORES:
        old_v = get_field(original, i, "0")
        new_v = get_field(edited, i, "0")
        if old_v != new_v:
            task_num = i - IDX_SCORES.start + 1
            image = get_field(edited, 7 + (i - IDX_SCORES.start))
            answer = get_field(edited, 17 + (i - IDX_SCORES.start))
            out.append(
                CascadeChange(
                    task_idx=i,
                    task_num=task_num,
                    image=image,
                    answer=answer,
                    new_score=new_v,
                )
            )
    return out


def find_cascade_matches(
    records: list[list[str]],
    edited_idx: int,
    changes: list[CascadeChange],
) -> list[CascadeMatch]:
    """Соседние записи с тем же ``image+answer`` — кандидаты на каскадную правку.

    UI показывает список этих кандидатов в диалоге и спрашивает пользователя,
    применять ли правку ко всем или только к текущей записи.
    """
    if not changes:
        return []
    matches: list[CascadeMatch] = []
    for idx, r in enumerate(records):
        if idx == edited_idx:
            continue
        per_record_changes: list[dict] = []
        for ch in changes:
            img_idx = 7 + (ch.task_idx - IDX_SCORES.start)
            ans_idx = 17 + (ch.task_idx - IDX_SCORES.start)
            if (
                get_field(r, img_idx) == ch.image
                and get_field(r, ans_idx) == ch.answer
                and get_field(r, ch.task_idx) != ch.new_score
            ):
                per_record_changes.append(
                    {
                        "idx": ch.task_idx,
                        "val": ch.new_score,
                        "num": ch.task_num,
                    }
                )
        if per_record_changes:
            matches.append(
                CascadeMatch(
                    record=r,
                    student_name=student_full_name(r),
                    klass=get_field(r, IDX_KLASS),
                    date=get_field(r, IDX_DATE),
                    changes=per_record_changes,
                )
            )
    return matches


def apply_cascade(matches: list[CascadeMatch]) -> None:
    """Применяет каскадные изменения in-place к каждой матч-записи + recalc."""
    for m in matches:
        for ch in m.changes:
            ensure_field(m.record, ch["idx"])
            m.record[ch["idx"]] = ch["val"]
        recalculate_totals(m.record)


def toggle_blocked(record: list[str]) -> bool:
    """Переключает «подозрительный» флаг (ведущий ``#``). Возвращает новое состояние."""
    ensure_field(record, IDX_VARIANT)
    if record[IDX_VARIANT].startswith("#"):
        record[IDX_VARIANT] = record[IDX_VARIANT].lstrip("#")
        return False
    record[IDX_VARIANT] = "#" + record[IDX_VARIANT]
    return True
