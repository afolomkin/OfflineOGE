"""Хранилище ключ-значение настроек в таблице ``settings`` базы ``database.db``.

Заменяет собой текстовые файлы ``settings.txt``, ``internet.txt`` и
``teoriya/perm.txt`` — все их значения переезжают в одну таблицу
вида ``(key TEXT PRIMARY KEY, value TEXT)``. Функции снизу — тонкие
обёртки над SQLite, которые умеют только читать/писать. Если таблицы
ещё нет, она создаётся при первом обращении (``CREATE TABLE IF NOT
EXISTS``) — это совместимо с текущим поведением админ-панели, которая
сама создаёт ту же таблицу для ``organization_name``.

Ключи, которые сейчас использует приложение::

    graph_start_date    "YYYY-MM-DD"   — нижняя граница интервала графиков
    graph_end_date      "YYYY-MM-DD"   — верхняя граница интервала графиков
    internet_control    "0" / "1"      — флаг блокировки интернета
    theory_perm_level   "-1" / "0" / "1" / "2" — уровень доступа к теории
    organization_name   произвольный текст (создаётся в админ-панели)
    oge_name            устаревший ключ названия (читается для совместимости)
    subject_name        название предмета: «Информатике», «Физике»
    task_count          1..100 — количество вопросов в варианте
    admin_password      пароль для входа в режимы администратора (по умолчанию oCG9NA)

Скрипт первичной миграции из старых .txt лежит в
``.any_files/add_scripts/migrate_txt_to_db.py``.
"""

from __future__ import annotations

import os
import sqlite3

from app.core.db_pool import SCREEN_TIMEOUT, close_connection, get_connection


SETTINGS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
)
"""


def get_database_path(base_path: str) -> str:
    """Возвращает путь к ``database.db`` в каталоге ``base_path``."""
    return os.path.join(base_path, "database.db")


def ensure_settings_table(db_path: str) -> None:
    """Создаёт таблицу ``settings``, если её ещё нет."""
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        conn.execute(SETTINGS_TABLE_SQL)
        conn.commit()
    finally:
        conn.close()


def get_settings(base_path: str, keys) -> dict[str, str]:
    """Читает несколько ключей ``settings`` одним запросом.

    На сетевой папке каждый отдельный ``sqlite3.connect`` заметно дороже
    самого SELECT, поэтому пакетное чтение ускоряет старт приложения.
    Возвращает только найденные непустые значения.
    """
    db_path = get_database_path(base_path)
    if not os.path.exists(db_path):
        return {}
    key_list = [str(key) for key in keys]
    if not key_list:
        return {}
    try:
        conn = sqlite3.connect(db_path, timeout=15)
        try:
            placeholders = ",".join("?" for _ in key_list)
            rows = conn.execute(
                f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
                key_list,
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    return {str(key): str(value) for key, value in rows if value is not None}


#: Снимок таблицы ``settings`` на время старта. Приложение читает десятки
#: ключей до показа окна; на сетевой папке каждый отдельный ``SELECT``
#: открывает новое соединение с базой и заметно замедляет запуск.
#: Кэш живёт только между :func:`preload_settings` и
#: :func:`clear_preloaded_settings`.
_preloaded_base: str | None = None
_preloaded_values: dict[str, str] = {}


def _cache_key(base_path: str) -> str:
    return os.path.normcase(os.path.abspath(base_path)) if base_path else ""


def preload_settings(base_path: str = "") -> int:
    """Читает всю таблицу ``settings`` одним запросом и включает кэш.

    Возвращает число загруженных ключей. При ошибке база просто читается
    обычным способом — кэш не включается.
    """
    global _preloaded_base, _preloaded_values
    clear_preloaded_settings()
    path = _resolve_base_path(base_path)
    if not path:
        return 0
    db_path = get_database_path(path)
    if not os.path.exists(db_path):
        return 0
    try:
        conn = sqlite3.connect(db_path, timeout=15)
        try:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return 0
    _preloaded_values = {
        str(key): str(value) for key, value in rows if value is not None
    }
    _preloaded_base = _cache_key(path)
    return len(_preloaded_values)


def clear_preloaded_settings() -> None:
    """Выключает кэш: дальнейшие чтения идут в базу."""
    global _preloaded_base, _preloaded_values
    _preloaded_base = None
    _preloaded_values = {}


def _cached_value(base_path: str, key: str) -> tuple[bool, str | None]:
    """Значение из активного кэша: ``(найден_кэш, значение)``."""
    if _preloaded_base is None:
        return False, None
    if _cache_key(base_path) != _preloaded_base:
        return False, None
    return True, _preloaded_values.get(key)


def get_setting(base_path: str, key: str, default: str | None = None) -> str | None:
    """Читает значение ключа ``key`` из таблицы ``settings``.

    Возвращает строку, либо ``default`` если ключа в таблице нет
    или таблица отсутствует. Любые ошибки SQLite превращаются в ``default``,
    чтобы сбой БД не валил приложение целиком.
    """
    from_cache, value = _cached_value(base_path, key)
    if from_cache:
        return default if value is None else value
    db_path = get_database_path(base_path)
    if not os.path.exists(db_path):
        return default
    try:
        # Соединение из пула: одно открытие файла на десяток настроек
        # вместо отдельного подключения к сетевой базе на каждый ключ.
        conn = get_connection(db_path, timeout=SCREEN_TIMEOUT)
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
    except sqlite3.Error:
        close_connection(db_path)
        return default
    if row is None:
        return default
    value = row[0]
    return default if value is None else str(value)


def set_settings(base_path: str, values: dict[str, str]) -> None:
    """Записывает набор ключей одной транзакцией.

    На сетевой папке отдельное соединение и commit на каждый ключ дороже
    самого INSERT: форма настроек пишет по 4-5 значений подряд, а пороги
    оценок — четыре. Одна схема, один ``executemany``, один commit.
    """
    if not values:
        return
    db_path = get_database_path(base_path)
    # Схему создаём в том же соединении: отдельный connect под это — ровно
    # та переплата, ради которой функция и заведена.
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        conn.execute(SETTINGS_TABLE_SQL)
        conn.executemany(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            [(str(key), "" if value is None else str(value)) for key, value in values.items()],
        )
        conn.commit()
    finally:
        conn.close()
    # Во время старта кэш обязан видеть только что записанные значения.
    if _preloaded_base is not None and _cache_key(base_path) == _preloaded_base:
        for key, value in values.items():
            _preloaded_values[str(key)] = "" if value is None else str(value)
    # Профиль предмета собирается из настроек — его кэш тоже устарел.
    try:
        from app.core.subject_profile import invalidate_profile_cache

        invalidate_profile_cache(base_path)
    except Exception:
        pass


def set_setting(base_path: str, key: str, value) -> None:
    """Записывает (или перезаписывает) значение ``key`` в таблице ``settings``."""
    set_settings(base_path, {key: value})


def get_int_setting(base_path: str, key: str, default: int) -> int:
    """Читает значение ключа как ``int``; при ошибке возвращает ``default``."""
    raw = get_setting(base_path, key, None)
    if raw is None:
        return default
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default


DEFAULT_SUBJECT_NAME = "Информатике"
DEFAULT_TASK_COUNT = 10
MIN_TASK_COUNT = 1
MAX_TASK_COUNT = 100

DEFAULT_ADMIN_PASSWORD = "oCG9NA"
MIN_ADMIN_PASSWORD_LENGTH = 4


def _resolve_base_path(base_path: str = "") -> str:
    if base_path:
        return base_path
    try:
        from app import _state
        return getattr(_state, "filepath", "") or ""
    except Exception:
        return ""


def get_subject_name(base_path: str = "") -> str:
    """Возвращает название предмета в форме «Информатике», «Физике».

    Основной ключ — ``subject_name``. Для совместимости читается и старый
    ключ ``oge_name``: если в нём записано «ОГЭ по физике», префикс
    отбрасывается и остаётся «физике».
    """
    base_path = _resolve_base_path(base_path)
    raw = get_setting(base_path, "subject_name", None)
    if raw is None:
        raw = get_setting(base_path, "oge_name", None)
        if raw:
            text = str(raw).strip()
            for prefix in ("ОГЭ по ", "ОГЭ "):
                if text.lower().startswith(prefix.lower()):
                    text = text[len(prefix):].strip()
                    break
            if text.lower() == "огэ":
                text = ""
            raw = text
    value = str(raw or "").strip()
    return value or DEFAULT_SUBJECT_NAME


def set_subject_name(base_path: str, name) -> None:
    """Сохраняет название предмета (например, «Информатике»)."""
    set_setting(base_path, "subject_name", str(name or "").strip())


def get_oge_title(base_path: str = "") -> str:
    """Готовый заголовок для интерфейса: «ОГЭ по Информатике»."""
    return f"ОГЭ по {get_subject_name(base_path)}"


def get_task_count(base_path: str = "") -> int:
    """Возвращает количество вопросов в варианте (1..100).

    Значение читается из ``settings.task_count``; при отсутствии ключа
    или некорректном значении возвращается ``DEFAULT_TASK_COUNT``.
    """
    base_path = _resolve_base_path(base_path)
    value = get_int_setting(base_path, "task_count", DEFAULT_TASK_COUNT)
    return max(MIN_TASK_COUNT, min(MAX_TASK_COUNT, int(value)))


def set_task_count(base_path: str, count) -> None:
    """Сохраняет количество вопросов в варианте (1..100)."""
    try:
        value = int(count)
    except (TypeError, ValueError):
        raise ValueError("Количество вопросов должно быть целым числом")
    if not (MIN_TASK_COUNT <= value <= MAX_TASK_COUNT):
        raise ValueError(
            f"Количество вопросов должно быть от {MIN_TASK_COUNT} до {MAX_TASK_COUNT}"
        )
    set_setting(base_path, "task_count", value)


def get_admin_password(base_path: str = "") -> str:
    """Возвращает пароль администратора из ``settings.admin_password``.

    Если ключа ещё нет (или он пустой), в базу записывается пароль по
    умолчанию ``oCG9NA``. Это делает миграцию автоматической: старые базы
    продолжают открываться тем же паролем, а новый ключ появляется сразу.
    """
    base_path = _resolve_base_path(base_path)
    raw = get_setting(base_path, "admin_password", None)
    value = str(raw).strip() if raw is not None else ""
    if not value:
        value = DEFAULT_ADMIN_PASSWORD
        if base_path:
            try:
                set_setting(base_path, "admin_password", value)
            except Exception:
                pass
    return value


def set_admin_password(base_path: str, password) -> None:
    """Сохраняет пароль администратора в таблицу ``settings``."""
    value = str(password).strip()
    if not value:
        raise ValueError("Пароль не может быть пустым")
    if len(value) < MIN_ADMIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Пароль должен содержать не менее {MIN_ADMIN_PASSWORD_LENGTH} символов"
        )
    set_setting(base_path, "admin_password", value)


def get_date_range(base_path: str, default_start: str, default_end: str) -> tuple[str, str]:
    """Возвращает пару (graph_start_date, graph_end_date) из таблицы ``settings``.

    Если хотя бы один ключ отсутствует, на его место подставляется
    соответствующий default. Формат значений — ``"YYYY-MM-DD"``.
    """
    start = get_setting(base_path, "graph_start_date", default_start) or default_start
    end = get_setting(base_path, "graph_end_date", default_end) or default_end
    return start, end


def set_date_range(base_path: str, start_date, end_date) -> None:
    """Записывает интервал дат графиков в таблицу ``settings``."""
    set_settings(
        base_path,
        {"graph_start_date": start_date, "graph_end_date": end_date},
    )


def get_current_academic_year(base_path: str) -> str:
    """Текущий учебный год (например, '2025-2026')."""
    return get_setting(base_path, "current_academic_year", "")


def set_current_academic_year(base_path: str, year: str) -> None:
    """Сохраняет текущий учебный год."""
    set_setting(base_path, "current_academic_year", year)


def academic_year_to_date_range(year: str) -> tuple[str, str]:
    """Преобразует учебный год в диапазон дат.

    ``'2026-2027'`` → ``('2026-09-01', '2027-08-31')``.
    """
    start_year = int(year.split("-")[0])
    return f"{start_year}-09-01", f"{start_year + 1}-08-31"


def format_academic_year_dates(year: str) -> str:
    """Возвращает строку с датами для отображения в UI.

    ``'2026-2027'`` → ``'с 01.09.2026 по 31.08.2027'``.
    """
    start, end = academic_year_to_date_range(year)
    from datetime import datetime
    s = datetime.strptime(start, "%Y-%m-%d").strftime("%d.%m.%Y")
    e = datetime.strptime(end, "%Y-%m-%d").strftime("%d.%m.%Y")
    return f"с {s} по {e}"


def get_current_school(base_path: str) -> str:
    """Название текущей школы."""
    return get_setting(base_path, "current_school", "")


def set_current_school(base_path: str, school: str) -> None:
    """Сохраняет название школы."""
    set_setting(base_path, "current_school", school)


DEFAULT_GRADE_THRESHOLDS: dict[str, int] = {
    "grade_2_min": 0,
    "grade_3_min": 4,
    "grade_4_min": 6,
    "grade_5_min": 9,
}


def get_grade_thresholds(base_path: str = "") -> dict[str, int]:
    """Возвращает минимальные пороги первичных баллов для оценок 2, 3, 4, 5.

    По умолчанию для ОГЭ: 2 -> 0, 3 -> 4, 4 -> 6, 5 -> 9.
    """
    if not base_path:
        try:
            from app import _state
            base_path = getattr(_state, "filepath", "")
        except Exception:
            base_path = ""
    return {
        "grade_2_min": get_int_setting(base_path, "grade_2_min", DEFAULT_GRADE_THRESHOLDS["grade_2_min"]),
        "grade_3_min": get_int_setting(base_path, "grade_3_min", DEFAULT_GRADE_THRESHOLDS["grade_3_min"]),
        "grade_4_min": get_int_setting(base_path, "grade_4_min", DEFAULT_GRADE_THRESHOLDS["grade_4_min"]),
        "grade_5_min": get_int_setting(base_path, "grade_5_min", DEFAULT_GRADE_THRESHOLDS["grade_5_min"]),
    }


def set_grade_thresholds(
    base_path: str,
    grade_3_min: int,
    grade_4_min: int,
    grade_5_min: int,
    grade_2_min: int = 0,
) -> None:
    """Сохраняет минимальные пороги первичных баллов для оценок в таблицу settings."""
    set_settings(
        base_path,
        {
            "grade_2_min": int(grade_2_min),
            "grade_3_min": int(grade_3_min),
            "grade_4_min": int(grade_4_min),
            "grade_5_min": int(grade_5_min),
        },
    )

