"""Проверка и установка обновления при запуске программы.

Вызывается из ``start.py`` до импорта Qt. Показывает экран проверки, сверяет
папку программы с опубликованной в сети, при отличиях скачивает файлы и
передаёт замену отдельному скрипту (см. :mod:`app.core.program_sync`).

Никакого манифеста и сравнения версий нет: эталон — сама сетевая папка.
Поэтому работает и откат: достаточно опубликовать там старую сборку.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass

from app.core import program_sync
from app.core.app_paths import atomic_write_text, read_set_txt
from app.core.self_update import (
    DEFAULT_MAX_PARALLEL,
    acquire_download_slot,
    log_update,
    release_download_slot,
)
from app.core.update_splash import MIN_VISIBLE_SECONDS, UpdateSplash
from app.version import APP_VERSION

#: Сколько ждём ответа сетевой папки, прежде чем просто запуститься.
CHECK_TIMEOUT = 15.0

#: Маркер обновления старше этого возраста считается брошенным: скрипт
#: установки ждёт завершения уже закрывающегося процесса, ему хватает секунд.
PENDING_STALE_SECONDS = 180

PENDING_NAME = program_sync.PENDING_NAME


@dataclass(frozen=True)
class UpdateResult:
    """Итог проверки обновления."""

    status: str
    message: str = ""
    files: int = 0
    total_bytes: int = 0
    restarted: bool = False


def program_dir_from_exe() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def read_pending(program_dir: str) -> dict | None:
    try:
        with open(
            os.path.join(program_dir, PENDING_NAME), "r", encoding="utf-8"
        ) as stream:
            data = json.load(stream)
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def clear_pending(program_dir: str) -> None:
    try:
        os.remove(os.path.join(program_dir, PENDING_NAME))
    except OSError:
        pass


def mark_started_ok(*, program_dir: str | None = None) -> str:
    """Подтверждает, что обновлённая программа дошла до главного окна.

    Возвращает версию, до которой обновились (или пустую строку). Если
    маркера нет — обновления перед этим запуском не было.
    """
    prog = program_dir or program_dir_from_exe()
    pending = read_pending(prog)
    if pending is None:
        program_sync.cleanup_staging(prog)
        return ""

    clear_pending(prog)
    program_sync.cleanup_old_exe(prog)
    program_sync.cleanup_staging(prog)
    # Маркер писал прошлый запуск, поэтому в нём старая версия. Показываем
    # ту, которая реально работает сейчас (она и есть только что скачанная).
    log_update(f"обновление подтверждено: {APP_VERSION}")
    return APP_VERSION


def _rollback(program_dir: str, pending: dict) -> str:
    """Возвращает предыдущий exe, если новая сборка не дошла до окна."""
    old_name = str(pending.get("old_exe") or "")
    old_path = os.path.join(program_dir, old_name) if old_name else ""
    if not old_name or not os.path.isfile(old_path):
        old_name = program_sync.latest_old_exe(program_dir)
        old_path = os.path.join(program_dir, old_name) if old_name else ""
    if not old_path or not os.path.isfile(old_path):
        log_update("откат невозможен: сохранённый exe не найден")
        clear_pending(program_dir)
        return ""

    current = os.path.join(program_dir, program_sync.PROGRAM_EXE)
    failed = os.path.join(program_dir, ".start.failed.exe")
    try:
        os.replace(current, failed)
    except OSError as exc:
        log_update(f"откат: не удалось отложить текущий exe ({exc})")
        clear_pending(program_dir)
        return ""
    try:
        os.replace(old_path, current)
    except OSError as exc:
        try:
            os.replace(failed, current)
        except OSError:
            pass
        log_update(f"откат не удался ({exc})")
        clear_pending(program_dir)
        return ""

    clear_pending(program_dir)
    log_update("новая сборка не запустилась — восстановлена предыдущая")
    return "rolled_back"


def _handle_pending(program_dir: str) -> str:
    """Разбирается с маркером прошлого обновления. Возвращает статус."""
    pending = read_pending(program_dir)
    if pending is None:
        return ""
    if "created" not in pending:
        # Маркер старой схемы (4.0.11 и раньше): своя логика, нам не подходит.
        clear_pending(program_dir)
        return ""
    if pending.get("booted"):
        # Программа уже запускалась после обновления и дошла до проверки:
        # откатывать нечего, даже если главное окно так и не показалось
        # (например, не завершён мастер настройки).
        return ""
    try:
        attempts = int(pending.get("attempts", 0) or 0)
    except (TypeError, ValueError):
        attempts = 0
    if attempts >= 2:
        return _rollback(program_dir, pending)
    pending["attempts"] = attempts + 1
    _write_pending(program_dir, pending)
    return ""


def mark_booted(*, program_dir: str | None = None) -> None:
    """Отмечает, что обновлённый exe дошёл до создания Qt-приложения.

    После этого откат не нужен: сборка рабочая. Нужно, чтобы компьютеры
    без настроенной папки данных (показывается мастер) не откатывали
    нормальное обновление, не дойдя до главного окна.
    """
    prog = program_dir or program_dir_from_exe()
    pending = read_pending(prog)
    if pending is None or pending.get("booted") or "created" not in pending:
        return
    pending["booted"] = True
    _write_pending(prog, pending)


def _write_pending(program_dir: str, data: dict) -> None:
    try:
        atomic_write_text(
            os.path.join(program_dir, PENDING_NAME),
            json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True),
        )
    except OSError as exc:
        log_update(f"не удалось записать маркер обновления: {exc}")


def _spawn_script(script_path: str, workdir: str) -> bool:
    """Запускает скрипт замены файлов отдельно от программы."""
    if os.name != "nt":
        return False
    creationflags = 0
    creationflags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
    creationflags |= getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        subprocess.Popen(
            ["cmd", "/c", script_path],
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=creationflags,
        )
        return True
    except OSError as exc:
        log_update(f"не удалось запустить установку: {exc}")
        return False


def _wait_check(box: dict, splash: UpdateSplash, timeout: float) -> bool:
    """Ждёт поток проверки, прокручивая сообщения экрана."""
    deadline = time.monotonic() + timeout
    while not box["done"] and time.monotonic() < deadline:
        splash.pump()
        time.sleep(0.03)
    return box["done"]


def _cleanup_scripts() -> None:
    """Убирает скрипты установки, оставшиеся от прошлых запусков."""
    folder = tempfile.gettempdir()
    try:
        names = os.listdir(folder)
    except OSError:
        return
    limit = time.time() - 24 * 60 * 60
    for name in names:
        if not (name.startswith("offlineoge-update-") and name.endswith(".cmd")):
            continue
        path = os.path.join(folder, name)
        try:
            if os.path.getmtime(path) < limit:
                os.remove(path)
        except OSError:
            continue


def run(
    *,
    data_dir: str | None = None,
    program_dir: str | None = None,
    relaunch: bool = True,
) -> UpdateResult:
    """Проверяет обновление и при необходимости ставит его."""
    frozen = getattr(sys, "frozen", False)
    if not frozen and program_dir is None:
        return UpdateResult("dev_mode", "обновление только в собранной версии")
    if os.environ.get("OFFLINEOGE_NO_UPDATE"):
        return UpdateResult("disabled", "проверка отключена переменной окружения")

    _cleanup_scripts()

    prog = os.path.abspath(program_dir or program_dir_from_exe())
    started = time.monotonic()

    status = _handle_pending(prog)
    if status == "rolled_back":
        return UpdateResult("rolled_back", "восстановлена предыдущая версия")

    data = data_dir if data_dir is not None else read_set_txt()
    if not data:
        return UpdateResult("no_data", "папка данных не задана")

    source = program_sync.source_program_dir(data)
    splash = UpdateSplash()
    try:
        splash.set_status("Смотрим сетевую папку…")
        box: dict = {"done": False, "plan": None, "missing": False, "error": ""}

        def worker() -> None:
            try:
                box["plan"] = program_sync.plan_update(source, prog)
            except Exception as exc:  # noqa: BLE001 — проверка не должна мешать
                box["error"] = str(exc)
            finally:
                box["done"] = True

        if not os.path.isfile(os.path.join(source, program_sync.PROGRAM_EXE)):
            log_update(f"программа в сети не опубликована: {source}")
            box["missing"] = True
            box["done"] = True
        else:
            threading.Thread(target=worker, daemon=True, name="update-check").start()

        if not _wait_check(box, splash, CHECK_TIMEOUT):
            log_update("проверка обновления не завершилась за отведённое время")
            splash.set_status("Сетевая папка не отвечает — проверка пропущена")
            _hold(splash, started)
            return UpdateResult("timeout", "сетевая папка не отвечает")

        if box["error"]:
            log_update(f"проверка обновления: {box['error']}")
            splash.set_status("Не удалось проверить обновление")
            _hold(splash, started)
            return UpdateResult("error", str(box["error"]))

        if box["missing"]:
            splash.set_status("Обновлений нет — сетевая папка пуста")
            _hold(splash, started)
            return UpdateResult("not_published", "программа в сети не опубликована")

        plan = box["plan"]
        assert isinstance(plan, program_sync.Plan)
        if plan.empty:
            splash.set_status("Обновлений нет — установлена актуальная версия")
            _hold(splash, started)
            return UpdateResult("up_to_date", "обновление не требуется")

        total = program_sync.human_size(plan.total_bytes)
        splash.set_status(f"Найдено обновление: {len(plan.entries)} файлов, {total}")

        # Скачанное уже ждёт применения (маркер пишется перед установкой).
        # Второй раз не качаем и не запускаем второй скрипт: выходим и даём
        # первому закончить. Просроченный маркер и маркер без скачанных
        # файлов игнорируем — иначе после сбоя скрипта программа не
        # запустится никогда.
        pending = read_pending(prog)
        if pending is not None:
            age = time.time() - float(pending.get("created") or 0)
            if age < PENDING_STALE_SECONDS and program_sync.plan_is_staged(prog, plan):
                log_update("обновление уже скачано и ждёт применения")
                splash.set_status("Устанавливаем обновление, программа перезапустится…")
                _hold(splash, started)
                return UpdateResult(
                    "pending",
                    "обновление уже скачано, применяется",
                    files=len(plan.entries),
                    total_bytes=plan.total_bytes,
                    restarted=True,
                )
            log_update("маркер обновления неактуален — начинаем заново")
            clear_pending(prog)

        slot = acquire_download_slot(data, DEFAULT_MAX_PARALLEL)
        if slot is None:
            log_update("обновление отложено: другие компьютеры уже скачивают")
            splash.set_status("Обновление уже скачивают другие компьютеры")
            _hold(splash, started)
            return UpdateResult("deferred", "скачивают другие компьютеры")

        try:
            def progress(index: int, count: int, entry: program_sync.Entry) -> None:
                splash.set_progress(
                    index / max(count, 1),
                    f"Загрузка {index} из {count}: {entry.rel}",
                )

            splash.set_progress(0.0, "Скачиваем обновление…")
            copied = program_sync.stage(source, prog, plan, progress)
        except OSError as exc:
            log_update(f"не удалось скачать обновление: {exc}")
            splash.set_status("Не удалось скачать обновление — работаем как есть")
            _hold(splash, started)
            return UpdateResult("error", f"скачивание: {exc}")
        finally:
            release_download_slot(slot)

        program_sync.prepare_targets(prog, plan)
        old_name = program_sync.old_exe_name(prog)
        _write_pending(
            prog,
            {
                "version": APP_VERSION,
                "attempts": 0,
                "files": len(plan.entries),
                "bytes": plan.total_bytes,
                "copied": copied,
                "old_exe": old_name,
                "created": time.time(),
            },
        )

        script = program_sync.build_apply_script(
            prog, plan, os.getpid(), old_exe_name=old_name, launch=relaunch
        )
        script_path = os.path.join(
            tempfile.gettempdir(), f"offlineoge-update-{os.getpid()}.cmd"
        )
        try:
            program_sync.write_script(script, script_path)
        except OSError as exc:
            log_update(f"не удалось создать скрипт установки: {exc}")
            splash.set_status("Не удалось установить обновление")
            _hold(splash, started)
            return UpdateResult("error", f"скрипт: {exc}")

        splash.set_progress(1.0, "Устанавливаем обновление, программа перезапустится…")
        splash.pump()
        time.sleep(0.35)
        splash.pump()

        if not _spawn_script(script_path, prog):
            clear_pending(prog)
            return UpdateResult("error", "не удалось запустить установку")

        log_update(
            f"обновление скачано: файлов {len(plan.entries)}, "
            f"{plan.total_bytes} байт; установка после выхода"
        )
        return UpdateResult(
            "starting",
            "программа перезапустится на новой версии",
            files=len(plan.entries),
            total_bytes=plan.total_bytes,
            restarted=True,
        )
    finally:
        splash.close()


def _hold(splash: UpdateSplash, started: float) -> None:
    """Держит экран минимум ``MIN_VISIBLE_SECONDS``, чтобы он не мигал."""
    while time.monotonic() - started < MIN_VISIBLE_SECONDS:
        splash.pump()
        time.sleep(0.03)


__all__ = [
    "CHECK_TIMEOUT",
    "UpdateResult",
    "clear_pending",
    "mark_booted",
    "mark_started_ok",
    "program_dir_from_exe",
    "read_pending",
    "run",
]