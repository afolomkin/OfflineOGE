"""Автоматический откат уровней заданий и приоритетов навыков к эталону.

Настройки расписания лежат в таблице ``settings``:

* ``rollback_enabled`` — «1»/«0»: выполнять откат без участия учителя;
* ``rollback_period_days`` — период в днях (по умолчанию 30);
* ``rollback_next_at`` — дата ближайшего автоматического отката;
* ``rollback_last_at`` — дата последнего автоматического отката;
* ``rollback_exempt_tasks`` — JSON-список id заданий, которые не трогать;
* ``rollback_last_report`` — JSON-отчёт последнего отката.

Модуль ничего не знает про Qt: его вызывают главное окно (по таймеру),
страница настроек и раздел администратора «Сброс к эталону».
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.core import db_write, ref_cache, settings_repo
from app.core.action_log import log_action

SETTING_ENABLED = "rollback_enabled"
SETTING_PERIOD = "rollback_period_days"
SETTING_NEXT_AT = "rollback_next_at"
SETTING_LAST_AT = "rollback_last_at"
SETTING_EXEMPT = "rollback_exempt_tasks"
SETTING_REPORT = "rollback_last_report"

DEFAULT_ENABLED = False
DEFAULT_PERIOD_DAYS = 30
MIN_PERIOD_DAYS = 1
MAX_PERIOD_DAYS = 3650
DATE_FORMAT = "%Y-%m-%d"


# ---------------------------------------------------------------- модель
@dataclass
class Config:
    """Текущее расписание автоматического отката."""

    enabled: bool = DEFAULT_ENABLED
    period_days: int = DEFAULT_PERIOD_DAYS
    next_at: str = ""
    last_at: str = ""
    exempt_ids: set[int] = field(default_factory=set)

    def next_date(self) -> date | None:
        return _parse_date(self.next_at)

    def last_date(self) -> date | None:
        return _parse_date(self.last_at)

    def is_due(self, today: date | None = None) -> bool:
        """Пора ли выполнять откат (только при включённом расписании)."""
        if not self.enabled:
            return False
        due = self.next_date()
        if due is None:
            return False
        return due <= (today or date.today())


@dataclass
class Report:
    """Что изменил один автоматический откат."""

    at: str = ""
    period_days: int = DEFAULT_PERIOD_DAYS
    levels_changed: int = 0
    priorities_changed: int = 0
    excluded: int = 0
    tasks: list[dict] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "at": self.at,
            "period_days": self.period_days,
            "levels_changed": self.levels_changed,
            "priorities_changed": self.priorities_changed,
            "excluded": self.excluded,
            "tasks": self.tasks,
            "skills": self.skills,
            "skipped": self.skipped,
        }

    def total_changed(self) -> int:
        return int(self.levels_changed) + int(self.priorities_changed)


# --------------------------------------------------------------- чтение
def _parse_date(value) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], DATE_FORMAT).date()
    except ValueError:
        return None


def _as_bool(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on", "да"}


def clamp_period(value, default: int = DEFAULT_PERIOD_DAYS) -> int:
    """Приводит период к допустимому целому числу дней."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(MIN_PERIOD_DAYS, min(MAX_PERIOD_DAYS, number))


def _parse_ids(raw) -> set[int]:
    text = str(raw or "").strip()
    if not text:
        return set()
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return set()
    result: set[int] = set()
    if isinstance(data, dict):
        data = data.get("ids") or []
    if not isinstance(data, list):
        return set()
    for value in data:
        try:
            result.add(int(value))
        except (TypeError, ValueError):
            continue
    return result


def load_config(base_path: str = "") -> Config:
    """Читает расписание из ``settings``; ошибки не должны ломать запуск."""
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return Config()
    raw = settings_repo.get_settings(
        base_path,
        (
            SETTING_ENABLED,
            SETTING_PERIOD,
            SETTING_NEXT_AT,
            SETTING_LAST_AT,
            SETTING_EXEMPT,
        ),
    )
    return Config(
        enabled=_as_bool(raw.get(SETTING_ENABLED)),
        period_days=clamp_period(raw.get(SETTING_PERIOD)),
        next_at=str(raw.get(SETTING_NEXT_AT) or "").strip()[:10],
        last_at=str(raw.get(SETTING_LAST_AT) or "").strip()[:10],
        exempt_ids=_parse_ids(raw.get(SETTING_EXEMPT)),
    )


def planned_next_at(
    old: Config, enabled: bool, period_days: int, today: date | None = None
) -> str:
    """Дата следующего отката для новых значений расписания.

    Включение начинает отсчёт с сегодняшнего дня, смена периода сохраняет
    ритм от прошлого отката. Выключение оставляет дату как справочную.
    """
    moment = today or date.today()
    period = clamp_period(period_days, old.period_days)
    if not enabled:
        return old.next_at
    if not old.enabled or not old.next_at:
        # Первое включение начинает отсчёт с сегодняшнего дня: старый
        # последний откат не должен срабатывать сразу после сохранения.
        return (moment + timedelta(days=period)).isoformat()
    if period != old.period_days:
        anchor = _parse_date(old.last_at) or moment
        candidate = anchor + timedelta(days=period)
        return max(moment, candidate).isoformat()
    return old.next_at


def save_config(
    base_path: str = "",
    *,
    enabled: bool,
    period_days: int,
    today: date | None = None,
) -> Config:
    """Сохраняет расписание (его же пишет страница настроек)."""
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return Config()
    old = load_config(base_path)
    period = clamp_period(period_days, old.period_days)
    next_at = planned_next_at(old, bool(enabled), period, today=today)
    settings_repo.set_settings(
        base_path,
        {
            SETTING_ENABLED: "1" if enabled else "0",
            SETTING_PERIOD: str(period),
            SETTING_NEXT_AT: next_at,
        },
    )
    if (old.enabled, old.period_days) != (bool(enabled), period):
        log_action(
            "Автооткат уровней: "
            f"{'включён' if enabled else 'выключен'}, период {period} дн., "
            f"следующий {next_at or '—'}"
        )
    return load_config(base_path)


def skip_next(base_path: str = "", *, today: date | None = None) -> str:
    """Откладывает автоматический откат до следующего срока.

    Возвращает новую дату. Уже пропущенный срок тоже сдвигается: нажатие
    «отказаться» не должно привести к откату на следующем запуске.
    """
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return ""
    config = load_config(base_path)
    moment = today or date.today()
    anchor = config.next_date() or moment
    if anchor < moment:
        anchor = moment
    next_at = anchor + timedelta(days=config.period_days)
    settings_repo.set_settings(base_path, {SETTING_NEXT_AT: next_at.isoformat()})
    log_action(f"Автооткат уровней отложен до {next_at.isoformat()}")
    return next_at.isoformat()


# ------------------------------------------------------- исключения задач
def exempt_ids(base_path: str = "") -> set[int]:
    """id заданий, которые автоматический откат не трогает."""
    return load_config(base_path).exempt_ids


def save_exempt_ids(base_path: str, ids) -> set[int]:
    """Записывает список исключённых заданий."""
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return set()
    clean: set[int] = set()
    for value in ids or ():
        try:
            clean.add(int(value))
        except (TypeError, ValueError):
            continue
    settings_repo.set_settings(
        base_path,
        {SETTING_EXEMPT: json.dumps(sorted(clean), ensure_ascii=False)},
    )
    return clean


def set_task_exempt(base_path: str, task_id, exempt: bool) -> set[int]:
    """Добавляет или убирает одно задание из исключений."""
    try:
        number = int(task_id)
    except (TypeError, ValueError):
        return exempt_ids(base_path)
    current = exempt_ids(base_path)
    if exempt:
        current.add(number)
    else:
        current.discard(number)
    return save_exempt_ids(base_path, current)


# --------------------------------------------------------------- запись
def _ensure_reference_priority(conn) -> bool:
    """Готовит ``skills.reference_priority``; ``False`` — таблицы нет."""
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='skills'"
        ).fetchone()
    except Exception:
        return False
    if not exists:
        return False
    columns = {
        str(row[1]) for row in conn.execute("PRAGMA table_info(skills)").fetchall()
    }
    if "reference_priority" not in columns:
        conn.execute(
            "ALTER TABLE skills ADD COLUMN reference_priority TEXT"
            " NOT NULL DEFAULT 'средний'"
        )
        conn.execute(
            "UPDATE skills SET reference_priority = COALESCE(priority, 'средний')"
        )
    return True


def count_priority_deviations(base_path: str = "") -> int:
    """Сколько навыков отличаются текущим приоритетом от эталонного."""
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return 0
    db_file = settings_repo.get_database_path(base_path)
    if not os.path.exists(db_file):
        return 0
    try:
        from app.core.db_pool import read_connection

        with read_connection(db_file) as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='skills'"
            ).fetchone()
            if not exists:
                return 0
            columns = {
                str(row[1])
                for row in conn.execute("PRAGMA table_info(skills)").fetchall()
            }
            if "reference_priority" not in columns:
                return 0
            row = conn.execute(
                "SELECT COUNT(*) FROM skills "
                "WHERE COALESCE(priority, 'средний') "
                "!= COALESCE(reference_priority, priority, 'средний')"
            ).fetchone()
            return int(row[0]) if row else 0
    except Exception:
        return 0


def reset_all_priorities(base_path: str = "") -> int:
    """Возвращает все текущие приоритеты навыков к эталонным."""
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return 0
    db_file = settings_repo.get_database_path(base_path)
    changed = 0
    with db_write.transaction(db_file) as conn:
        if _ensure_reference_priority(conn):
            cursor = conn.execute(
                "UPDATE skills SET priority = reference_priority "
                "WHERE COALESCE(priority, 'средний') "
                "!= COALESCE(reference_priority, priority, 'средний')"
            )
            changed = int(cursor.rowcount or 0)
    if changed:
        ref_cache.invalidate(db_file)
    return changed


def run_rollback(
    base_path: str = "",
    *,
    excluded_ids=None,
    now: datetime | None = None,
) -> Report:
    """Один откат: уровни неисключённых заданий и приоритеты навыков."""
    base_path = settings_repo._resolve_base_path(base_path)
    config = load_config(base_path)
    moment = now or datetime.now()
    report = Report(
        at=moment.isoformat(timespec="seconds"),
        period_days=config.period_days,
        excluded=len(config.exempt_ids if excluded_ids is None else excluded_ids),
    )
    if not base_path:
        return report
    excluded = set(config.exempt_ids if excluded_ids is None else excluded_ids)
    db_file = settings_repo.get_database_path(base_path)

    with db_write.transaction(db_file) as conn:
        try:
            rows = conn.execute(
                "SELECT id, image_path, level, reference_level FROM tasks "
                "WHERE level != reference_level"
            ).fetchall()
        except Exception:
            rows = []
        for task_id, image_path, level, reference in rows:
            try:
                number = int(task_id)
            except (TypeError, ValueError):
                continue
            item = {
                "id": number,
                "path": str(image_path or ""),
                "level": int(level),
                "reference": int(reference),
            }
            if number in excluded:
                report.skipped.append(item)
                continue
            conn.execute(
                "UPDATE tasks SET level = ? WHERE id = ?",
                (int(reference), number),
            )
            report.tasks.append(item)

        if _ensure_reference_priority(conn):
            try:
                rows = conn.execute(
                    "SELECT skill_id, skill_name, "
                    "COALESCE(priority, 'средний'), "
                    "COALESCE(reference_priority, priority, 'средний') "
                    "FROM skills "
                    "WHERE COALESCE(priority, 'средний') "
                    "!= COALESCE(reference_priority, priority, 'средний')"
                ).fetchall()
            except Exception:
                rows = []
            for skill_id, skill_name, priority, reference in rows:
                conn.execute(
                    "UPDATE skills SET priority = ? WHERE skill_id = ?",
                    (str(reference or "средний"), skill_id),
                )
                report.skills.append(
                    {
                        "id": str(skill_id),
                        "name": str(skill_name or ""),
                        "priority": str(priority or ""),
                        "reference": str(reference or ""),
                    }
                )

    report.levels_changed = len(report.tasks)
    report.priorities_changed = len(report.skills)

    today = moment.date()
    next_at = today + timedelta(days=config.period_days)
    settings_repo.set_settings(
        base_path,
        {
            SETTING_LAST_AT: today.isoformat(),
            SETTING_NEXT_AT: next_at.isoformat(),
            SETTING_REPORT: json.dumps(report.as_dict(), ensure_ascii=False),
        },
    )
    ref_cache.invalidate(db_file)
    log_action(
        "Автооткат уровней: "
        f"уровней {report.levels_changed}, "
        f"приоритетов {report.priorities_changed}, "
        f"исключено заданий {report.excluded}; "
        f"следующий {next_at.isoformat()}"
    )
    return report


def run_if_due(base_path: str = "", *, now: datetime | None = None) -> Report | None:
    """Выполняет откат, если включённое расписание уже наступило."""
    moment = now or datetime.now()
    config = load_config(base_path)
    if not config.is_due(moment.date()):
        return None
    return run_rollback(base_path, now=moment)


# --------------------------------------------------------------- отчёты
def last_report(base_path: str = "") -> dict | None:
    """JSON последнего автоматического отката (``None`` — откатов не было)."""
    base_path = settings_repo._resolve_base_path(base_path)
    if not base_path:
        return None
    raw = settings_repo.get_setting(base_path, SETTING_REPORT, "")
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def report_text(data: dict | None) -> str:
    """Человекочитаемый отчёт для окна администратора."""
    if not data:
        return "Автоматических откатов ещё не было."
    at = str(data.get("at") or "—").replace("T", " ")[:16]
    period = data.get("period_days") or DEFAULT_PERIOD_DAYS
    levels = int(data.get("levels_changed") or 0)
    priorities = int(data.get("priorities_changed") or 0)
    excluded = int(data.get("excluded") or 0)
    lines = [
        f"Автоматический откат: {at}",
        f"Период: {period} дн.",
        f"Уровней возвращено к эталону: {levels}",
        f"Приоритетов возвращено к эталону: {priorities}",
        f"Исключено заданий: {excluded}",
    ]
    tasks = data.get("tasks") or []
    if tasks:
        lines.append("")
        lines.append("Задания:")
        for item in tasks[:200]:
            lines.append(
                f"  {item.get('path', '')}: "
                f"{item.get('level', '—')} → {item.get('reference', '—')}"
            )
        if len(tasks) > 200:
            lines.append(f"  … и ещё {len(tasks) - 200}")
    skills = data.get("skills") or []
    if skills:
        lines.append("")
        lines.append("Приоритеты микронавыков:")
        for item in skills[:200]:
            lines.append(
                f"  {item.get('name', '')}: "
                f"{item.get('priority', '—')} → {item.get('reference', '—')}"
            )
        if len(skills) > 200:
            lines.append(f"  … и ещё {len(skills) - 200}")
    skipped = data.get("skipped") or []
    if skipped:
        lines.append("")
        lines.append("Не тронуто (исключены из автоотката):")
        for item in skipped[:200]:
            lines.append(
                f"  {item.get('path', '')}: "
                f"{item.get('level', '—')} (эталон {item.get('reference', '—')})"
            )
        if len(skipped) > 200:
            lines.append(f"  … и ещё {len(skipped) - 200}")
    return "\n".join(lines)


__all__ = [
    "Config",
    "Report",
    "SETTING_ENABLED",
    "SETTING_PERIOD",
    "SETTING_NEXT_AT",
    "SETTING_LAST_AT",
    "SETTING_EXEMPT",
    "SETTING_REPORT",
    "DEFAULT_ENABLED",
    "DEFAULT_PERIOD_DAYS",
    "MIN_PERIOD_DAYS",
    "MAX_PERIOD_DAYS",
    "clamp_period",
    "count_priority_deviations",
    "exempt_ids",
    "last_report",
    "load_config",
    "planned_next_at",
    "report_text",
    "reset_all_priorities",
    "run_if_due",
    "run_rollback",
    "save_config",
    "save_exempt_ids",
    "set_task_exempt",
    "skip_next",
]
