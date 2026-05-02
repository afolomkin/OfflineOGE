"""CLI-скрипт ручной миграции старых текстовых файлов рабочего каталога в ``database.db``.

Заменяет:

* ``settings.txt``         → таблица ``settings`` (ключи ``graph_start_date``, ``graph_end_date``)
* ``internet.txt``         → таблица ``settings`` (ключ ``internet_control``)
* ``teoriya/perm.txt``     → таблица ``settings`` (ключ ``theory_perm_level``)
* ``log.txt``              → таблица ``app_log``
* ``oshibki.txt``          → таблица ``task_mistakes``

Скрипт самостоятельный — ничего не импортирует из ``app/``.
``set.txt`` и сами исходные .txt файлы НЕ удаляются.

Использование::

    python .any_files/add_scripts/migrate_txt_to_db.py
        # автоопределение: рабочий каталог берётся из set.txt в корне проекта

    python .any_files/add_scripts/migrate_txt_to_db.py --base PATH
        # явный путь к рабочему каталогу с .txt и database.db

    python .any_files/add_scripts/migrate_txt_to_db.py --dry-run
        # ничего не пишет, только показывает, что было бы перенесено

    python .any_files/add_scripts/migrate_txt_to_db.py --reset-logs
        # ОПАСНО: очистить app_log и task_mistakes перед миграцией
        # (используется только при повторной заливке на тестовой базе)

По умолчанию идемпотентно:
* ``settings`` дополняется только теми ключами, которых в ней ещё нет
  (``INSERT OR IGNORE``).
* ``app_log`` и ``task_mistakes`` импортируются только если они пусты,
  чтобы повторный прогон не дублировал журнал. С флагом ``--reset-logs``
  таблицы предварительно очищаются.
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SET_TXT = REPO_ROOT / "set.txt"


SETTINGS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
)
"""

APP_LOG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS app_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    action        TEXT NOT NULL,
    computer_name TEXT,
    hostname      TEXT,
    ip_address    TEXT,
    username      TEXT
)
"""

TASK_MISTAKES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS task_mistakes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    task_path  TEXT NOT NULL
)
"""


LOG_LINE_RE = re.compile(
    r"^(?P<ts>[^:]+:[^:]+:[^:]+):\s*"
    r"Действие\s*[—-]\s*(?P<action>.*?),\s*"
    r"Имя компьютера\s*[—-]\s*(?P<computer>.*?),\s*"
    r"Сетевое имя\s*[—-]\s*(?P<hostname>.*?),\s*"
    r"IP-адрес\s*[—-]\s*(?P<ip>.*?),\s*"
    r"Учетная запись\s*[—-]\s*(?P<user>.*?)\s*$"
)


def resolve_base_path(cli_value: str | None) -> Path:
    """Определяет путь к рабочему каталогу с .txt-файлами и ``database.db``."""
    if cli_value:
        return Path(cli_value).expanduser().resolve()
    if DEFAULT_SET_TXT.exists():
        text = DEFAULT_SET_TXT.read_text(encoding="utf-8").strip()
        if text:
            base = Path(text)
            if not base.is_absolute():
                base = REPO_ROOT / text
            return base.resolve()
    raise SystemExit(
        "Не удалось определить рабочий каталог: укажите --base PATH или создайте "
        f"set.txt в {REPO_ROOT}"
    )


def connect(db_path: Path) -> sqlite3.Connection:
    """Открывает подключение к SQLite, создавая нужные таблицы."""
    conn = sqlite3.connect(str(db_path))
    conn.execute(SETTINGS_TABLE_SQL)
    conn.execute(APP_LOG_TABLE_SQL)
    conn.execute(TASK_MISTAKES_TABLE_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_task_mistakes_task_path "
        "ON task_mistakes(task_path)"
    )
    conn.commit()
    return conn


def migrate_settings(
    conn: sqlite3.Connection,
    base: Path,
    dry_run: bool,
) -> dict:
    """Переносит settings.txt / internet.txt / perm.txt в таблицу settings."""
    pairs: list[tuple[str, str]] = []

    settings_path = base / "settings.txt"
    if settings_path.is_file():
        try:
            content = settings_path.read_text(encoding="utf-8").strip()
        except UnicodeDecodeError:
            content = settings_path.read_text(encoding="cp1251").strip()
        tokens = content.split()
        if len(tokens) >= 2:
            pairs.append(("graph_start_date", tokens[0]))
            pairs.append(("graph_end_date", tokens[1]))

    internet_path = base / "internet.txt"
    if internet_path.is_file():
        try:
            value = internet_path.read_text(encoding="utf-8").strip()
        except UnicodeDecodeError:
            value = internet_path.read_text(encoding="cp1251").strip()
        if value in ("0", "1"):
            pairs.append(("internet_control", value))

    perm_path = base / "teoriya" / "perm.txt"
    if perm_path.is_file():
        try:
            value = perm_path.read_text(encoding="utf-8").strip()
        except UnicodeDecodeError:
            value = perm_path.read_text(encoding="cp1251").strip()
        try:
            int(value)
        except (TypeError, ValueError):
            value = None
        if value is not None:
            pairs.append(("theory_perm_level", value))

    inserted = 0
    skipped = 0
    for key, value in pairs:
        existing = conn.execute(
            "SELECT 1 FROM settings WHERE key = ?", (key,)
        ).fetchone()
        if existing:
            skipped += 1
            continue
        if not dry_run:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)", (key, value)
            )
        inserted += 1

    if not dry_run:
        conn.commit()
    return {"candidates": pairs, "inserted": inserted, "skipped": skipped}


def _decode_russian(raw: bytes) -> str:
    """Декодирует bytes, пытаясь подобрать кодировку (utf-8/cp1251)."""
    for encoding in ("utf-8", "cp1251"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1251", errors="replace")


def _read_log_lines(path: Path) -> list[str]:
    """Читает log.txt в его реальной кодировке (utf-8 → cp1251 fallback)."""
    return _decode_russian(path.read_bytes()).splitlines()


def _parse_log_line(line: str) -> dict | None:
    """Парсит одну строку log.txt. Возвращает None, если строка не распознана."""
    match = LOG_LINE_RE.match(line.strip())
    if not match:
        return None
    ts = match.group("ts").strip()
    try:
        parsed_ts = datetime.fromisoformat(ts).isoformat(timespec="seconds")
    except ValueError:
        try:
            parsed_ts = datetime.strptime(ts.split(".")[0], "%Y-%m-%d %H:%M:%S")
            parsed_ts = parsed_ts.isoformat(timespec="seconds")
        except ValueError:
            parsed_ts = ts
    return {
        "created_at": parsed_ts,
        "action": match.group("action").strip(),
        "computer_name": match.group("computer").strip(),
        "hostname": match.group("hostname").strip(),
        "ip_address": match.group("ip").strip(),
        "username": match.group("user").strip(),
    }


def migrate_log(
    conn: sqlite3.Connection,
    base: Path,
    dry_run: bool,
    reset: bool,
) -> dict:
    """Переносит log.txt в таблицу app_log."""
    log_path = base / "log.txt"
    if not log_path.is_file():
        return {"present": False, "inserted": 0, "skipped": 0}

    if reset and not dry_run:
        conn.execute("DELETE FROM app_log")
        conn.commit()

    existing = conn.execute("SELECT COUNT(*) FROM app_log").fetchone()[0]
    if existing > 0 and not reset:
        return {"present": True, "inserted": 0, "skipped": existing,
                "reason": "app_log не пустая — пропуск (используйте --reset-logs)"}

    inserted = 0
    skipped = 0
    rows: list[tuple] = []
    for raw_line in _read_log_lines(log_path):
        if not raw_line.strip():
            continue
        parsed = _parse_log_line(raw_line)
        if parsed is None:
            skipped += 1
            continue
        rows.append((
            parsed["created_at"],
            parsed["action"],
            parsed["computer_name"],
            parsed["hostname"],
            parsed["ip_address"],
            parsed["username"],
        ))
        inserted += 1

    if not dry_run and rows:
        conn.executemany(
            "INSERT INTO app_log "
            "(created_at, action, computer_name, hostname, ip_address, username) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
    return {"present": True, "inserted": inserted, "skipped": skipped}


def migrate_mistakes(
    conn: sqlite3.Connection,
    base: Path,
    dry_run: bool,
    reset: bool,
) -> dict:
    """Переносит oshibki.txt в таблицу task_mistakes."""
    osh_path = base / "oshibki.txt"
    if not osh_path.is_file():
        return {"present": False, "inserted": 0, "skipped": 0}

    if reset and not dry_run:
        conn.execute("DELETE FROM task_mistakes")
        conn.commit()

    existing = conn.execute("SELECT COUNT(*) FROM task_mistakes").fetchone()[0]
    if existing > 0 and not reset:
        return {"present": True, "inserted": 0, "skipped": existing,
                "reason": "task_mistakes не пустая — пропуск (используйте --reset-logs)"}

    raw = osh_path.read_bytes()
    text = ""
    for encoding in ("cp1251", "utf-8", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        text = raw.decode("utf-8", errors="replace")

    tokens = [tok.strip() for tok in text.split() if tok.strip()]
    now = datetime.now().isoformat(timespec="seconds")

    if not dry_run and tokens:
        conn.executemany(
            "INSERT INTO task_mistakes (created_at, task_path) VALUES (?, ?)",
            [(now, tok) for tok in tokens],
        )
        conn.commit()
    return {"present": True, "inserted": len(tokens), "skipped": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        help="Путь к рабочему каталогу с .txt и database.db. По умолчанию читается из set.txt.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Ничего не записывать, только показать план.",
    )
    parser.add_argument(
        "--reset-logs",
        action="store_true",
        help="Очистить app_log и task_mistakes перед импортом (для повторной заливки).",
    )
    args = parser.parse_args(argv)

    base = resolve_base_path(args.base)
    db_path = base / "database.db"
    if not db_path.exists() and not args.dry_run:
        print(f"[init] database.db не найдена, создаю пустую в {db_path}")
    print(f"[base] {base}")
    print(f"[db]   {db_path}")
    if args.dry_run:
        print("[mode] dry-run (запись отключена)")

    conn = connect(db_path)
    try:
        s = migrate_settings(conn, base, args.dry_run)
        l = migrate_log(conn, base, args.dry_run, args.reset_logs)
        m = migrate_mistakes(conn, base, args.dry_run, args.reset_logs)
    finally:
        conn.close()

    print()
    print("=== settings ===")
    if s["candidates"]:
        for k, v in s["candidates"]:
            print(f"  {k} = {v!r}")
    else:
        print("  (нечего переносить)")
    print(f"  итог: вставлено {s['inserted']}, пропущено уже существующих {s['skipped']}")

    print()
    print("=== app_log ===")
    if not l.get("present"):
        print("  log.txt отсутствует")
    else:
        print(f"  итог: распознано {l['inserted']}, нераспознано/пропущено {l['skipped']}")
        if l.get("reason"):
            print(f"  {l['reason']}")

    print()
    print("=== task_mistakes ===")
    if not m.get("present"):
        print("  oshibki.txt отсутствует")
    else:
        print(f"  итог: вставлено {m['inserted']}, пропущено {m['skipped']}")
        if m.get("reason"):
            print(f"  {m['reason']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
