#!/usr/bin/env python3
"""Точечная очистка базы OfflineOGE: аудит и (по флагу) исправление мусора.

Режим по умолчанию — ТОЛЬКО ОТЧЁТ: команда ничего не меняет, только печатает
найденное. Запись выполняется лишь с ``--apply``.

Запуск::

    python tools/cleanup_data.py <путь к database.db>            # отчёт
    python tools/cleanup_data.py <путь к database.db> --apply    # все правки

Что чистится (подробности и обоснование — в функциях ниже):

1. ``task_skills``  — строки, чей ``task_id`` не соответствует ни одному
   ``tasks.image_path``. Такие строки-сироты приложение и так скрывает
   (см. ``app/ui_qt/stats/skills_usage.py``: «сироты» отсекаются по
   ``t.image_path``), а собственный путь удаления задания в приложении
   (``app/core/tasks_repository.py``) всегда стирает их вместе с заданием.
   Значит, инвариант приложения — ``task_skills ⊆ tasks.image_path``, и
   нарушающие его адресные строки удаляются.
2. ``messages``     — сообщения, адресованные несуществующему ученику
   (``student_id``) либо отправленные несуществующим учеником (``sender_id``).
   В текущей базе это ``id=10000``; такие сообщения недостижимы ни в одном окне.
3. ``task_mistakes`` — путь ошибки ведётся в формате ``"/N/img_name.jpg"``
   с ведущим слэшем (см. ``app/core/log_repo.py``, docstring ``append_mistake``:
   «формат, как раньше в oshibki.txt»). Поэтому ведущий ``/`` — это КАНОН, а не
   порча, и в колонке он не трогается. Битым считается только путь, который не
   соответствует заданию даже после снятия ``/``; такой путь восстанавливается
   по уникальному имени файла среди ``tasks.image_path`` и переписывается в
   канон ``"/{image_path}"``. Нераспознанные строки НЕ удаляются — журнал ошибок
   не уничтожаем, только сообщаем о них.
4. ``students.school`` / ``settings.current_school`` — разные написания одной
   школы. Приводятся к одному варианту (по умолчанию — самый частый в базе).


Гарантии:

* схема не меняется (никаких ALTER/CREATE/DROP);
* нет ``DELETE FROM`` таблицы целиком — только адресные удаления и нормализация;
* все правки идут одной транзакцией (BEGIN IMMEDIATE … COMMIT);
* перед записью рядом создаётся резервная копия
  ``<база>.before-cleanup_<ШТАМП>``;
* защитный отказ писать в каталог ``fle13112026`` (он в репозитории только для
  чтения — см. AGENTS.md).
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import datetime


# Вариант написания школы «по умолчанию». Пустая строка — взять самый частый
# вариант прямо из базы (он же рекомендация; в отчёте видно, какой выбран).
DEFAULT_SCHOOL = ""
# Вариант-заглушка для argparse: ``--school`` без значения = взять рекомендованный.
SCHOOL_RECOMMENDED = "\x00recommended\x00"

# Каталог, куда писать запрещено: рабочая копия эталонной базы, доступна только
# на чтение по правилам репозитория (AGENTS.md).
READONLY_DIR = "fle13112026"

ITEM_TASK_SKILLS = "task-skills"
ITEM_MESSAGES = "messages"
ITEM_MISTAKES = "mistakes"
ITEM_SCHOOL = "school"
ALL_ITEMS = (ITEM_TASK_SKILLS, ITEM_MESSAGES, ITEM_MISTAKES, ITEM_SCHOOL)


# --------------------------------------------------------------------------- #
# Подключение и мелкие помощники
# --------------------------------------------------------------------------- #

def connect(db_path: str, readonly: bool) -> sqlite3.Connection:
    """Открывает базу. В режиме отчёта — только чтение, чтобы ничего не тронуть."""
    if readonly:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    else:
        conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {str(r[0]) for r in rows}


def count(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def table_count(conn: sqlite3.Connection, table: str) -> int:
    return count(conn, f'SELECT COUNT(*) FROM "{table}"')


def image_root(db_path: str) -> str:
    """Каталог, относительно которого лежат ``tasks.image_path``.

    Приложение хранит пути относительно каталога базы (для ``fle/database.db``
    это сам ``fle/``). Используется только для проверки наличия файла на диске.
    """
    return os.path.dirname(os.path.abspath(db_path))


# --------------------------------------------------------------------------- #
# 1. task_skills — сироты по tasks.image_path
# --------------------------------------------------------------------------- #

def audit_task_skills(conn: sqlite3.Connection) -> dict:
    """Строки ``task_skills``, чей ``task_id`` отсутствует в ``tasks.image_path``.

    ``task_id`` в этой таблице — не число, а путь картинки: приложение джойнит
    ``task_skills.task_id`` к ``tasks.image_path`` (см.
    ``app/ui_qt/stats/skill_tasks_dialog.py``). Сирота = строка, которую этот
    джойн не находит; такая запись не видна ни в одной статистике.
    """
    total = table_count(conn, "task_skills")
    orphan_rows = count(
        conn,
        "SELECT COUNT(*) FROM task_skills ts "
        "WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.image_path = ts.task_id)",
    )
    distinct = count(
        conn,
        "SELECT COUNT(DISTINCT ts.task_id) FROM task_skills ts "
        "WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.image_path = ts.task_id)",
    )
    examples = [
        (str(r["task_id"]), int(r["n"]))
        for r in conn.execute(
            "SELECT ts.task_id, COUNT(*) AS n FROM task_skills ts "
            "WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.image_path = ts.task_id) "
            "GROUP BY ts.task_id ORDER BY n DESC, ts.task_id LIMIT 8"
        )
    ]
    return {
        "total": total,
        "orphan_rows": orphan_rows,
        "orphan_ids": distinct,
        "examples": examples,
    }


def apply_task_skills(conn: sqlite3.Connection) -> int:
    """Адресно удаляет строки-сироты ``task_skills``. Возвращает число удалённых."""
    cur = conn.execute(
        "DELETE FROM task_skills "
        "WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.image_path = task_skills.task_id)"
    )
    return cur.rowcount or 0


# --------------------------------------------------------------------------- #
# 2. messages — несуществующий отправитель/получатель
# --------------------------------------------------------------------------- #

def audit_messages(conn: sqlite3.Connection) -> dict:
    """Сообщения с ``student_id``/``sender_id`` несуществующего ученика."""
    total = table_count(conn, "messages")
    bad_students = count(
        conn,
        "SELECT COUNT(*) FROM messages m "
        "WHERE NOT EXISTS (SELECT 1 FROM students s WHERE s.id = m.student_id)",
    )
    bad_senders = count(
        conn,
        "SELECT COUNT(*) FROM messages m "
        "WHERE m.sender_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM students s WHERE s.id = m.sender_id)",
    )
    # Сколько строк будет удалено по объединённому условию.
    affected = count(
        conn,
        "SELECT COUNT(*) FROM messages m WHERE "
        "NOT EXISTS (SELECT 1 FROM students s WHERE s.id = m.student_id) "
        "OR (m.sender_id IS NOT NULL "
        "    AND NOT EXISTS (SELECT 1 FROM students s WHERE s.id = m.sender_id))",
    )
    examples = [
        (int(r["message_id"]), r["sender_type"], r["sender_id"], int(r["student_id"]))
        for r in conn.execute(
            "SELECT m.message_id, m.sender_type, m.sender_id, m.student_id FROM messages m "
            "WHERE NOT EXISTS (SELECT 1 FROM students s WHERE s.id = m.student_id) "
            "OR (m.sender_id IS NOT NULL "
            "    AND NOT EXISTS (SELECT 1 FROM students s WHERE s.id = m.sender_id)) "
            "ORDER BY m.message_id LIMIT 8"
        )
    ]
    student_range = conn.execute(
        "SELECT MIN(id), MAX(id) FROM students"
    ).fetchone()
    return {
        "total": total,
        "bad_students": bad_students,
        "bad_senders": bad_senders,
        "affected": affected,
        "examples": examples,
        "student_range": (student_range[0], student_range[1]),
    }


def apply_messages(conn: sqlite3.Connection) -> int:
    """Адресно удаляет сообщения с несуществующим отправителем/получателем."""
    cur = conn.execute(
        "DELETE FROM messages WHERE "
        "NOT EXISTS (SELECT 1 FROM students s WHERE s.id = messages.student_id) "
        "OR (messages.sender_id IS NOT NULL "
        "    AND NOT EXISTS (SELECT 1 FROM students s WHERE s.id = messages.sender_id))"
    )
    return cur.rowcount or 0


# --------------------------------------------------------------------------- #
# 3. task_mistakes — восстановление/нормализация пути
# --------------------------------------------------------------------------- #

def _tasks_index(conn: sqlite3.Connection):
    """Множество ``tasks.image_path`` и карта «имя файла (lowercase) → пути»."""
    paths = [str(r[0]) for r in conn.execute("SELECT image_path FROM tasks")]
    exact = set(paths)
    by_name: dict[str, list[str]] = {}
    for p in paths:
        by_name.setdefault(os.path.basename(p).lower(), []).append(p)
    return exact, by_name


def audit_mistakes(conn: sqlite3.Connection, root: str) -> dict:
    """Разбор ``task_mistakes``: канон, восстанавливаемые и нераспознанные пути.

    Канон для этой таблицы — ``"/" + tasks.image_path`` (ведущий слэш). Поэтому
    «нормально» — не отсутствие слэша, а совпадение с заданием после снятия
    слэша. Восстанавливаемые строки находятся по уникальному имени файла среди
    ``tasks.image_path`` (и файл при этом лежит на диске).
    """
    total = table_count(conn, "task_mistakes")
    distinct = count(conn, "SELECT COUNT(DISTINCT task_path) FROM task_mistakes")
    exact, by_name = _tasks_index(conn)

    ok = 0                       # путь уже указывает на существующее задание
    repairable: list[tuple[int, str, str]] = []   # (id, старый путь, новый путь)
    unrepairable: list[tuple[int, str]] = []      # удалять не будем — только в отчёт

    for row in conn.execute("SELECT id, task_path FROM task_mistakes ORDER BY id"):
        row_id = int(row["id"])
        raw = str(row["task_path"])
        norm = raw.lstrip("/")
        if norm in exact:
            ok += 1
            continue
        # Пробуем восстановить по имени файла: имя должно быть уникальным среди
        # заданий. Существование файла на диске не обязательно — авторитет это
        # сама таблица tasks; наличие файла лишь подтверждает догадку.
        candidates = by_name.get(os.path.basename(norm).lower(), [])
        if len(candidates) == 1:
            repairable.append((row_id, raw, "/" + candidates[0]))
        else:
            unrepairable.append((row_id, raw))

    repairable_distinct = len({new for _, _, new in repairable})
    unrepairable_distinct = len({old for _, old in unrepairable})
    return {
        "total": total,
        "distinct": distinct,
        "ok": ok,
        "repairable": repairable,
        "repairable_distinct": repairable_distinct,
        "unrepairable": unrepairable,
        "unrepairable_distinct": unrepairable_distinct,
        "with_slash": count(conn, "SELECT COUNT(*) FROM task_mistakes WHERE task_path LIKE '/%'"),
    }


def apply_mistakes(conn: sqlite3.Connection, repairable: list) -> int:
    """Переписывает восстановимые пути в канон ``"/{image_path}"``.

    Нераспознанные пути не трогаются: журнал ошибок — исторические данные, и
    угадывать за него нельзя.
    """
    changed = 0
    for row_id, _old, new in repairable:
        cur = conn.execute(
            "UPDATE task_mistakes SET task_path = ? WHERE id = ? AND task_path <> ?",
            (new, row_id, new),
        )
        changed += cur.rowcount or 0
    return changed


# --------------------------------------------------------------------------- #
# 4. school — единое написание
# --------------------------------------------------------------------------- #

def audit_school(conn: sqlite3.Connection) -> dict:
    """Разные написания ``students.school`` и текущее ``settings.current_school``."""
    variants = [
        (str(r["school"]), int(r["n"]))
        for r in conn.execute(
            "SELECT school, COUNT(*) AS n FROM students GROUP BY school ORDER BY n DESC, school"
        )
    ]
    students = count(conn, "SELECT COUNT(*) FROM students")
    current = conn.execute(
        "SELECT value FROM settings WHERE key = 'current_school'"
    ).fetchone()
    return {
        "variants": variants,
        "students": students,
        "current_school": (None if current is None else str(current[0])),
    }


def recommend_school(audit: dict) -> str:
    """Рекомендация: самый частый вариант в базе (при равенстве — с пробелом)."""
    if DEFAULT_SCHOOL:
        return DEFAULT_SCHOOL
    if not audit["variants"]:
        return ""
    # "ГБОУ СОШ с. Ягодное" с пробелом — верное оформление аббревиатуры «с.»;
    # при равном числе учеников предпочитаем его.
    return sorted(
        audit["variants"],
        key=lambda item: (-item[1], "" if " " in item[0] else "z", item[0]),
    )[0][0]


def apply_school(conn: sqlite3.Connection, name: str) -> tuple[int, int]:
    """Приводит ``students.school`` и ``settings.current_school`` к ``name``."""
    cur_students = conn.execute(
        "UPDATE students SET school = ? WHERE school <> ?", (name, name)
    )
    cur_setting = conn.execute(
        "UPDATE settings SET value = ? WHERE key = 'current_school' AND value <> ?",
        (name, name),
    )
    return cur_students.rowcount or 0, cur_setting.rowcount or 0


# --------------------------------------------------------------------------- #
# Служебное: целостность, бэкап, вывод
# --------------------------------------------------------------------------- #

def integrity_report(conn: sqlite3.Connection) -> list[str]:
    """``PRAGMA quick_check`` и ``PRAGMA foreign_key_check`` в виде строк."""
    lines = []
    quick = [str(r[0]) for r in conn.execute("PRAGMA quick_check")]
    lines.append(f"quick_check: {'ok' if quick == ['ok'] else '; '.join(quick)}")
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    if not fk:
        lines.append("foreign_key_check: нарушений нет")
    else:
        lines.append(f"foreign_key_check: нарушений {len(fk)} (первое: {tuple(fk[0])})")
    return lines


def make_backup(db_path: str) -> str:
    """Копия базы рядом: ``<база>.before-cleanup_<ШТАМП>`` (консистентная).

    Копия делается через sqlite API, а не копированием файла: так снимок
    учитывает незавершённые WAL-транзакции и не разваливается на сетевой папке.
    """
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = f"{db_path}.before-cleanup_{stamp}"
    src = sqlite3.connect(db_path, timeout=30)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return dest


def snapshot(conn: sqlite3.Connection, tables: set[str]) -> dict[str, int]:
    """Счётчики строк по интересующим таблицам — для вывода «до/после»."""
    result = {}
    for table in ("tasks", "task_skills", "messages", "task_mistakes", "students", "settings"):
        if table in tables:
            result[table] = table_count(conn, table)
    return result


def print_snapshot(title: str, snap: dict[str, int]) -> None:
    print(f"  {title}: " + ", ".join(f"{k}={v}" for k, v in snap.items()))


# --------------------------------------------------------------------------- #
# Печать отчёта
# --------------------------------------------------------------------------- #

def print_audit(audit: dict, root: str, school_recommendation: str) -> None:
    ts = audit["task_skills"]
    print("\n[АУДИТ]")
    print(
        f"  1. task_skills: всего {ts['total']}, сирот {ts['orphan_rows']} строк "
        f"({ts['orphan_ids']} разных task_id) — ссылаются на задания, которых нет в tasks"
    )
    for task_id, n in ts["examples"]:
        on_disk = os.path.exists(os.path.join(root, task_id.lstrip("/")))
        print(f"       пример: {task_id!r} × {n}, файл на диске: {'да' if on_disk else 'нет'}")

    msg = audit["messages"]
    lo, hi = msg["student_range"]
    print(
        f"  2. messages: всего {msg['total']}, student_id вне students "
        f"{msg['bad_students']}, sender_id вне students {msg['bad_senders']}; "
        f"к удалению уникальных строк {msg['affected']} (диапазон id учеников {lo}..{hi})"
    )
    for mid, stype, sid, stud in msg["examples"]:
        print(f"       пример: message_id={mid} sender_type={stype} sender_id={sid} student_id={stud}")

    mis = audit["mistakes"]
    print(
        f"  3. task_mistakes: всего {mis['total']} ({mis['distinct']} разных путей); "
        f"с ведущим '/' {mis['with_slash']} — это канон формата"
    )
    print(
        f"       путь уже верен после снятия '/': {mis['ok']} строк; "
        f"восстановимо по имени файла: {len(mis['repairable'])} строк "
        f"({mis['repairable_distinct']} разных задач); нераспознано: "
        f"{len(mis['unrepairable'])} строк ({mis['unrepairable_distinct']} разных путей)"
    )
    for row_id, old, new in mis["repairable"][:8]:
        print(f"       починка: id={row_id} {old!r} -> {new!r}")
    for row_id, old in mis["unrepairable"][:8]:
        print(f"       не восстановить: id={row_id} {old!r} (нет однозначного задания по имени файла)")

    sch = audit["school"]
    print(
        f"  4. school: разных написаний {len(sch['variants'])}, "
        f"current_school={sch['current_school']!r}"
    )
    for name, n in sch["variants"]:
        mark = "  <== рекомендую" if name == school_recommendation else ""
        print(f"       {name!r}: учеников {n}{mark}")
    if len(sch["variants"]) > 1:
        print(
            "       почему: берём самый частый вариант; написание «с.» — сокращение, "
            "после него по правилам ставится пробел, поэтому «с. Ягодное» корректнее."
        )


# --------------------------------------------------------------------------- #
# Точка входа
# --------------------------------------------------------------------------- #

def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Аудит и точечная очистка базы OfflineOGE (по умолчанию — только отчёт).",
    )
    parser.add_argument("db", help="путь к database.db")
    parser.add_argument(
        "--apply", action="store_true",
        help="выполнить правки в одной транзакции и сделать копию базы рядом",
    )
    parser.add_argument(
        "--task-skills", dest=ITEM_TASK_SKILLS, action="store_true",
        help="чинить task_skills (удалить строки-сироты)",
    )
    parser.add_argument(
        "--messages", dest=ITEM_MESSAGES, action="store_true",
        help="чинить messages (удалить сообщения несуществующих учеников)",
    )
    parser.add_argument(
        "--mistakes", dest=ITEM_MISTAKES, action="store_true",
        help="чинить task_mistakes (нормализовать/восстановить пути)",
    )
    parser.add_argument(
        "--school", dest=ITEM_SCHOOL, nargs="?", const=SCHOOL_RECOMMENDED, default=None,
        metavar="НАЗВАНИЕ",
        help="привести students.school и settings.current_school к одному написанию; "
             "без значения берётся рекомендованный вариант",
    )
    parser.add_argument(
        "--images-root", default=None, metavar="КАТАЛОГ",
        help="каталог с картинками заданий для проверки наличия файлов "
             "(по умолчанию — каталог базы)",
    )
    return parser.parse_args(argv)


def selected_items(args: argparse.Namespace) -> set[str]:
    """Какие виды мусора чинить. Без флагов — все (см. условие задачи)."""
    chosen = {
        name for name in ALL_ITEMS
        if getattr(args, name, None) is not None and getattr(args, name) is not False
    }
    return chosen or set(ALL_ITEMS)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    db_path = os.path.abspath(args.db)
    if not os.path.exists(db_path):
        print(f"нет файла: {db_path}", file=sys.stderr)
        return 2

    apply_mode = args.apply
    if apply_mode and READONLY_DIR in db_path.split(os.sep):
        print(
            f"отказ: {db_path} лежит в каталоге {READONLY_DIR!r} — он только для чтения",
            file=sys.stderr,
        )
        return 2

    items = selected_items(args)
    root = os.path.abspath(args.images_root) if args.images_root else image_root(db_path)

    print(f"[БАЗА] {db_path}")
    print(f"[РЕЖИМ] {'--apply (запись)' if apply_mode else 'только отчёт'}")
    print(f"[ЧИНИТЬ] {', '.join(sorted(items))}")

    conn = connect(db_path, readonly=not apply_mode)
    try:
        tables = table_names(conn)
        before = snapshot(conn, tables)

        ts_audit = audit_task_skills(conn)
        msg_audit = audit_messages(conn)
        mis_audit = audit_mistakes(conn, root)
        sch_audit = audit_school(conn)
        recommendation = recommend_school(sch_audit)
        audit = {
            "task_skills": ts_audit,
            "messages": msg_audit,
            "mistakes": mis_audit,
            "school": sch_audit,
        }

        print_audit(audit, root, recommendation)
        print("\n[ЦЕЛОСТНОСТЬ ДО]")
        for line in integrity_report(conn):
            print(f"  {line}")

        if not apply_mode:
            print("\n[ИТОГ] режим отчёта: база не изменена.")
            print("       для правки добавьте --apply.")
            print_snapshot("строк в таблицах", before)
            return 0

        # ---- запись ----
        school_name = recommendation
        if args.school is not None and args.school != SCHOOL_RECOMMENDED:
            school_name = args.school

        # Сколько строк затронет каждая выбранная проверка — если чинить нечего,
        # повторный запуск не создаёт лишнюю копию и не открывает транзакцию.
        planned = {}
        if ITEM_TASK_SKILLS in items:
            planned["task_skills"] = ts_audit["orphan_rows"]
        if ITEM_MESSAGES in items:
            planned["messages"] = msg_audit["affected"]
        if ITEM_MISTAKES in items:
            planned["mistakes"] = len(mis_audit["repairable"])
        if ITEM_SCHOOL in items:
            planned["school"] = count(
                conn, "SELECT COUNT(*) FROM students WHERE school <> ?", (school_name,)
            ) + count(
                conn,
                "SELECT COUNT(*) FROM settings WHERE key = 'current_school' AND value <> ?",
                (school_name,),
            )
        if not any(planned.values()):
            print("\n[ИТОГ] чинить нечего: выбранные проверки чистые, база не изменена.")
            print_snapshot("строк в таблицах", before)
            return 0

        backup = make_backup(db_path)
        print(f"\n[КОПИЯ] {backup}")

        conn.execute("BEGIN IMMEDIATE")
        try:
            report: list[str] = []
            if ITEM_TASK_SKILLS in items:
                n = apply_task_skills(conn)
                report.append(f"task_skills: удалено строк-сирот {n}")
            if ITEM_MESSAGES in items:
                n = apply_messages(conn)
                report.append(f"messages: удалено строк {n}")
            if ITEM_MISTAKES in items:
                n = apply_mistakes(conn, mis_audit["repairable"])
                report.append(
                    f"task_mistakes: нормализовано путей {n}; "
                    f"нераспознанных оставлено {len(mis_audit['unrepairable'])}"
                )
            if ITEM_SCHOOL in items:
                s_cnt, set_cnt = apply_school(conn, school_name)
                report.append(
                    f"school: обновлено учеников {s_cnt}, settings.current_school {set_cnt} "
                    f"-> {school_name!r}"
                )
            conn.commit()
        except Exception:
            conn.rollback()
            print("[ОШИБКА] транзакция откатана, база не изменена.")
            raise

        print("\n[СДЕЛАНО]")
        for line in report:
            print(f"  {line}")

        print("\n[ЦЕЛОСТНОСТЬ ПОСЛЕ]")
        for line in integrity_report(conn):
            print(f"  {line}")

        after = snapshot(conn, tables)
        print("\n[ДО/ПОСЛЕ]")
        print_snapshot("до   ", before)
        print_snapshot("после", after)
        delta = {k: after.get(k, 0) - before.get(k, 0) for k in before}
        print("  дельта: " + ", ".join(f"{k}={v:+d}" for k, v in delta.items()))

        # Повторный аудит на изменённой базе — проверка идемпотентности.
        again_ts = audit_task_skills(conn)
        again_msg = audit_messages(conn)
        again_mis = audit_mistakes(conn, root)
        again_sch = audit_school(conn)
        print("\n[ПОВТОРНЫЙ АУДИТ]")
        print(f"  task_skills сирот: {again_ts['orphan_rows']}")
        print(f"  messages битых: {again_msg['affected']}")
        print(f"  task_mistakes нераспознанных: {len(again_mis['unrepairable'])}, "
              f"восстановимых: {len(again_mis['repairable'])}")
        print(f"  school вариантов: {len(again_sch['variants'])}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
