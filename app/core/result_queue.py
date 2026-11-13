"""Очередь сохранения результатов теста, когда общая база занята.

Сдача работы сначала пишет в базу напрямую. Если база занята другой копией
программы или сетевая папка недоступна, готовая запись складывается в
локальный JSON и досылается в базу фоном:

* сразу после появления в очереди;
* после каждого успешного сохранения следующего теста;
* при запуске программы, дальше раз в 15 секунд, пока очередь не пуста,
  и раз в минуту, когда она пуста.

JSON — буфер на секунды, а не хранилище: как только база освободилась,
запись уезжает в неё, а файл удаляется. Если программа закрылась с
непустой очередью, файл дождётся следующего запуска на этом же компьютере.

Хранится очередь в ``%LOCALAPPDATA%\\OfflineOGE\\pending_results``, а не в
папке данных: если сеть пропала, папки данных тоже нет, а запись нужно
сохранить. Чужие компьютеры очередь не видят и не трогают.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid

from app import _state
from app.core import db_guard, db_pool, drafts_repo, test_history_repo
from app.core.app_paths import atomic_write_text
from app.core.self_update import log_update
from app.core.utils import Utils

#: Формат записи очереди. Меняется, если меняется набор полей.
JOB_VERSION = 1

#: Сколько ждём базу при обычном сохранении, прежде чем уйти в очередь.
FAST_TIMEOUT = 3.0

#: В фоне можно подождать подольше: ученик уже не ждёт.
FLUSH_TIMEOUT = 20.0

#: Как часто фон проверяет очередь, если её никто не трогал.
IDLE_SECONDS = 60.0

#: Повтор, если в очереди что-то осталось: база, скорее всего, уже освободилась.
RETRY_SECONDS = 15.0

#: Не чаще этого пишем в журнал про неудачную досылку (иначе он распухнет).
FAIL_LOG_SECONDS = 300.0

#: Захваченный файл, который никто не отпустил дольше этого, считаем брошенным.
CLAIM_STALE_SECONDS = 600.0

#: Совсем старые записи удаляем: за это время их должны были применить.
DROP_AFTER_SECONDS = 30 * 24 * 60 * 60

#: Сколько файлов за один проход, чтобы не занимать базу надолго.
BATCH = 20

_SUFFIX = ".json"
_CLAIM_SUFFIX = ".claim"

_worker: dict | None = None
_worker_lock = threading.Lock()
_last_fail_log = 0.0


def local_dir() -> str:
    """Папка очереди на этом компьютере."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "OfflineOGE", "pending_results")


def _log(message: str) -> None:
    try:
        log_update(f"[очередь] {message}")
    except Exception:  # noqa: BLE001 — журнал не должен мешать сохранению
        pass


def _log_failure(exc: Exception) -> None:
    """Пишет про неудачную досылку, но не чаще раза в 5 минут.

    Когда сеть пропала надолго, попытки идут постоянно: без ограничения
    журнал вырос бы на мегабайты за день.
    """
    global _last_fail_log
    now = time.time()
    if now - _last_fail_log < FAIL_LOG_SECONDS:
        return
    _last_fail_log = now
    _log(f"не удалось дослать результат: {exc}")


def make_job(data_dir: str) -> dict:
    """Пустая заготовка записи: заполняет вызывающий код."""
    return {
        "version": JOB_VERSION,
        "uid": uuid.uuid4().hex,
        "created": time.time(),
        "data_dir": os.path.abspath(data_dir),
        "attempts": 0,
        "record": {},
        "skills": {},
        "plant": {},
        "log": "",
        "drafts": {},
        "drafts_meta": {},
    }


def enqueue(job: dict) -> str:
    """Кладёт запись в очередь. Возвращает путь к файлу."""
    folder = local_dir()
    os.makedirs(folder, exist_ok=True)
    job = dict(job)
    job["version"] = JOB_VERSION
    # Ключ записи обязателен: по нему досылка отличает дубль.
    uid = str(job.get("uid") or "") or uuid.uuid4().hex
    job["uid"] = uid
    job.setdefault("created", time.time())
    job["attempts"] = int(job.get("attempts") or 0)
    path = os.path.join(folder, f"{time.time_ns():020d}-{uid}{_SUFFIX}")
    atomic_write_text(path, json.dumps(job, ensure_ascii=False, indent=1))
    return path


def pending() -> int:
    """Сколько записей ждёт отправки в базу."""
    try:
        names = os.listdir(local_dir())
    except OSError:
        return 0
    return sum(1 for name in names if name.endswith(_SUFFIX))


def _read(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError("запись очереди не объект")
    return data


def _drop(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _plant_step(
    conn: sqlite3.Connection,
    student_id: int,
    grade: int,
    solved: int | None,
    total: int | None,
) -> int | None:
    """Растит стадию растения за усилие (как в окне теста)."""
    if not student_id:
        return None
    cursor = conn.cursor()
    cursor.execute("SELECT plant_stage FROM students WHERE id = ?", (student_id,))
    row = cursor.fetchone()
    stage = int(row[0]) if row and row[0] is not None else 0
    if solved is None or total is None:
        effort_ok = grade > 2
    else:
        need = max(3, (int(total) + 1) // 2)
        effort_ok = int(solved) >= need
    if effort_ok and stage < 7:
        stage += 1
        cursor.execute(
            "UPDATE students SET plant_stage = ? WHERE id = ?", (stage, student_id)
        )
    return stage


def _best_effort(conn: sqlite3.Connection, label: str, action) -> None:
    """Выполняет необязательный шаг внутри общей транзакции.

    Ошибка шага откатывается до savepoint и не отменяет уже записанный
    результат теста.
    """
    try:
        conn.execute("SAVEPOINT optional_step")
        action()
        conn.execute("RELEASE optional_step")
    except Exception as exc:  # noqa: BLE001 — шаг необязательный
        print(f"[result_queue] {label}: {exc}")
        try:
            conn.execute("ROLLBACK TO optional_step")
            conn.execute("RELEASE optional_step")
        except sqlite3.Error:
            pass


def apply_job(
    db_path: str, job: dict, *, timeout: float = FAST_TIMEOUT
) -> tuple[int, int | None]:
    """Записывает результат в базу одной транзакцией.

    Возвращает ``(id записи, стадия растения)``. Бросает исключение, если
    база занята или недоступна: вызывающий тогда кладёт запись в очередь.
    """
    record = dict(job.get("record") or {})
    data_dir = str(job.get("data_dir") or "")
    conn = db_pool.get_connection(db_path, timeout=timeout)
    test_id = 0
    plant_stage: int | None = None
    try:
        if conn.in_transaction:
            conn.rollback()
        # Навыки применяются один раз на тест: сбрасываем общий флаг, иначе
        # после неудачной попытки они не обновятся ни здесь, ни в очереди.
        _state.skills_updated_flag = False
        with db_guard.track_write(conn, "Сохранение результата теста"):
            conn.execute("BEGIN IMMEDIATE")

            skills = dict(job.get("skills") or {})
            if skills and data_dir:
                theory = skills.get("theory_used") or {}
                theory_map = {int(key): int(value) for key, value in theory.items()}
                task_results = [tuple(item) for item in skills.get("task_results") or []]
                _best_effort(
                    conn,
                    "навыки",
                    lambda: Utils.update_student_skills_after_test(
                        skills.get("student_key", ""),
                        task_results,
                        data_dir,
                        theory_map,
                        student_id=skills.get("student_id") or None,
                        connection=conn,
                    ),
                )

            test_id = test_history_repo.insert_test_record(
                db_path,
                student_id=int(record.get("student_id") or 0),
                test_date=str(record.get("test_date") or ""),
                duration=str(record.get("duration") or ""),
                total_score=int(record.get("total_score") or 0),
                grade=int(record.get("grade") or 0),
                theory_total=int(record.get("theory_total") or 0),
                computer_name=str(record.get("computer_name") or ""),
                tasks=dict(record.get("tasks") or {}),
                explicit_id=record.get("explicit_id"),
                academic_year=str(record.get("academic_year") or ""),
                blocked=bool(record.get("blocked")),
                anti_cheat=str(record.get("anti_cheat") or ""),
                client_uid=str(job.get("uid") or ""),
                connection=conn,
            )

            mistakes = list(record.get("mistakes") or [])
            if data_dir:
                utils = Utils(data_dir)
                if mistakes:
                    _best_effort(
                        conn,
                        "ошибки",
                        lambda: utils.oshibki_many(mistakes, connection=conn),
                    )
                student_id = int(record.get("student_id") or 0)
                _best_effort(
                    conn,
                    "средний балл",
                    lambda: utils.refresh_student_progress(
                        student_id, connection=conn
                    ),
                )

            plant = dict(job.get("plant") or {})
            solved = plant.get("solved")
            total = plant.get("total")

            def _do_plant() -> None:
                nonlocal plant_stage
                plant_stage = _plant_step(
                    conn,
                    int(plant.get("student_id") or 0),
                    int(plant.get("grade") or 0),
                    None if solved is None else int(solved),
                    None if total is None else int(total),
                )

            if plant:
                _best_effort(conn, "стадия растения", _do_plant)

            text = str(job.get("log") or "")
            if text and data_dir:
                utils = Utils(data_dir)
                _best_effort(
                    conn,
                    "журнал",
                    lambda: utils.filelog(text, connection=conn),
                )
            conn.commit()
    except Exception:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        _state.skills_updated_flag = False
        raise

    # Черновики — отдельной транзакцией и в своей базе: их потеря не должна
    # отменять уже сохранённый результат.
    drafts = dict(job.get("drafts") or {})
    if drafts and test_id:
        meta = dict(job.get("drafts_meta") or {})
        try:
            drafts_repo.save_test_drafts(
                filepath=data_dir,
                test_id=test_id,
                student_id=int(meta.get("student_id") or 0),
                student_name=str(meta.get("student_name") or ""),
                klass=str(meta.get("klass") or ""),
                variant_num=str(meta.get("variant_num") or ""),
                test_date=str(meta.get("test_date") or ""),
                drafts_by_task={
                    int(key): value for key, value in drafts.items()
                },
            )
        except Exception as exc:  # noqa: BLE001 — черновики необязательны
            _log(f"черновики не сохранены: {exc}")
    return test_id, plant_stage


def _already_saved(db_path: str, uid: str) -> bool:
    """Была ли запись с этим ключом уже вставлена.

    Нужно на случай, когда ``commit`` прошёл на сервере, а программа не
    дождалась ответа и отправила запись в очередь: повторно не вставляем.
    """
    if not uid:
        return False
    try:
        return test_history_repo.find_by_client_uid(db_path, uid) is not None
    except sqlite3.Error:
        return False


def _claim(path: str) -> str | None:
    """Забирает файл у других потоков/копий: переименование атомарно."""
    claim = path + _CLAIM_SUFFIX
    try:
        os.replace(path, claim)
    except OSError:
        return None
    return claim


def _free_jobs(folder: str) -> list[str]:
    """Свободные файлы очереди; брошенные захваты возвращает обратно."""
    now = time.time()
    free: list[str] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return free
    for name in names:
        path = os.path.join(folder, name)
        if name.endswith(_CLAIM_SUFFIX):
            try:
                stale = now - os.path.getmtime(path) > CLAIM_STALE_SECONDS
            except OSError:
                continue
            if stale:
                try:
                    os.replace(path, path[: -len(_CLAIM_SUFFIX)])
                except OSError:
                    pass
            continue
        if name.endswith(_SUFFIX):
            free.append(path)
    free.sort()
    return free


def flush(
    data_dir: str, db_path: str, *, batch: int = BATCH
) -> int:
    """Досылает очередь в базу. Возвращает число сохранённых записей."""
    folder = local_dir()
    if not os.path.isdir(folder):
        return 0
    target = os.path.abspath(data_dir)
    done = 0
    for path in _free_jobs(folder)[:batch]:
        claim = _claim(path)
        if claim is None:
            continue
        try:
            job = _read(claim)
        except (OSError, ValueError) as exc:
            _log(f"битая запись удалена: {exc}")
            _drop(claim)
            continue

        # Запись сделана для другой папки данных: не смешиваем школы.
        job_dir = os.path.abspath(str(job.get("data_dir") or ""))
        if job_dir and job_dir != target:
            try:
                atomic_write_text(path, json.dumps(job, ensure_ascii=False, indent=1))
            finally:
                _drop(claim)
            continue

        uid = str(job.get("uid") or "")
        try:
            if _already_saved(db_path, uid):
                _log("результат уже был записан, файл удалён")
                _drop(claim)
                continue
            apply_job(db_path, job, timeout=FLUSH_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            job["attempts"] = int(job.get("attempts") or 0) + 1
            age = time.time() - float(job.get("created") or 0)
            if age > DROP_AFTER_SECONDS:
                _log(f"запись старше месяца удалена: {exc}")
                _drop(claim)
                continue
            _log_failure(exc)
            try:
                atomic_write_text(path, json.dumps(job, ensure_ascii=False, indent=1))
            except OSError:
                pass
            _drop(claim)
            # Ждём следующего раза: база занята, остальные файлы тоже не пройдут.
            break
        else:
            _drop(claim)
            done += 1
    if done:
        _log(f"дослано записей: {done}")
    return done


def start_background(data_dir: str, db_path: str) -> None:
    """Запускает фоновую досылку (один поток на программу)."""
    global _worker
    if not data_dir or not db_path:
        return
    with _worker_lock:
        if _worker is not None:
            _worker["data_dir"] = data_dir
            _worker["db_path"] = db_path
            _worker["event"].set()
            return
        event = threading.Event()
        _worker = {"data_dir": data_dir, "db_path": db_path, "event": event}
        threading.Thread(target=_loop, name="result-queue", daemon=True).start()


def notify() -> None:
    """Будит досылку: освободилась база или сохранился новый тест."""
    worker = _worker
    if worker is not None:
        worker["event"].set()


def _loop() -> None:
    while True:
        worker = _worker
        if worker is None:
            return
        try:
            flush(worker["data_dir"], worker["db_path"])
        except Exception as exc:  # noqa: BLE001 — фон не должен падать
            _log(f"фоновая досылка: {exc}")
        finally:
            try:
                # Не держим соединение с сетевой папкой в фоновом потоке.
                db_pool.close_connection(worker["db_path"])
            except Exception:  # noqa: BLE001
                pass
        # Пока в очереди что-то есть, пробуем чаще: база могла освободиться.
        hold = RETRY_SECONDS if pending() else IDLE_SECONDS
        worker["event"].wait(hold)
        worker["event"].clear()


__all__ = [
    "FAST_TIMEOUT",
    "FLUSH_TIMEOUT",
    "apply_job",
    "enqueue",
    "flush",
    "local_dir",
    "make_job",
    "notify",
    "pending",
    "start_background",
]