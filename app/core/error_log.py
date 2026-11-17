"""Журнал необработанных ошибок приложения.

Сборка собрана как оконное приложение (PyInstaller без консоли), поэтому
``stderr`` некуда писать: исключение при старте или внутри слота Qt просто
исчезает, и учитель видит только «программа не открылась». Модуль пишет
такие исключения в локальный файл, а страница «Здоровье базы» показывает
его содержимое.

Модуль загружается раньше всего остального приложения, поэтому он не
зависит ни от Qt, ни от ``app._state`` — только стандартная библиотека.

Расположение журнала:

* Windows — ``%LOCALAPPDATA%\\OfflineOGE\\app.log``;
* Linux и прочие — ``~/.local/state/OfflineOGE/app.log``;
* если папку создать не удалось — ``<tempdir>\\OfflineOGE\\app.log``.

Размер ограничен: при превышении :data:`MAX_BYTES` файл переименовывается
в ``app.log.1`` (хранится одна предыдущая копия).
"""

from __future__ import annotations

import os
import platform
import sys
import tempfile
import threading
import traceback
from datetime import datetime

#: С какого размера журнал считается большим и уходит в ``app.log.1``.
MAX_BYTES = 2 * 1024 * 1024

#: Имя папки с журналом внутри локальной папки приложения.
_APP_DIR = "OfflineOGE"

#: Имя файла журнала.
_LOG_NAME = "app.log"

_LOCK = threading.Lock()
_active_path: str = ""
_installed = False
_previous_excepthook = None
_previous_thread_hook = None
_previous_unraisable_hook = None


# --------------------------------------------------------------------------- #
# Путь и запись
# --------------------------------------------------------------------------- #
def _candidate_dirs() -> list[str]:
    """Папки-кандидаты для журнала, от лучшей к запасной."""
    dirs: list[str] = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        if local:
            dirs.append(os.path.join(local, _APP_DIR))
    else:
        home = os.path.expanduser("~")
        if home and home != "~":
            dirs.append(os.path.join(home, ".local", "state", _APP_DIR))
    dirs.append(os.path.join(tempfile.gettempdir(), _APP_DIR))
    return dirs


def log_path() -> str:
    """Путь к файлу журнала.

    Возвращается рабочий путь: если основную папку создать нельзя, это
    будет запасной путь во временной папке. Сам файл появляется только
    после первой записи.
    """
    return _resolve_path()


def _resolve_path() -> str:
    """Первый путь, чью папку удалось создать; иначе последний кандидат."""
    global _active_path
    if _active_path:
        return _active_path
    candidates = [os.path.join(folder, _LOG_NAME) for folder in _candidate_dirs()]
    for path in candidates:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
        except OSError:
            continue
        _active_path = path
        return path
    return candidates[-1]


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _rotate_if_needed(path: str) -> None:
    """Уводит разросшийся журнал в ``app.log.1`` (один бэкап)."""
    try:
        if os.path.getsize(path) <= MAX_BYTES:
            return
    except OSError:
        return
    try:
        os.replace(path, path + ".1")
    except OSError:
        pass


def write(message: str) -> None:
    """Дописывает строку с меткой времени. Сбои записи глушит."""
    text = str(message or "").rstrip()
    if not text:
        return
    line = f"{_stamp()} {text}\n"
    with _LOCK:
        try:
            path = _resolve_path()
            _rotate_if_needed(path)
            with open(path, "a", encoding="utf-8", newline="\n") as stream:
                stream.write(line)
        except Exception:  # noqa: BLE001 — журнал не должен ломать программу
            pass


def tail(max_lines: int = 300) -> str:
    """Последние строки журнала для показа в интерфейсе."""
    limit = max(1, int(max_lines))
    try:
        with open(_resolve_path(), "r", encoding="utf-8", errors="replace") as stream:
            lines = stream.readlines()
    except OSError:
        return ""
    return "".join(lines[-limit:])


def log_ui_error(
    context: str,
    exc: BaseException | str,
    *,
    show: bool = False,
) -> str | None:
    """Пишет нефатальную ошибку интерфейса в журнал.

    В собранном exe ``sys.stdout`` пуст, поэтому ``print`` из обработчиков
    не видит никто: сбой чтения, автосохранения или построения графика
    уходит в никуда. Здесь он получает ту же метку времени, окружение и
    трассировку, что и необработанные исключения. Функция не падает сама —
    недоступный журнал не повод ломать сценарий. При ``show=True``
    возвращает короткую строку для показа пользователю, иначе ``None``.
    """
    title = str(context or "").strip() or "Ошибка интерфейса"
    if isinstance(exc, BaseException):
        try:
            body = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )
        except Exception:  # noqa: BLE001 — испорченный traceback не мешает записи
            body = f"{type(exc).__name__}: {exc}"
    else:
        body = str(exc)
    parts = [
        "ОШИБКА ИНТЕРФЕЙСА",
        _environment(),
        title,
        body.rstrip() or "описание недоступно",
        "=" * 70,
    ]
    try:
        write("\n".join(parts))
    except Exception:  # noqa: BLE001 — журнал не должен ломать программу
        pass
    if not show:
        return None
    # Для показа годится только суть ошибки, без строк traceback.
    if isinstance(exc, BaseException):
        try:
            detail = "".join(
                traceback.format_exception_only(type(exc), exc)
            ).strip()
        except Exception:  # noqa: BLE001 — текст ошибки может быть любым
            detail = f"{type(exc).__name__}: {exc}"
    else:
        detail = str(exc).strip()
    return f"{title}: {detail}" if detail else title


# --------------------------------------------------------------------------- #
# Обработчики исключений
# --------------------------------------------------------------------------- #
def _app_version() -> str:
    """Версия программы; импорт отложен, чтобы модуль грузился первым."""
    try:
        from app.version import APP_VERSION

        return str(APP_VERSION)
    except Exception:  # noqa: BLE001 — версия не критична для записи
        return "неизвестна"


def _environment() -> str:
    """Строка окружения: ОС, Python и версия программы."""
    system = platform.system() or os.name
    release = platform.release()
    build = platform.version()
    head = f"{system} {release}".strip()
    if build and build not in head:
        head = f"{head} ({build})"
    return f"{head} | Python {platform.python_version()} | OfflineOGE {_app_version()}"


def _safe_repr(value: object, limit: int = 200) -> str:
    try:
        text = repr(value)
    except Exception:  # noqa: BLE001 — repr чужого объекта может падать
        return "<без repr>"
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _record(
    kind: str,
    exc_type,
    exc_value,
    exc_tb,
    extra: str = "",
) -> str:
    """Текст записи: вид ошибки, окружение и полный traceback."""
    parts = [kind, _environment()]
    if extra:
        parts.append(extra)
    try:
        body = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    except Exception:  # noqa: BLE001 — испорченный traceback не должен мешать
        body = f"{exc_type!r}: {exc_value!r}"
    parts.append(body.rstrip() or "traceback недоступен")
    parts.append("=" * 70)
    return "\n".join(parts)


def _call_previous(handler, *args) -> None:
    """Вызывает прежний обработчик, если он не наш и не падает сам."""
    if handler is None or handler is _handle_exception:
        return
    try:
        handler(*args)
    except Exception:  # noqa: BLE001 — прежний обработчик может быть любым
        pass


def _handle_exception(exc_type, exc_value, exc_tb) -> None:
    """``sys.excepthook``: пишет необработанное исключение в журнал."""
    try:
        write(_record("НЕОБРАБОТАННОЕ ИСКЛЮЧЕНИЕ", exc_type, exc_value, exc_tb))
    except Exception:  # noqa: BLE001 — обработчик обязан молчать
        pass
    _call_previous(_previous_excepthook, exc_type, exc_value, exc_tb)


def _thread_name(thread) -> str:
    try:
        return str(thread.name)
    except Exception:  # noqa: BLE001 — объект потока может быть уже мёртв
        return "?"


def _handle_thread(args) -> None:
    """``threading.excepthook``: исключение внутри рабочего потока."""
    try:
        write(
            _record(
                "ИСКЛЮЧЕНИЕ В ПОТОКЕ",
                args.exc_type,
                args.exc_value,
                args.exc_traceback,
                f"Поток: {_thread_name(args.thread)}",
            )
        )
    except Exception:  # noqa: BLE001 — обработчик обязан молчать
        pass
    _call_previous(_previous_thread_hook, args)


def _handle_unraisable(args) -> None:
    """``sys.unraisablehook``: ошибка в ``__del__`` и подобном."""
    try:
        reason = getattr(args, "err_msg", "") or "без описания"
        write(
            _record(
                "ОШИБКА ПРИ ОСВОБОЖДЕНИИ",
                args.exc_type,
                args.exc_value,
                args.exc_traceback,
                f"{reason} · объект: {_safe_repr(getattr(args, 'object', None))}",
            )
        )
    except Exception:  # noqa: BLE001 — обработчик обязан молчать
        pass
    _call_previous(_previous_unraisable_hook, args)


def install() -> None:
    """Ставит обработчики исключений. Повторный вызов ничего не меняет.

    Пишет полный traceback вместе с версией ОС, Python и программы. Прежние
    обработчики сохраняются и вызываются после записи, поэтому поведение
    интерпретатора не меняется.
    """
    global _installed, _previous_excepthook
    global _previous_thread_hook, _previous_unraisable_hook
    with _LOCK:
        if _installed:
            return
        _installed = True
        _previous_excepthook = sys.excepthook
        sys.excepthook = _handle_exception
        if hasattr(threading, "excepthook"):
            _previous_thread_hook = threading.excepthook
            threading.excepthook = _handle_thread
        if hasattr(sys, "unraisablehook"):
            _previous_unraisable_hook = sys.unraisablehook
            sys.unraisablehook = _handle_unraisable


def is_installed() -> bool:
    """Установлены ли обработчики журнала."""
    return _installed


__all__ = [
    "MAX_BYTES",
    "install",
    "is_installed",
    "log_path",
    "log_ui_error",
    "tail",
    "write",
]