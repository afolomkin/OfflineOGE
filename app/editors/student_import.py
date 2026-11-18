"""Сервис импорта учеников из файлов (.txt, .csv, .xlsx).

Чистая логика без UI-зависимостей. Вызывается из `ui_qt/admin/students.py`
и мастером первого запуска (`ui_qt/first_run.py`).
"""
from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional

import chardet
import openpyxl

from app.core import db_guard, ref_cache
from app.core.db_pool import DEFAULT_TIMEOUT, SCREEN_TIMEOUT, get_connection


@dataclass
class ImportStudent:
    """Одна запись ученика для импорта."""
    klass: str = ""
    lname: str = ""
    fname: str = ""
    och: str = ""
    academic_year: str = ""
    school: str = ""
    # Статус после валидации
    status: str = ""        # "ok", "duplicate", "error"
    error_msg: str = ""     # описание ошибки или примечание
    existing_id: int | None = None  # id существующего ученика, если дубликат


@dataclass
class ImportResult:
    """Результат парсинга и валидации файла."""
    students: list[ImportStudent] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)

    @property
    def valid(self) -> list[ImportStudent]:
        return [s for s in self.students if s.status == "ok"]

    @property
    def duplicates(self) -> list[ImportStudent]:
        return [s for s in self.students if s.status == "duplicate"]

    @property
    def errors(self) -> list[ImportStudent]:
        return [s for s in self.students if s.status == "error"]


def detect_file_encoding(filepath: str) -> str:
    """Определяет кодировку текстового файла."""
    try:
        with open(filepath, "rb") as f:
            raw = f.read(16384)
        if not raw:
            return "utf-8"
        detected = chardet.detect(raw)
        enc = detected.get("encoding")
        if enc and detected.get("confidence", 0) > 0.6:
            # Нормализуем windows-1251
            if enc.lower() in ("windows-1251", "cp1251", "1251"):
                return "cp1251"
            return enc
    except Exception:
        pass
    return "utf-8"


def detect_delimiter(sample_lines: list[str]) -> str:
    """Определяет разделитель по нескольким строкам текста."""
    delims = ["\t", ";", ","]
    scores = {d: 0 for d in delims}

    for line in sample_lines[:10]:
        line = line.strip()
        if not line:
            continue
        for d in delims:
            parts = [p.strip() for p in line.split(d)]
            if len(parts) >= 2:
                scores[d] += len(parts)

    best_delim = max(scores, key=scores.get)
    return best_delim if scores[best_delim] > 0 else ";"


def _is_header_row(cells: list[str]) -> bool:
    """Проверяет, является ли строка строкой заголовков таблицы."""
    header_keywords = ["класс", "фамил", "имя", "отчеств", "фио", "ученик", "class", "surname", "name"]
    joined = " ".join(c.lower() for c in cells if c)
    match_count = sum(1 for kw in header_keywords if kw in joined)
    return match_count >= 1


def _clean_cell(val: object) -> str:
    """Очищает значение ячейки в строку."""
    if val is None:
        return ""
    return str(val).strip()


def _parse_row_cells(cells: list[str]) -> ImportStudent | None:
    """Преобразует список ячеек одной строки в ImportStudent."""
    clean = [_clean_cell(c) for c in cells]
    while clean and clean[-1] == "":
        clean.pop()

    if not clean:
        return None

    klass, lname, fname, och = "", "", "", ""
    academic_year, school = "", ""

    if len(clean) >= 4:
        klass = clean[0]
        lname = clean[1]
        fname = clean[2]
        och = clean[3]
        if len(clean) >= 5:
            academic_year = clean[4]
        if len(clean) >= 6:
            school = clean[5]
    elif len(clean) == 3:
        # Проверим, первая колонка - класс или фамилия
        # Класс обычно короткий: "8а", "9-Б", "11", "10В"
        if re.match(r"^\d{1,2}\s*[-_—–]?[А-Яа-яA-Za-z]?$", clean[0]):
            klass = clean[0]
            lname = clean[1]
            fname = clean[2]
        else:
            # Фамилия Имя Отчество
            lname = clean[0]
            fname = clean[1]
            och = clean[2]
    elif len(clean) == 2:
        # Либо "Класс | ФИО", либо "Фамилия | Имя"
        if re.match(r"^\d{1,2}\s*[-_—–]?[А-Яа-яA-Za-z]?$", clean[0]):
            klass = clean[0]
            fio_parts = clean[1].split()
            if len(fio_parts) >= 1:
                lname = fio_parts[0]
            if len(fio_parts) >= 2:
                fname = fio_parts[1]
            if len(fio_parts) >= 3:
                och = " ".join(fio_parts[2:])
        else:
            lname = clean[0]
            fname = clean[1]
    elif len(clean) == 1:
        # ФИО в одной ячейке
        fio_parts = clean[0].split()
        if len(fio_parts) >= 1:
            lname = fio_parts[0]
        if len(fio_parts) >= 2:
            fname = fio_parts[1]
        if len(fio_parts) >= 3:
            och = " ".join(fio_parts[2:])

    return ImportStudent(
        klass=klass,
        lname=lname,
        fname=fname,
        och=och,
        academic_year=academic_year,
        school=school,
    )


def _map_header_columns(header_cells: list[str]) -> dict[str, int]:
    """Сопоставляет имена колонок по заголовкам."""
    col_map = {}
    for idx, c in enumerate(header_cells):
        val = c.lower().strip()
        if "класс" in val or val == "class":
            col_map["klass"] = idx
        elif "фамил" in val or "surname" in val or "lastname" in val:
            col_map["lname"] = idx
        elif "отчеств" in val or "patronymic" in val:
            col_map["och"] = idx
        elif "имя" in val or "firstname" in val or val == "name":
            col_map["fname"] = idx
        elif "фио" in val or "fio" in val:
            col_map["fio"] = idx
        elif "год" in val or "academic" in val or "year" in val:
            col_map["academic_year"] = idx
        elif "школ" in val or "school" in val:
            col_map["school"] = idx
    return col_map


def parse_txt(filepath: str) -> ImportResult:
    """Парсинг текстового файла (.txt)."""
    res = ImportResult()
    enc = detect_file_encoding(filepath)

    try:
        with open(filepath, "r", encoding=enc, errors="replace") as f:
            lines = [line.rstrip("\r\n") for line in f]
    except Exception as exc:
        res.parse_errors.append(f"Не удалось открыть файл: {exc}")
        return res

    non_empty = [l for l in lines if l.strip()]
    if not non_empty:
        res.parse_errors.append("Файл пуст")
        return res

    delim = detect_delimiter(non_empty)

    start_idx = 0
    first_cells = [c.strip() for c in non_empty[0].split(delim)]
    col_map = {}
    if _is_header_row(first_cells):
        col_map = _map_header_columns(first_cells)
        start_idx = 1

    for row_num, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        if start_idx == 1 and row_num == 1:
            continue

        cells = [c.strip() for c in line.split(delim)]
        if col_map:
            st = ImportStudent(
                klass=cells[col_map["klass"]] if "klass" in col_map and col_map["klass"] < len(cells) else "",
                lname=cells[col_map["lname"]] if "lname" in col_map and col_map["lname"] < len(cells) else "",
                fname=cells[col_map["fname"]] if "fname" in col_map and col_map["fname"] < len(cells) else "",
                och=cells[col_map["och"]] if "och" in col_map and col_map["och"] < len(cells) else "",
                academic_year=cells[col_map["academic_year"]] if "academic_year" in col_map and col_map["academic_year"] < len(cells) else "",
                school=cells[col_map["school"]] if "school" in col_map and col_map["school"] < len(cells) else "",
            )
            if "fio" in col_map and col_map["fio"] < len(cells) and not st.lname:
                fio_parts = cells[col_map["fio"]].split()
                if len(fio_parts) >= 1:
                    st.lname = fio_parts[0]
                if len(fio_parts) >= 2:
                    st.fname = fio_parts[1]
                if len(fio_parts) >= 3:
                    st.och = " ".join(fio_parts[2:])
        else:
            st = _parse_row_cells(cells)

        if st:
            res.students.append(st)
        else:
            res.parse_errors.append(f"Строка {row_num}: пустая или некорректная запись")

    return res


def parse_csv(filepath: str) -> ImportResult:
    """Парсинг CSV файла (.csv)."""
    res = ImportResult()
    enc = detect_file_encoding(filepath)

    try:
        with open(filepath, "r", encoding=enc, errors="replace", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            delim = ";"
            try:
                sniffer = csv.Sniffer()
                dialect = sniffer.sniff(sample, delimiters=";\t,")
                delim = dialect.delimiter
            except Exception:
                delim = detect_delimiter(sample.splitlines())

            reader = csv.reader(f, delimiter=delim)
            rows = list(reader)
    except Exception as exc:
        res.parse_errors.append(f"Не удалось прочитать CSV: {exc}")
        return res

    if not rows:
        res.parse_errors.append("CSV файл пуст")
        return res

    first_row = [_clean_cell(c) for c in rows[0]]
    col_map = {}
    start_idx = 0
    if _is_header_row(first_row):
        col_map = _map_header_columns(first_row)
        start_idx = 1

    for row_num, cells in enumerate(rows[start_idx:], start=start_idx + 1):
        clean_cells = [_clean_cell(c) for c in cells]
        if not any(clean_cells):
            continue

        if col_map:
            st = ImportStudent(
                klass=clean_cells[col_map["klass"]] if "klass" in col_map and col_map["klass"] < len(clean_cells) else "",
                lname=clean_cells[col_map["lname"]] if "lname" in col_map and col_map["lname"] < len(clean_cells) else "",
                fname=clean_cells[col_map["fname"]] if "fname" in col_map and col_map["fname"] < len(clean_cells) else "",
                och=clean_cells[col_map["och"]] if "och" in col_map and col_map["och"] < len(clean_cells) else "",
                academic_year=clean_cells[col_map["academic_year"]] if "academic_year" in col_map and col_map["academic_year"] < len(clean_cells) else "",
                school=clean_cells[col_map["school"]] if "school" in col_map and col_map["school"] < len(clean_cells) else "",
            )
            if "fio" in col_map and col_map["fio"] < len(clean_cells) and not st.lname:
                fio_parts = clean_cells[col_map["fio"]].split()
                if len(fio_parts) >= 1:
                    st.lname = fio_parts[0]
                if len(fio_parts) >= 2:
                    st.fname = fio_parts[1]
                if len(fio_parts) >= 3:
                    st.och = " ".join(fio_parts[2:])
        else:
            st = _parse_row_cells(clean_cells)

        if st:
            res.students.append(st)
        else:
            res.parse_errors.append(f"Строка {row_num}: некорректные данные")

    return res


def parse_xlsx(filepath: str) -> ImportResult:
    """Парсинг Excel файла (.xlsx)."""
    res = ImportResult()
    try:
        wb = openpyxl.load_workbook(filepath, data_only=True)
        sheet = wb.active
        if not sheet:
            res.parse_errors.append("В книге Excel нет активного листа")
            return res

        rows_data = []
        for row in sheet.iter_rows(values_only=True):
            clean_row = [_clean_cell(cell) for cell in row]
            if any(clean_row):
                rows_data.append(clean_row)
    except Exception as exc:
        res.parse_errors.append(f"Ошибка открытия Excel: {exc}")
        return res

    if not rows_data:
        res.parse_errors.append("Excel файл пуст")
        return res

    first_row = rows_data[0]
    col_map = {}
    start_idx = 0
    if _is_header_row(first_row):
        col_map = _map_header_columns(first_row)
        start_idx = 1

    for row_num, clean_cells in enumerate(rows_data[start_idx:], start=start_idx + 1):
        if col_map:
            st = ImportStudent(
                klass=clean_cells[col_map["klass"]] if "klass" in col_map and col_map["klass"] < len(clean_cells) else "",
                lname=clean_cells[col_map["lname"]] if "lname" in col_map and col_map["lname"] < len(clean_cells) else "",
                fname=clean_cells[col_map["fname"]] if "fname" in col_map and col_map["fname"] < len(clean_cells) else "",
                och=clean_cells[col_map["och"]] if "och" in col_map and col_map["och"] < len(clean_cells) else "",
                academic_year=clean_cells[col_map["academic_year"]] if "academic_year" in col_map and col_map["academic_year"] < len(clean_cells) else "",
                school=clean_cells[col_map["school"]] if "school" in col_map and col_map["school"] < len(clean_cells) else "",
            )
            if "fio" in col_map and col_map["fio"] < len(clean_cells) and not st.lname:
                fio_parts = clean_cells[col_map["fio"]].split()
                if len(fio_parts) >= 1:
                    st.lname = fio_parts[0]
                if len(fio_parts) >= 2:
                    st.fname = fio_parts[1]
                if len(fio_parts) >= 3:
                    st.och = " ".join(fio_parts[2:])
        else:
            st = _parse_row_cells(clean_cells)

        if st:
            res.students.append(st)
        else:
            res.parse_errors.append(f"Строка {row_num}: некорректная запись")

    return res


def parse_file(filepath: str) -> ImportResult:
    """Диспетчер парсинга файла по его расширению."""
    if not os.path.isfile(filepath):
        res = ImportResult()
        res.parse_errors.append(f"Файл не найден: {filepath}")
        return res

    ext = os.path.splitext(filepath)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        return parse_xlsx(filepath)
    elif ext == ".csv":
        return parse_csv(filepath)
    elif ext in (".txt", ".tsv"):
        return parse_txt(filepath)
    else:
        # Пробуем как текстовый файл
        return parse_txt(filepath)


def validate_students(students: list[ImportStudent], db_path: str) -> None:
    """Валидирует список студентов, находит ошибки и дубликаты."""
    existing_db: dict[tuple[str, str, str, str], int] = {}
    existing_3part: dict[tuple[str, str, str], int] = {}

    if os.path.exists(db_path):
        try:
            # Существующие ученики для проверки дублей: экранный таймаут.
            conn = get_connection(db_path, timeout=SCREEN_TIMEOUT)
            cur = conn.cursor()
            cur.execute(
                "SELECT id, COALESCE(klass, ''), lname, fname, COALESCE(och, '') FROM students"
            )
            for row in cur.fetchall():
                sid = int(row[0])
                k = str(row[1] or "").strip().lower()
                l = str(row[2] or "").strip().lower()
                fn = str(row[3] or "").strip().lower()
                o = str(row[4] or "").strip().lower()
                existing_db[(k, l, fn, o)] = sid
                existing_3part[(k, l, fn)] = sid
            # Соединение остаётся в пуле: close() закрыл бы общий файл базы.
        except Exception as exc:
            print(f"[student_import] Ошибка чтения существующих студентов: {exc}")

    seen_in_batch: dict[tuple[str, str, str, str], int] = {}

    for idx, st in enumerate(students):
        klass_clean = st.klass.strip()
        lname_clean = st.lname.strip()
        fname_clean = st.fname.strip()
        och_clean = st.och.strip()

        st.status = "ok"
        st.error_msg = ""
        st.existing_id = None

        # Проверка обязательных полей
        errors = []
        if not klass_clean:
            errors.append("Класс обязателен")
        if not lname_clean:
            errors.append("Фамилия обязательна")
        if not fname_clean:
            errors.append("Имя обязательно")
        if not och_clean:
            errors.append("Отчество обязательно")

        if errors:
            st.status = "error"
            st.error_msg = ", ".join(errors)
            continue

        key_4 = (klass_clean.lower(), lname_clean.lower(), fname_clean.lower(), och_clean.lower())
        key_3 = (klass_clean.lower(), lname_clean.lower(), fname_clean.lower())

        # Проверка дубликатов в базе данных
        if key_4 in existing_db:
            st.status = "duplicate"
            st.existing_id = existing_db[key_4]
            st.error_msg = f"Уже есть в базе данных (ID {st.existing_id})"
            continue
        elif key_3 in existing_3part:
            st.status = "duplicate"
            st.existing_id = existing_3part[key_3]
            st.error_msg = f"Совпадение по классу и ФИ (ID {st.existing_id})"
            continue

        # Проверка дубликатов внутри текущего пакета
        if key_4 in seen_in_batch:
            st.status = "duplicate"
            st.error_msg = f"Дубликат строки {seen_in_batch[key_4] + 1} внутри списка"
        else:
            seen_in_batch[key_4] = idx


def bulk_insert(
    db_path: str,
    students: list[ImportStudent],
    academic_year: str = "",
    school: str = "",
) -> int:
    """Массовая вставка студентов в SQLite БД."""
    if not students:
        return 0

    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Файл БД не найден: {db_path}")

    # Массовая вставка учеников (запись): ждём освобождения базы.
    conn = get_connection(db_path, timeout=DEFAULT_TIMEOUT)
    inserted = 0
    try:
        with db_guard.long_operation("импорт учеников"):
            cur = conn.cursor()

            # Убедимся, что колонки academic_year и school есть
            cur.execute("PRAGMA table_info(students)")
            existing_cols = {row[1] for row in cur.fetchall()}
            if "academic_year" not in existing_cols:
                cur.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
            if "school" not in existing_cols:
                cur.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")

            sql = """
            INSERT INTO students (
                klass, lname, fname, och, avg, level, skills, academic_year, school
            ) VALUES (?, ?, ?, ?, 3.0, 0, '{}', ?, ?)
        """

            for st in students:
                ay = st.academic_year.strip() or academic_year.strip()
                sch = st.school.strip() or school.strip()
                cur.execute(
                    sql,
                    (
                        st.klass.strip(),
                        st.lname.strip(),
                        st.fname.strip(),
                        st.och.strip(),
                        ay,
                        sch,
                    ),
                )
                inserted += 1

            conn.commit()
            # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
            ref_cache.invalidate(db_path)
    except Exception:
        conn.rollback()
        raise

    return inserted
