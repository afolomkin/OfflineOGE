"""Засчитать отложенные тесты как сданные.

Когда база на общей папке заблокирована, ученик нажимает «Отложить», а
ответы сохраняются в ``pending_sessions`` без записи в ``database.db``.
Если урок закончился, продолжить тест уже некому — этот скрипт считает
отложенную сессию обычной сдачей: баллы, оценка, навыки, ошибки, черновики
и запись в журнал создаются тем же кодом, что и кнопкой «Сдать работу».

Запуск на учительском компьютере (база должна быть свободна):

    python tools/finalize_pending.py --list
    python tools/finalize_pending.py --apply --class 9б --class 9в --date 2026-11-13
    python tools/finalize_pending.py --apply --date 2026-11-13 --exclude-file 070e4d7395
    python tools/finalize_pending.py --apply --all --yes

По умолчанию ничего не пишется: без ``--apply`` скрипт только показывает
найденные сессии и предварительные баллы. Перед записью в ``backup``
создаётся копия ``database.db``, а сами файлы сессий копируются в
``backup/pending_sessions_done_<время>`` — уже после успешной записи
штатный код удаляет исходный файл сессии.

Пропускаются без записи:

* сессии, у которых уже есть запись ``test_history`` с тем же id варианта;
* сессии ученика, у которого в этот день уже есть незаблокированная
  запись (защита от двойного засчитывания; ``--force`` снимает проверку);
* сессии, для которых в ``students`` нет карточки ученика.

Код возврата: 0 — всё обработано, 1 — были пропуски или ошибки,
2 — неверные аргументы/нет данных.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core import backup, pending_sessions, settings_repo  # noqa: E402
from app.core.app_paths import read_set_txt  # noqa: E402

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_ERROR = 2


@dataclass
class PendingEntry:
    """Одна отложенная сессия и всё, что удалось о ней узнать."""

    path: str
    name: str
    key: str = ""
    session: dict = field(default_factory=dict)
    klass: str = ""
    lname: str = ""
    fname: str = ""
    och: str = ""
    student_id: int = 0
    variant: str = ""
    date: str = ""
    answers: list = field(default_factory=list)
    images: list = field(default_factory=list)
    preview_score: int = 0
    preview_grade: int = 0
    filled: int = 0
    blocked_reason: str = ""

    @property
    def fio(self) -> str:
        return " ".join(p for p in (self.lname, self.fname, self.och) if p)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Засчитать отложенные тесты (pending_sessions) как сданные.",
    )
    parser.add_argument(
        "--data",
        default="",
        help="папка данных (по умолчанию — путь из set.txt)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="только показать сессии (действие по умолчанию)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="записать результаты в database.db",
    )
    parser.add_argument(
        "--class",
        dest="classes",
        action="append",
        default=[],
        metavar="КЛАСС",
        help="класс ученика, можно указать несколько раз",
    )
    parser.add_argument(
        "--date",
        default="",
        metavar="ГГГГ-ММ-ДД",
        help="дата теста (поле test_date отложенной сессии)",
    )
    parser.add_argument(
        "--student",
        default="",
        metavar="ТЕКСТ",
        help="часть ФИО ученика (без учёта регистра)",
    )
    parser.add_argument(
        "--file",
        dest="files",
        action="append",
        default=[],
        metavar="ХЭШ",
        help="начало имени файла сессии, можно несколько раз",
    )
    parser.add_argument(
        "--exclude-file",
        dest="exclude_files",
        action="append",
        default=[],
        metavar="ХЭШ",
        help="исключить файл сессии по началу имени, можно несколько раз",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="все сессии (без фильтров; требует --apply)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="засчитывать даже если у ученика уже есть запись за этот день",
    )
    parser.add_argument(
        "--recalc-levels",
        action="store_true",
        help="после записи пересчитать уровни заданий (медленно на сети)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="не спрашивать подтверждение перед записью",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="вывести отчёт в JSON",
    )
    return parser.parse_args(argv)


# --------------------------------------------------------------------------- #
# Чтение сессий без записи в папку данных
# --------------------------------------------------------------------------- #
def _read_session(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _resolve_student(conn: sqlite3.Connection, key: str):
    row = conn.execute(
        "SELECT id, klass, lname, fname, och FROM students "
        "WHERE (COALESCE(klass,'') || '_' || lname || '_' || fname || '_' || "
        "COALESCE(och,'')) = ? LIMIT 1",
        (key,),
    ).fetchone()
    return row


def _preview(entry: PendingEntry, answer_map: dict, thresholds: dict) -> None:
    images = [os.path.basename(str(path)) for path in entry.images]
    answers = list(entry.answers)
    score = 0
    for index, image in enumerate(images):
        user = str(answers[index]).strip().lower() if index < len(answers) else ""
        right = answer_map.get(image)
        if right and user == str(right).lower():
            score += 1
    entry.preview_score = score
    entry.preview_grade = _grade(score, thresholds)
    entry.filled = sum(1 for a in answers if str(a).strip())


def _grade(score: int, thresholds: dict) -> int:
    if score >= int(thresholds.get("grade_5_min", 9)):
        return 5
    if score >= int(thresholds.get("grade_4_min", 6)):
        return 4
    if score >= int(thresholds.get("grade_3_min", 4)):
        return 3
    return 2


def load_entries(base_path: str) -> list[PendingEntry]:
    """Читает все файлы отложенных сессий и сопоставляет их с учениками."""
    directory = pending_sessions.sessions_dir(base_path)
    if not os.path.isdir(directory):
        return []

    from app.core.tasks_repository import get_answer_map

    thresholds = settings_repo.get_grade_thresholds(base_path)
    answer_map = get_answer_map(base_path)

    db_path = os.path.join(base_path, "database.db")
    conn = sqlite3.connect(f"file:{db_path.replace(os.sep, '/')}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    entries: list[PendingEntry] = []
    try:
        for name in sorted(os.listdir(directory)):
            if not name.endswith(".json") or name == pending_sessions.MARKER_FILENAME:
                continue
            path = os.path.join(directory, name)
            data = _read_session(path)
            if not data:
                continue
            session = data.get("session") if isinstance(data.get("session"), dict) else {}
            key = str(data.get("key") or "")
            entry = PendingEntry(path=path, name=name, key=key, session=session)
            entry.variant = str(session.get("variant") or "")
            entry.date = str(session.get("date") or "")
            entry.answers = list(session.get("answers") or [])
            entry.images = list(session.get("images") or [])

            row = _resolve_student(conn, key) if key else None
            if row is None:
                entry.blocked_reason = "нет карточки ученика в students"
            else:
                entry.student_id = int(row["id"])
                entry.klass = row["klass"] or ""
                entry.lname = row["lname"] or ""
                entry.fname = row["fname"] or ""
                entry.och = row["och"] or ""
                _preview(entry, answer_map, thresholds)

                if not entry.variant.isdigit():
                    entry.blocked_reason = f"некорректный номер варианта: {entry.variant!r}"
                elif not entry.images:
                    entry.blocked_reason = "в сессии нет списка заданий"
                else:
                    taken = conn.execute(
                        "SELECT student_id FROM test_history WHERE id = ?",
                        (int(entry.variant),),
                    ).fetchone()
                    if taken is not None:
                        entry.blocked_reason = (
                            "вариант уже есть в test_history"
                            f" (student_id={taken['student_id']})"
                        )
                    else:
                        same_day = conn.execute(
                            "SELECT id, total_score, grade FROM test_history "
                            "WHERE student_id = ? AND test_date = ? "
                            "AND COALESCE(blocked, 0) = 0 LIMIT 1",
                            (entry.student_id, entry.date),
                        ).fetchone()
                        if same_day is not None:
                            entry.blocked_reason = (
                                "у ученика уже есть запись за этот день: "
                                f"id={same_day['id']} "
                                f"{same_day['total_score']}/{same_day['grade']}"
                            )
            entries.append(entry)
    finally:
        conn.close()
    return entries


def _matches(entry: PendingEntry, args: argparse.Namespace) -> bool:
    if any(entry.name.startswith(prefix) for prefix in args.exclude_files):
        return False
    if args.all:
        return True
    if not (args.classes or args.date or args.student or args.files):
        return False
    if args.classes and entry.klass not in args.classes:
        return False
    if args.date and entry.date != args.date:
        return False
    if args.student and args.student.casefold() not in entry.fio.casefold():
        return False
    if args.files and not any(entry.name.startswith(prefix) for prefix in args.files):
        return False
    return True


# --------------------------------------------------------------------------- #
# Запись результата
# --------------------------------------------------------------------------- #
def _copy_database(base_path: str) -> str:
    """Копия database.db через backup API (безопасно для открытой базы)."""
    directory = backup.backup_dir(base_path)
    os.makedirs(directory, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = os.path.join(directory, f"database-finalize_{stamp}.db")
    counter = 2
    while os.path.exists(target):
        target = os.path.join(directory, f"database-finalize_{stamp}_{counter}.db")
        counter += 1
    source = os.path.join(base_path, "database.db")
    src = sqlite3.connect(source, timeout=15)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
    except Exception:
        try:
            os.remove(target)
        except OSError:
            pass
        raise
    finally:
        src.close()
    return target


def _archive_session(entry: PendingEntry, base_path: str, stamp: str) -> str:
    """Копия файла сессии до того, как штатный код её удалит."""
    directory = os.path.join(backup.backup_dir(base_path), f"pending_sessions_done_{stamp}")
    os.makedirs(directory, exist_ok=True)
    target = os.path.join(directory, entry.name)
    shutil.copy2(entry.path, target)
    return target


def _prepare_state(base_path: str) -> None:
    from app import _state
    from app.core.subject_profile import load_subject_profile
    from app.core.utils import Utils

    _state.filepath = base_path
    _state.subject_profile = load_subject_profile(base_path)
    _state.current_academic_year = settings_repo.get_current_academic_year(base_path)
    _state.grade_thresholds = settings_repo.get_grade_thresholds(base_path)
    _state.skills_updated_flag = False
    _state.utils = Utils(base_path)


def _finalize(entry: PendingEntry, base_path: str, recalc_levels: bool) -> dict:
    from app.ui_qt.testing.session import TestSession

    pending = {
        "student": [
            entry.klass,
            entry.lname,
            entry.fname,
            entry.och,
            entry.variant,
            entry.date,
        ],
        "images": list(entry.images),
    }
    session = TestSession(pending=pending, filepath=base_path)
    if not session.restored:
        raise RuntimeError(
            "сессия не подхватилась: ключ ученика или номер варианта не совпали"
        )
    if not session.student_id:
        raise RuntimeError("не удалось определить student_id")
    if session.total_tasks != len(entry.images):
        raise RuntimeError(
            f"в сессии {len(entry.images)} заданий, а профиль ждёт "
            f"{session.total_tasks}"
        )

    result = session.finish()
    if result.test_id is None:
        raise RuntimeError("результат не записан в test_history")
    if recalc_levels:
        session.run_deferred_analytics()
    return {
        "test_id": int(result.test_id),
        "total_score": result.total_score,
        "grade": result.grade,
        "total_tasks": result.total_tasks,
        "time": result.time_str,
    }


# --------------------------------------------------------------------------- #
# Отчёты
# --------------------------------------------------------------------------- #
def _print_table(entries: list[PendingEntry]) -> None:
    header = (
        f"{'файл':10} {'класс':5} {'ФИО':34} {'дата':10} {'вариант':8} "
        f"{'отв':>4} {'балл':>5} {'оценка':>6}  статус"
    )
    print(header)
    print("-" * len(header))
    for entry in entries:
        status = entry.blocked_reason or "готово к записи"
        print(
            f"{entry.name[:10]:10} {entry.klass or '?':5} {entry.fio[:34]:34} "
            f"{entry.date:10} {entry.variant:8} "
            f"{entry.filled:>4} {entry.preview_score:>5} {entry.preview_grade:>6}  {status}"
        )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    args = _parse_args(argv)
    base_path = args.data.strip() or read_set_txt()
    if not base_path:
        print("Не найден путь к данным: передайте --data или проверьте set.txt")
        return EXIT_ERROR
    base_path = os.path.normpath(os.path.abspath(base_path))
    if not os.path.isfile(os.path.join(base_path, "database.db")):
        print(f"Нет файла базы: {os.path.join(base_path, 'database.db')}")
        return EXIT_ERROR

    if args.all and (args.classes or args.date or args.student or args.files):
        print("--all нельзя сочетать с фильтрами")
        return EXIT_ERROR

    try:
        _prepare_state(base_path)
        entries = load_entries(base_path)
    except sqlite3.Error as exc:
        print(f"Не удалось прочитать базу: {exc}")
        return EXIT_ERROR
    if not entries:
        print(f"Отложенных сессий нет: {pending_sessions.sessions_dir(base_path)}")
        return EXIT_OK

    selected = [entry for entry in entries if _matches(entry, args)]
    if not args.all and not (args.classes or args.date or args.student or args.files):
        print("Показаны все сессии. Для записи добавьте --apply и фильтры "
              "(--class/--date/--student/--file) или --all.\n")

    if not args.apply:
        if not selected and (args.classes or args.date or args.student or args.files):
            print("Под заданные фильтры ничего не подошло.")
            return EXIT_OK
        _print_table(selected or entries)
        return EXIT_OK

    if not selected:
        print("Под заданные фильтры ничего не подошло.")
        return EXIT_OK

    ready = [entry for entry in selected if not entry.blocked_reason]
    skipped = [entry for entry in selected if entry.blocked_reason]

    print(f"Данные: {base_path}")
    print(f"К записи: {len(ready)}, пропуск: {len(skipped)}\n")
    _print_table(selected)

    if not ready:
        print("\nНечего записывать.")
        return EXIT_PARTIAL

    if not args.yes:
        try:
            answer = input("\nЗасчитать перечисленные тесты как сданные? [y/N]: ")
        except EOFError:
            answer = ""
        if answer.strip().casefold() not in ("y", "yes", "д", "да"):
            print("Отменено, база не изменялась.")
            return EXIT_OK

    if args.force:
        for entry in skipped:
            if entry.blocked_reason.startswith("у ученика уже есть запись"):
                entry.blocked_reason = ""
        ready = [entry for entry in selected if not entry.blocked_reason]
        skipped = [entry for entry in selected if entry.blocked_reason]

    print("\nСоздаю копию database.db…")
    try:
        backup_path = _copy_database(base_path)
        print(f"Копия: {backup_path}")
    except Exception as exc:  # noqa: BLE001
        print(f"Не удалось создать копию базы: {exc}")
        print("Запись отменена.")
        return EXIT_ERROR

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    done: list[dict] = []
    failed: list[dict] = []
    for index, entry in enumerate(ready, start=1):
        prefix = f"[{index}/{len(ready)}] {entry.klass} {entry.fio} ({entry.variant})"
        try:
            _archive_session(entry, base_path, stamp)
        except OSError as exc:
            print(f"{prefix}: не удалось сохранить копию сессии — {exc}")
        try:
            outcome = _finalize(entry, base_path, args.recalc_levels)
            done.append({"entry": entry, **outcome})
            print(
                f"{prefix}: {outcome['total_score']}/{outcome['total_tasks']}, "
                f"оценка {outcome['grade']}, тест id={outcome['test_id']}"
            )
            if os.path.exists(entry.path):
                pending_sessions.delete_session(base_path, entry.key)
        except Exception as exc:  # noqa: BLE001
            failed.append({"entry": entry, "error": str(exc)})
            print(f"{prefix}: ОШИБКА — {exc}")

    print("\nИтог:")
    print(f"  записано: {len(done)}")
    print(f"  пропущено: {len(skipped)}")
    print(f"  ошибок: {len(failed)}")
    if skipped:
        for entry in skipped:
            print(f"  пропуск {entry.name[:10]} {entry.klass} {entry.fio}: "
                  f"{entry.blocked_reason}")
    if failed:
        for item in failed:
            entry = item["entry"]
            print(f"  ошибка {entry.name[:10]} {entry.klass} {entry.fio}: "
                  f"{item['error']}")

    if args.json:
        payload = {
            "data": base_path,
            "backup": backup_path,
            "done": [
                {
                    "file": item["entry"].name,
                    "klass": item["entry"].klass,
                    "student": item["entry"].fio,
                    "variant": item["entry"].variant,
                    **{k: item[k] for k in ("test_id", "total_score", "grade")},
                }
                for item in done
            ],
            "skipped": [
                {
                    "file": entry.name,
                    "student": entry.fio,
                    "reason": entry.blocked_reason,
                }
                for entry in skipped
            ],
            "failed": [
                {"file": item["entry"].name, "error": item["error"]}
                for item in failed
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))

    return EXIT_PARTIAL if (failed or skipped) else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())