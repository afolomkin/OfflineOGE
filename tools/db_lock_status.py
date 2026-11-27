"""Проверка, свободна ли общая база, и кто её, вероятно, держит.

Запускается на любом компьютере (обычно на учительском), ничего не меняет
в базе и не требует запущенной программы:

    python tools/db_lock_status.py
    python tools/db_lock_status.py --data "Y:\\vs\\output\\start\\_internal\\fle"
    python tools/db_lock_status.py --no-probe      # только файлы, без подключения
    python tools/db_lock_status.py --watch 60      # ждать освобождения до минуты
    python tools/db_lock_status.py --json

Что показывает:

1. Файлы базы: размер, время последней записи, остаток журнала
   (``database.db-journal``) и горячий ли он (горячий — запись оборвалась).
2. Можно ли прямо сейчас взять блокировку записи (``BEGIN IMMEDIATE`` +
   ``ROLLBACK``) — как это делает страница «Здоровье базы».
3. Копии программы, которые работают, и те, что замолчали: ПК, у которого
   пропал heartbeat примерно тогда же, когда встала база, — самый вероятный
   держатель блокировки.

Код возврата: 0 — база свободна, 1 — заблокирована, 2 — ошибка запуска.
Так скрипт можно вызывать из bat-файла и проверять ``%ERRORLEVEL%``.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core.app_paths import read_set_txt  # noqa: E402
from app.core.computer_names import CACHE_FILENAME  # noqa: E402
from app.core import write_lock, writer_lease  # noqa: E402
from app.core.db_guard import probe_lock  # noqa: E402
from app.core.presence import STALE_AFTER_SECONDS, read_entries  # noqa: E402
from app.core.write_lease import read_entries as read_writers  # noqa: E402
from app.core.write_lease import STALE_AFTER_SECONDS as WRITER_STALE_SECONDS  # noqa: E402

#: Заголовок горячего журнала SQLite (все нули — журнал уже не нужен).
JOURNAL_MAGIC = b"\xd9\xd5\x05\xf9\x20\xa1\x63\xd7"

#: Сколько секунд ждать блокировку в одной пробе.
DEFAULT_TIMEOUT = 1.5

#: Насколько старые отметки presence ещё интересны в отчёте.
DEFAULT_STALE_HOURS = 12.0

#: Код возврата, когда база занята.
EXIT_LOCKED = 1

#: Код возврата при ошибке запуска (нет файла, неверный путь).
EXIT_ERROR = 2


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Показать, свободна ли общая база и кто её держит.",
    )
    parser.add_argument(
        "--data",
        default="",
        help="папка данных (по умолчанию — путь из set.txt)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"сколько ждать блокировку в одной пробе, с (по умолчанию {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--no-probe",
        action="store_true",
        help="не подключаться к базе: только файлы и presence",
    )
    parser.add_argument(
        "--watch",
        type=float,
        default=0.0,
        metavar="СЕКУНД",
        help="следить за базой, пока она не освободится (0 — одна проверка)",
    )
    parser.add_argument(
        "--stale-hours",
        type=float,
        default=DEFAULT_STALE_HOURS,
        help="показывать замолчавшие ПК не старше N часов",
    )
    parser.add_argument(
        "--integrity",
        action="store_true",
        help="дополнительно прогнать PRAGMA quick_check (медленно на сети)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="вывести отчёт в JSON",
    )
    return parser.parse_args(argv)


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            return f"{value:.0f} {unit}" if unit == "Б" else f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} ГБ"


def _stamp(moment: float) -> str:
    if not moment:
        return "—"
    return time.strftime("%d.%m %H:%M:%S", time.localtime(moment))


def _age_text(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 60:
        return f"{seconds:.0f} с"
    if seconds < 3600:
        return f"{seconds / 60:.0f} мин"
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    return f"{hours} ч {minutes} мин"


def _file_state(path: str) -> tuple[float, int]:
    try:
        stat = os.stat(path)
        return stat.st_mtime, stat.st_size
    except OSError:
        return 0.0, 0


def _journal_state(path: str) -> dict:
    """Есть ли журнал и осталась ли в нём незавершённая запись."""
    exists = os.path.isfile(path)
    modified, size = _file_state(path)
    state = {
        "exists": exists,
        "modified": modified,
        "size": size,
        "hot": False,
        "pages": 0,
    }
    if not exists:
        return state
    try:
        with open(path, "rb") as stream:
            head = stream.read(28)
    except OSError:
        return state
    if len(head) < 28:
        return state
    magic = head[:8]
    try:
        records, _checksum, pages = struct.unpack(">III", head[8:20])
    except struct.error:
        return state
    state["pages"] = pages
    state["hot"] = magic == JOURNAL_MAGIC and records > 0 and pages > 0
    return state


def _read_names_cache(base_path: str) -> dict[str, str]:
    """Читает кэш переименований, не заходя в базу (она может быть занята)."""
    path = os.path.join(base_path, CACHE_FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(raw).strip(): str(shown).strip()
        for raw, shown in data.items()
        if str(raw).strip() and str(shown).strip()
    }


def _group_instances(rows: list[dict]) -> list[dict]:
    """Схлопывает запуски одной копии на компьютере в одну строку.

    У одного ПК и пользователя может остаться несколько файлов presence
    от прошлых запусков. Для отчёта нужна самая свежая отметка, но
    количество запусков полезно показать: несколько копий на одном ПК —
    тоже повод присмотреться.
    """
    grouped: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (
            (row["computer"] or "").lower(),
            (row["user"] or "").lower(),
        )
        current = grouped.get(key)
        if current is None:
            row["instances"] = 1
            grouped[key] = row
            continue
        current["instances"] += 1
        if row["heartbeat"] > current["heartbeat"]:
            row["instances"] = current["instances"]
            grouped[key] = row
    return list(grouped.values())


def _collect_clients(base_path: str, stale_hours: float) -> dict:
    """Делит присутствие на «работают сейчас» и «замолчали»."""
    now = time.time()
    try:
        entries = read_entries(base_path, now=now, include_stale=True)
    except OSError:
        entries = []

    active: list[dict] = []
    stale: list[dict] = []
    limit = max(1.0, stale_hours * 3600)
    for entry in entries:
        moment = entry.heartbeat_at or entry.updated_at
        age = max(0.0, now - moment) if moment else float("inf")
        row = {
            "computer": entry.computer_name,
            "user": entry.username,
            "section": entry.section,
            "student": entry.student,
            "version": entry.version,
            "started_at": entry.started_at,
            "heartbeat": moment,
            "age": age,
        }
        if age <= STALE_AFTER_SECONDS:
            active.append(row)
        elif age <= limit:
            stale.append(row)
    active = _group_instances(active)
    stale = _group_instances(stale)
    active.sort(key=lambda item: (item["computer"].lower(), item["user"].lower()))
    stale.sort(key=lambda item: item["age"])
    return {"active": active, "stale": stale, "total": len(entries)}


def _collect_writers(base_path: str) -> list[dict]:
    """Заявки «кто пишет»: самый точный признак держателя блокировки."""
    now = time.time()
    try:
        entries = read_writers(base_path, now=now)
    except OSError:
        return []
    rows = []
    for entry in entries:
        rows.append(
            {
                "computer": entry.computer_name,
                "user": entry.username,
                "label": entry.label,
                "started_at": entry.started_at,
                "updated_at": entry.updated_at,
                "heartbeat": entry.last_seen,
                "age": entry.age(now),
                "duration": entry.duration,
                "stale": entry.stale(now),
                "version": entry.version,
            }
        )
    return rows


def _collect_gate(base_path: str) -> dict:
    """Замок записи: аренда, которую копии программы берут перед записью."""
    try:
        state = write_lock.status(base_path)
    except Exception as exc:  # noqa: BLE001 — отчёт не должен падать
        return {"enabled": False, "locked": False, "error": str(exc)}
    holder = state.holder
    return {
        "enabled": state.enabled,
        "locked": state.locked,
        "stale": state.stale,
        "age": state.age,
        "computer": holder.computer_name if holder else "",
        "user": holder.username if holder else "",
        "pid": holder.pid if holder else 0,
        "label": holder.label if holder else "",
        "version": holder.version if holder else "",
    }


def _collect_writer(base_path: str) -> dict:
    """Кто применяет общую очередь результатов."""
    try:
        writer_lease.configure(base_path)
        holder = writer_lease.status()
        age = writer_lease.holder_age() if holder is not None else 0.0
    except Exception as exc:  # noqa: BLE001 — отчёт не должен падать
        return {"error": str(exc)}
    return {
        "computer": holder.computer_name if holder else "",
        "user": holder.username if holder else "",
        "pid": holder.pid if holder else 0,
        "version": holder.version if holder else "",
        "age": age,
        "stale": bool(holder) and age > writer_lease.LEASE_TTL_SECONDS,
    }


def _inbox_count(base_path: str) -> int:
    folder = os.path.join(base_path, "inbox")
    try:
        return sum(
            1
            for name in os.listdir(folder)
            if name.endswith(".json") and os.path.isfile(os.path.join(folder, name))
        )
    except OSError:
        return 0


def _integrity_check(database: str) -> str:
    import sqlite3

    connection = None
    try:
        connection = sqlite3.connect(
            f"file:{database}?mode=ro", uri=True, timeout=2.0
        )
        row = connection.execute("PRAGMA quick_check").fetchone()
        return str(row[0]) if row else "нет ответа"
    except sqlite3.Error as exc:
        return f"не удалось проверить: {exc}"
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass


def _build_report(args: argparse.Namespace) -> dict:
    base_path = args.data.strip() or read_set_txt()
    if not base_path:
        raise SystemExit(
            "Не найден путь к данным: передайте --data или проверьте set.txt"
        )
    base_path = os.path.normpath(os.path.abspath(base_path))
    database = os.path.join(base_path, "database.db")
    if not os.path.isfile(database):
        raise SystemExit(f"Нет файла базы: {database}")

    modified, size = _file_state(database)
    journal = _journal_state(database + "-journal")

    probe = None
    if not args.no_probe:
        status = probe_lock(base_path, timeout=max(0.1, args.timeout))
        probe = {
            "locked": status.locked,
            "waited": status.waited,
            "error": status.error,
            "journal_mode": status.journal_mode,
        }

    report = {
        "data": base_path,
        "database": database,
        "size": size,
        "modified": modified,
        "journal": journal,
        "probe": probe,
        "write_lock": _collect_gate(base_path),
        "writer": _collect_writer(base_path),
        "inbox": _inbox_count(base_path),
        "writers": _collect_writers(base_path),
        "clients": _collect_clients(base_path, max(0.1, args.stale_hours)),
        "checked_at": time.time(),
    }
    if args.integrity:
        report["integrity"] = _integrity_check(database)
    return report


def _client_label(row: dict, names: dict[str, str]) -> str:
    computer = row["computer"] or "?"
    display = names.get(computer) or ""
    if display and display != computer:
        return f"{display} ({computer})"
    return computer


def _clock(moment: float) -> str:
    return time.strftime("%H:%M", time.localtime(moment)) if moment else "—"


def _print_client(row: dict, names: dict[str, str], tail: str) -> None:
    student = f" «{row['student']}»" if row["student"] else ""
    section = row["section"] or "—"
    version = row["version"] or "—"
    copies = row.get("instances", 1)
    count = f" ×{copies}" if copies > 1 else ""
    print(
        f"  {_client_label(row, names):<34} {row['user'] or '—':<10} "
        f"{section:<8} {version:<8}{student}  {tail}{count}"
    )


def _print_report(report: dict) -> None:
    moment = report["checked_at"]
    names = _read_names_cache(report["data"])

    print(f"Данные:  {report['data']}")
    print(
        f"База:    {_human_size(report['size'])}, "
        f"последняя запись {_stamp(report['modified'])} "
        f"({_age_text(moment - report['modified'])} назад)"
    )

    journal = report["journal"]
    locked = bool(report["probe"] and report["probe"]["locked"])
    if not journal["exists"]:
        print("Журнал:  нет")
    elif journal["hot"]:
        print(
            f"Журнал:  ГОРЯЧИЙ ({_human_size(journal['size'])}, "
            f"{_stamp(journal['modified'])}) — запись оборвалась, "
            "её откатит первое же подключение"
        )
    elif locked:
        print(
            f"Журнал:  незавершённой записи ({_human_size(journal['size'])}, "
            f"{_stamp(journal['modified'])}) — её и держит блокировку"
        )
    else:
        print(
            f"Журнал:  остаток прошлой записи ({_human_size(journal['size'])}, "
            f"{_stamp(journal['modified'])}) — не мешает"
        )

    probe = report["probe"]
    if probe is None:
        print("\nБлокировка записи: не проверялась (--no-probe)")
    elif probe["locked"]:
        print(
            f"\nБлокировка записи: ЗАНЯТА "
            f"(ждали {probe['waited']:.1f} с, {probe['error'] or 'database is locked'})"
        )
    else:
        pretty = f" (режим журнала {probe['journal_mode']})" if probe["journal_mode"] else ""
        print(f"\nБлокировка записи: свободна ({probe['waited']:.2f} с){pretty}")

    if "integrity" in report:
        print(f"Целостность: {report['integrity']}")

    gate = report.get("write_lock") or {}
    if not gate.get("enabled"):
        print("\nЗамок записи: недоступен (папка данных не читается)")
    elif not gate.get("locked"):
        print("\nЗамок записи: свободен — запись не занята другой копией")
    else:
        who = gate.get("computer") or "неизвестный ПК"
        if gate.get("user"):
            who += f" / {gate['user']}"
        tail = "НЕ ОТВЕЧАЕТ, будет перехвачен" if gate.get("stale") else "работает"
        line = (
            f"\nЗамок записи: занят {_age_text(gate.get('age') or 0.0)} · "
            f"{who} ({tail})"
        )
        if gate.get("label"):
            line += f"\n  операция: {gate['label'][:100]}"
        print(line)

    writer = report.get("writer") or {}
    if writer.get("error"):
        print(f"\nПисатель очереди: ошибка проверки ({writer['error']})")
    elif not writer.get("computer"):
        print("\nПисатель очереди: не выбран (никто не применяет inbox)")
    else:
        who = writer.get("computer") or "неизвестный ПК"
        if writer.get("user"):
            who += f" / {writer['user']}"
        tail = "НЕ ОТВЕЧАЕТ" if writer.get("stale") else "работает"
        age_text = _age_text(writer.get("age") or 0.0)
        print(f"\nПисатель очереди: {who} ({tail}, heartbeat {age_text})")

    inbox = int(report.get("inbox") or 0)
    if inbox:
        print(f"В inbox ждёт применения: {inbox}")

    print(f"Проверено: {_stamp(moment)}")

    writers = report.get("writers") or []
    if writers:
        print(f"\nЗаявки на запись: {len(writers)}")
        for row in writers:
            if row["stale"]:
                tail = f"НЕ ОТВЕЧАЕТ, {_age_text(row['age'])} назад"
            else:
                tail = f"пишет {_age_text(row['duration'])}"
            if row["label"]:
                tail += f": {row['label'][:90]}"
            print(
                f"  {_client_label(row, names):<34} {row['user'] or '—':<12} "
                f"{row['version'] or '—':<8} {tail}"
            )
        stale_writers = [row for row in writers if row["stale"]]
        if stale_writers:
            print(
                "  Зависшая заявка — самый вероятный держатель блокировки: "
                + ", ".join(
                    _client_label(row, names) for row in stale_writers[:4]
                )
            )
    else:
        print(
            "\nЗаявок на запись нет: копии этой версии сейчас не пишут. "
            "Блокировку может держать старая версия программы или служба сервера."
        )

    clients = report["clients"]
    print(f"\nРаботают сейчас: {len(clients['active'])}")
    for row in clients["active"]:
        tail = f"heartbeat {_age_text(row['age'])} назад"
        started = row.get("started_at") or 0.0
        if started and abs(moment - started) < 7 * 24 * 3600:
            tail += f", запущена {_clock(started)}"
        _print_client(row, names, tail)
    if any(row.get("instances", 1) > 1 for row in clients["active"]):
        print(
            "  ×N — на компьютере несколько запущенных копий. Если окна закрыты,\n"
            "  а строка остаётся свежей, процессы start.exe/python.exe остались:\n"
            "  их нужно завершить, иначе они могут снова занять базу."
        )

    if clients["stale"]:
        print(
            f"\nЗамолчали (нет heartbeat больше {STALE_AFTER_SECONDS} с): "
            f"{len(clients['stale'])}"
        )
        for index, row in enumerate(clients["stale"]):
            tail = f"молчит {_age_text(row['age'])}"
            if locked and index == 0:
                tail += "   <-- вероятный держатель блокировки"
            _print_client(row, names, tail)

    if probe and probe["locked"]:
        print(
            "\nЧто делать (с другого ПК блокировку снять нельзя):\n"
            "  1. Если выше есть зависшая заявка на запись — это и есть держатель:\n"
            "     закройте программу на этом ПК (диспетчер задач → OfflineOGE)\n"
            "     или перезагрузите его.\n"
            "  2. Если заявок нет — смотрите список «Замолчали»: копия, которая\n"
            "     замолчала примерно тогда же, когда встала база, вероятнее всего\n"
            "     держит блокировку. Закройте её или перезагрузите ПК.\n"
            "  3. Сервер с общей папкой:\n"
            "     • Windows: «Управление компьютером» → «Общие папки» → «Открытые\n"
            "       файлы» → database.db → «Закрыть открытый файл»; либо\n"
            "       перезапустить службу «Сервер» (LanmanServer).\n"
            "     • Linux/Samba: «sudo smbstatus --locks», затем\n"
            "       «sudo systemctl restart smbd» (или «sudo kill -9 <pid>»\n"
            "       только для зависшей сессии).\n"
            "  4. Чтобы зависшие сессии отпускали блокировку сами, на Samba:\n"
            "     «deadtime = 10» в [global] файла /etc/samba/smb.conf,\n"
            "     затем «sudo systemctl reload smbd».\n"
            "  5. Сторож (app/core/db_guard.py) процесс не завершает: он пишет\n"
            "     предупреждение в журнал и повторяет мягкое прерывание запроса.\n"
            "     Длительные операции (импорт, массовое сохранение) вмешательство\n"
            "     подавляют."
        )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    args = _parse_args(argv)
    deadline = time.monotonic() + max(0.0, args.watch)

    while True:
        try:
            report = _build_report(args)
        except SystemExit as exc:
            print(str(exc))
            return EXIT_ERROR

        locked = bool(report["probe"] and report["probe"]["locked"])
        if args.json:
            payload = dict(report)
            payload["locked"] = locked
            payload["checked_at_text"] = _stamp(report["checked_at"])
            print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        else:
            _print_report(report)

        if not locked or time.monotonic() >= deadline:
            break
        print(
            f"\n[watch] база занята, повтор через 3 с "
            f"(осталось {max(0.0, deadline - time.monotonic()):.0f} с)"
        )
        time.sleep(3)
        if not args.json:
            print()

    return EXIT_LOCKED if locked else 0


if __name__ == "__main__":
    sys.exit(main())