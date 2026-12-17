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

Записи, которые не удалось дослать за ``DROP_AFTER_SECONDS``, не удаляются,
а переносятся в подпапку ``quarantine`` рядом с очередью: рисунки и ответы
ученика остаются на диске, пока их не разберут вручную. Карантин в счётчике
``pending()`` не учитывается.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from dataclasses import dataclass, replace

from app import _state
from app.core import (
    db_guard,
    db_pool,
    drafts_repo,
    plant_progress,
    ref_cache,
    test_history_repo,
    writer_lease,
)
from app.core.app_paths import atomic_write_text
from app.core.messaging import insert_teacher_result_notice
from app.core.self_update import log_update
from app.core.utils import Utils

#: Формат записи очереди. Меняется, если меняется набор полей.
JOB_VERSION = 1

#: Сколько ждём базу при обычном сохранении, прежде чем уйти в очередь.
FAST_TIMEOUT = 3.0

#: В фоне можно подождать подольше: ученик уже не ждёт.
FLUSH_TIMEOUT = 20.0

#: Повтор, если в очереди что-то осталось: база, скорее всего, уже освободилась.
RETRY_SECONDS = 15.0

#: Не чаще этого пишем в журнал про неудачную досылку (иначе он распухнет).
FAIL_LOG_SECONDS = 300.0

#: Как часто писатель проверяет записи истории без ученика. Старые копии
#: программы продолжают сохранять их с ``student_id = 0``, поэтому починка
#: идёт не только на старте, но и во время работы.
REPAIR_INTERVAL_SECONDS = 300.0
_last_repair = 0.0

#: Захваченный файл, который никто не отпустил дольше этого, считаем брошенным.
#: Применение одной записи — короткая операция; минуты достаточно, чтобы
#: пережить сбой писателя и не заставлять школу ждать десять минут.
CLAIM_STALE_SECONDS = 60.0

#: Совсем старые записи убираем из очереди (но не удаляем: см. quarantine).
DROP_AFTER_SECONDS = 30 * 24 * 60 * 60

#: Сколько файлов за один проход, чтобы не занимать базу надолго.
BATCH = 20

#: Признак «стадия растения вызывающим не читалась»: _plant_step читает сам.
_STAGE_UNREAD = object()

_SUFFIX = ".json"
_CLAIM_SUFFIX = ".claim"
_QUARANTINE_DIR = "quarantine"

#: Статусы записи для страницы «Очередь сдачи» админки. «Отправлено» —
#: не состояние файла, а итог ручной отправки: файл после успеха удаляется,
#: и страница показывает результат только на время текущего просмотра.
STATUS_WAITING = "waiting"
STATUS_ERROR = "error"
STATUS_QUARANTINE = "quarantine"


@dataclass(frozen=True)
class QueueEntry:
    """Одна запись очереди или карантина, разобранная для интерфейса."""

    uid: str
    path: str
    created: float
    status: str
    attempts: int
    student_name: str
    klass: str
    variant: str
    test_date: str
    error: str
    size: int
    quarantined: bool = False
    #: id ученика из записи. Нужен только для восстановления ФИО в старых
    #: файлах очереди, где имя ещё не сохранялось.
    student_id: int = 0
    #: Настоящее имя компьютера, на котором сдавали работу.
    computer_name: str = ""



class DraftsNotSaved(RuntimeError):
    """Результат записан в базу, а черновики — нет.

    Файл очереди в этом случае нельзя удалять: на следующем проходе он
    досылает только черновики, и рисунки ученика не теряются.
    """

    def __init__(self, test_id: int, cause: str) -> None:
        super().__init__(f"черновики не сохранены: {cause}")
        self.test_id = test_id


def local_dir() -> str:
    """Папка очереди на этом компьютере."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "OfflineOGE", "pending_results")


def quarantine_dir() -> str:
    """Подпапка для записей, которые так и не удалось дослать."""
    return os.path.join(local_dir(), _QUARANTINE_DIR)


def inbox_dir(data_dir: str) -> str:
    """Общая очередь на сетевой папке.

    Сюда ученические копии кладут результат, а забирает его только писатель.
    Папка находится рядом с базой, поэтому её видит любой ПК школы.
    """
    return os.path.join(os.path.abspath(data_dir), "inbox")


_worker: dict | None = None
_worker_lock = threading.Lock()
_last_fail_log = 0.0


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
        # Кто сдал работу. Заполняется всегда, даже если черновиков нет:
        # иначе запись в очереди после сбоя показывалась бы «без имени».
        "student": {},
        "drafts": {},
        "drafts_meta": {},
    }


def enqueue(job: dict) -> str:
    """Кладёт запись в очередь. Возвращает путь к файлу.

    Сначала пробуем общую папку ``inbox``: тогда результат применит
    единственный писатель и ни одна ученическая копия не возьмёт блокировку
    базы. Если сети нет, запись остаётся в локальной очереди и уедет на
    сервер, когда связь вернётся.
    """
    job = dict(job)
    job["version"] = JOB_VERSION
    # Ключ записи обязателен: по нему досылка отличает дубль.
    uid = str(job.get("uid") or "") or uuid.uuid4().hex
    job["uid"] = uid
    job.setdefault("created", time.time())
    job["attempts"] = int(job.get("attempts") or 0)

    data_dir = str(job.get("data_dir") or "")
    folders: list[str] = []
    if data_dir:
        folders.append(inbox_dir(data_dir))
    folders.append(local_dir())

    text = json.dumps(job, ensure_ascii=False, indent=1)
    name = f"{time.time_ns():020d}-{uid}{_SUFFIX}"
    last_error: OSError | None = None
    for folder in folders:
        try:
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, name)
            atomic_write_text(path, text)
            return path
        except OSError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    raise OSError("очередь результатов недоступна")


def pending(data_dir: str | None = None) -> int:
    """Сколько записей ждёт отправки в базу.

    Учитываем и локальную очередь, и общий ``inbox``: для ученика результат
    уже лежит на сервере, хотя применяет его писатель. Карантин — отдельная
    подпапка, поэтому в счётчик не попадает.
    """
    folders = [local_dir()]
    root = data_dir or str(getattr(_state, "filepath", "") or "")
    if root:
        folders.append(inbox_dir(root))

    total = 0
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.endswith(_SUFFIX) or name.endswith(_CLAIM_SUFFIX):
                continue
            # Подпапка с именем на ``.json`` не должна считаться записью.
            if os.path.isfile(os.path.join(folder, name)):
                total += 1
    return total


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


def _quarantine(path: str, reason: str, folder: str | None = None) -> str | None:
    """Переносит запись в ``quarantine`` вместо удаления.

    Удалять просроченный результат нельзя: в нём ответы и рисунки ученика,
    которые уже не восстановить. Возвращает путь в карантине.
    """
    folder = (
        os.path.join(folder, _QUARANTINE_DIR)
        if folder
        else quarantine_dir()
    )
    name = os.path.basename(path)
    if name.endswith(_CLAIM_SUFFIX):
        name = name[: -len(_CLAIM_SUFFIX)]
    target = os.path.join(folder, name)
    try:
        os.makedirs(folder, exist_ok=True)
        if os.path.exists(target):
            # Имя занято (повторный перенос) — добавляем метку времени.
            stem = name[: -len(_SUFFIX)] if name.endswith(_SUFFIX) else name
            target = os.path.join(folder, f"{stem}-{time.time_ns()}{_SUFFIX}")
        os.replace(path, target)
    except OSError as exc:
        print(
            f"[result_queue] карантин недоступен ({exc}); файл оставлен: {path}",
            file=sys.stderr,
        )
        return None
    print(
        f"[result_queue] {reason}; запись перенесена в карантин: {target}",
        file=sys.stderr,
    )
    return target


def _return_to_queue(path: str, claim: str, job: dict) -> None:
    """Возвращает захваченную запись обратно в очередь."""
    try:
        atomic_write_text(path, json.dumps(job, ensure_ascii=False, indent=1))
    except OSError as exc:
        # Захват всё равно отпускаем: _free_jobs восстановит его по таймауту.
        print(
            f"[result_queue] запись не возвращена в очередь: {exc}",
            file=sys.stderr,
        )
    _drop(claim)


def _save_claim(claim: str, job: dict) -> None:
    """Пишет изменения записи в захваченный файл перед переносом в карантин.

    Файл читается в память один раз, поэтому накопленные ``attempts`` и
    текст последней ошибки нужно вернуть на диск — иначе в карантине
    окажется исходная запись без причины переноса.
    """
    try:
        atomic_write_text(claim, json.dumps(job, ensure_ascii=False, indent=1))
    except OSError:
        pass



def _plant_step(
    conn: sqlite3.Connection,
    student_id: int,
    grade: int,
    solved: int | None,
    total: int | None,
    *,
    plant_stage: object = _STAGE_UNREAD,
) -> int | None:
    """Растит общий прогресс сада за усилие (как в окне теста).

    В ``plant_stage`` хранится суммарный прогресс 0..28: четыре растения
    по семь стадий. ``plant_stage`` — значение, уже прочитанное вызывающим
    одной строкой вместе с навыками (``None`` — в базе NULL). По умолчанию
    читается здесь.
    """
    if not student_id:
        return None
    cursor = conn.cursor()
    if plant_stage is _STAGE_UNREAD:
        cursor.execute("SELECT plant_stage FROM students WHERE id = ?", (student_id,))
        row = cursor.fetchone()
        stage = int(row[0]) if row and row[0] is not None else 0
    else:
        stage = int(plant_stage) if plant_stage is not None else 0
    if solved is None or total is None:
        effort_ok = grade > 2
    else:
        need = max(3, (int(total) + 1) // 2)
        effort_ok = int(solved) >= need
    if effort_ok and stage < plant_progress.MAX_STAGE:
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


def save_job_drafts(
    job: dict, test_id: int, *, data_dir: str = ""
) -> str:
    """Пишет черновики записи в ``drafts.db``.

    Возвращает пустую строку при успехе и текст ошибки, если сохранить не
    удалось. Вынесено отдельно: при повторной досылке результат уже лежит в
    базе, и досылать нужно только рисунки.
    """
    drafts = dict(job.get("drafts") or {})
    if not drafts or not test_id:
        return ""
    meta = dict(job.get("drafts_meta") or {})
    folder = data_dir or str(job.get("data_dir") or "")
    try:
        drafts_repo.save_test_drafts(
            filepath=folder,
            test_id=test_id,
            student_id=int(meta.get("student_id") or 0),
            student_name=str(meta.get("student_name") or ""),
            klass=str(meta.get("klass") or ""),
            variant_num=str(meta.get("variant_num") or ""),
            test_date=str(meta.get("test_date") or ""),
            drafts_by_task={int(key): value for key, value in drafts.items()},
        )
    except Exception as exc:  # noqa: BLE001 — текст ошибки уходит вызывающему
        return str(exc) or exc.__class__.__name__
    return ""


def _student_id_for_job(job: dict, conn: sqlite3.Connection) -> int:
    """id ученика для записи: из ``record`` или по ФИО из метаданных.

    Ученик мог не найтись в момент начала теста (база была занята), и тогда
    в записи остаётся ``student_id = 0``. Без восстановления id запись
    истории потом показывается без ФИО: имя берётся по JOIN с ``students``.
    """
    record = dict(job.get("record") or {})
    student_id = int(record.get("student_id") or 0)
    if student_id:
        return student_id
    meta = dict(job.get("student") or job.get("drafts_meta") or {})
    klass = str(meta.get("klass") or "")
    lname = str(meta.get("lname") or "")
    fname = str(meta.get("fname") or "")
    och = str(meta.get("och") or "")
    if not lname and not fname:
        # Старые записи очереди хранят только ФИО одной строкой.
        parts = str(meta.get("student_name") or "").split()
        if not parts:
            return 0
        lname = parts[0]
        fname = parts[1] if len(parts) > 1 else ""
        och = " ".join(parts[2:])
    if not lname and not fname:
        return 0
    try:
        row = conn.execute(
            "SELECT id FROM students "
            "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
            "AND COALESCE(och, '') = ? LIMIT 1",
            (klass, lname, fname, och),
        ).fetchone()
    except sqlite3.Error:
        return 0
    return int(row[0]) if row else 0


def apply_job(
    db_path: str,
    job: dict,
    *,
    timeout: float = FAST_TIMEOUT,
    keep_on_drafts_failure: bool = False,
) -> tuple[int, int | None]:
    """Записывает результат в базу одной транзакцией.

    Возвращает ``(id записи, стадия растения)``. Бросает исключение, если
    база занята или недоступна: вызывающий тогда кладёт запись в очередь.

    При ``keep_on_drafts_failure=True`` (режим фоновой досылки) неудачная
    запись черновиков возбуждает :class:`DraftsNotSaved`: запись уже в базе,
    и вызывающий обязан оставить файл очереди, чтобы не потерять рисунки.
    """
    record = dict(job.get("record") or {})
    data_dir = str(job.get("data_dir") or "")
    utils = Utils(data_dir) if data_dir else None
    conn = db_pool.get_connection(db_path, timeout=timeout)
    test_id = 0
    plant_stage: int | None = None
    try:
        if conn.in_transaction:
            conn.rollback()
        # Если ученик не был найден при старте теста (база была занята),
        # восстанавливаем id по ФИО: иначе запись истории останется без имени,
        # а навыки, ошибки и растение не попадут в его карточку.
        resolved_id = _student_id_for_job(job, conn)
        if resolved_id:
            record["student_id"] = resolved_id
            job["record"] = record
            for section in ("skills", "plant"):
                data = dict(job.get(section) or {})
                if data and not int(data.get("student_id") or 0):
                    data["student_id"] = resolved_id
                    job[section] = data
        # Навыки применяются один раз на тест: сбрасываем общий флаг, иначе
        # после неудачной попытки они не обновятся ни здесь, ни в очереди.
        _state.skills_updated_flag = False
        with db_guard.track_write(conn, "Сохранение результата теста"):
            conn.execute("BEGIN IMMEDIATE")

            # Строка students на время сдачи читается один раз: навыки и стадия
            # растения — две колонки одной строки, и брать их двумя запросами
            # (внутри одной транзакции) незачем. Кэш живёт только на этот вызов.
            student_rows: dict[int, tuple | None] = {}

            def student_row(student_id: int) -> tuple | None:
                """(skills, plant_stage) ученика или None, если строки нет."""
                if student_id not in student_rows:
                    try:
                        student_rows[student_id] = conn.execute(
                            "SELECT skills, plant_stage FROM students WHERE id = ?",
                            (int(student_id),),
                        ).fetchone()
                    except sqlite3.Error:
                        # Не прочитали заранее — шаги ниже прочитают сами.
                        student_rows[student_id] = None
                return student_rows[student_id]

            skills = dict(job.get("skills") or {})
            if skills and data_dir:
                skills_student_id = int(skills.get("student_id") or 0)
                row = student_row(skills_student_id) if skills_student_id else None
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
                        student_skills=row[0] if row else None,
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
                finished_at=str(record.get("finished_at") or ""),
                connection=conn,
            )

            mistakes = list(record.get("mistakes") or [])
            if utils is not None:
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
                plant_student_id = int(plant.get("student_id") or 0)
                row = student_row(plant_student_id) if plant_student_id else None
                plant_stage = _plant_step(
                    conn,
                    plant_student_id,
                    int(plant.get("grade") or 0),
                    None if solved is None else int(solved),
                    None if total is None else int(total),
                    plant_stage=row[1] if row else _STAGE_UNREAD,
                )

            if plant:
                _best_effort(conn, "стадия растения", _do_plant)

            teacher_test = dict(job.get("teacher_test") or {})
            if teacher_test and test_id:

                def _send_teacher_notice() -> None:
                    notice_student_id = int(record.get("student_id") or 0)
                    if notice_student_id <= 0:
                        return
                    tasks_count = len(record.get("tasks") or {})
                    insert_teacher_result_notice(
                        conn,
                        student_id=notice_student_id,
                        test_id=test_id,
                        title=str(teacher_test.get("title") or ""),
                        score=int(record.get("total_score") or 0),
                        total=tasks_count
                        or int(record.get("total_score") or 0),
                        grade=int(record.get("grade") or 0),
                    )

                _best_effort(conn, "письмо учителю", _send_teacher_notice)

            text = str(job.get("log") or "")
            conn.commit()
            # Собственная фиксация не видна кэшу до чужой: сдача меняет
            # skills/avg/level/plant_stage ученика — набор сбрасываем сразу.
            ref_cache.invalidate(db_path)
    except Exception:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        _state.skills_updated_flag = False
        raise

    # Журнал и ошибки пишутся в отдельную logs.db своей транзакцией: сбой
    # журнала не отменяет уже сохранённый результат и не держит основную
    # базу, пока идёт запись служебных строк.
    if utils is not None:
        if mistakes:
            try:
                utils.oshibki_many(mistakes)
            except Exception as exc:  # noqa: BLE001 — журнал не обязателен
                print(f"[result_queue] ошибки: {exc}")
        if text:
            try:
                utils.filelog(text)
            except Exception as exc:  # noqa: BLE001 — журнал не обязателен
                print(f"[result_queue] журнал: {exc}")

    # Черновики — отдельной транзакцией и в своей базе: их потеря не должна
    # отменять уже сохранённый результат.
    drafts = dict(job.get("drafts") or {})
    if drafts and test_id:
        error = save_job_drafts(job, test_id, data_dir=data_dir)
        if error:
            if keep_on_drafts_failure:
                raise DraftsNotSaved(test_id, error)
            _log(f"черновики не сохранены: {error}")
    return test_id, plant_stage


def _saved_test_id(db_path: str, uid: str) -> int | None:
    """id уже вставленной записи с этим ключом; ``None`` — записи нет.

    Нужно на случай, когда ``commit`` прошёл на сервере, а программа не
    дождалась ответа и отправила запись в очередь: повторно не вставляем.
    """
    if not uid:
        return None
    try:
        return test_history_repo.find_by_client_uid(db_path, uid)
    except sqlite3.Error:
        return None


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


def _flush_folder(
    folder: str,
    data_dir: str,
    db_path: str,
    *,
    batch: int = BATCH,
    shared: bool = False,
) -> int:
    """Применяет записи из одной папки. Возвращает число сохранённых."""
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

        job_dir = os.path.abspath(str(job.get("data_dir") or ""))
        if shared:
            # Общая очередь лежит рядом с базой, поэтому путь из файла
            # может быть сетевым путём ученика (``Z:\...``). Для писателя
            # он не имеет смысла: все операции должны идти в его папку.
            if job_dir:
                job["source_data_dir"] = job_dir
            job["data_dir"] = target
        elif job_dir and job_dir != target:
            # Локальная запись сделана для другой папки данных: не смешиваем
            # школы.
            try:
                atomic_write_text(path, json.dumps(job, ensure_ascii=False, indent=1))
            finally:
                _drop(claim)
            continue

        uid = str(job.get("uid") or "")
        try:
            saved_id = _saved_test_id(db_path, uid)
            if saved_id is not None:
                # Результат уже в базе: прошлая попытка оборвалась на
                # черновиках — досылаем только их.
                error = save_job_drafts(job, saved_id)
                if error:
                    raise DraftsNotSaved(saved_id, error)
                _log("результат уже был записан, файл удалён")
                _drop(claim)
                continue
            apply_job(
                db_path,
                job,
                timeout=FLUSH_TIMEOUT,
                keep_on_drafts_failure=True,
            )
        except DraftsNotSaved as exc:
            # Удалять файл нельзя: рисунки ещё не в базе. Оставляем запись в
            # очереди, следующий проход досылает только черновики.
            job["attempts"] = int(job.get("attempts") or 0) + 1
            job["last_error"] = str(exc)
            job["last_error_at"] = time.time()
            age = time.time() - float(job.get("created") or 0)
            if age > DROP_AFTER_SECONDS:
                _save_claim(claim, job)
                if _quarantine(
                    claim, "черновики так и не сохранились", folder
                ) is None:
                    _return_to_queue(path, claim, job)
                continue
            _log_failure(exc)
            _return_to_queue(path, claim, job)
            continue
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            job["attempts"] = int(job.get("attempts") or 0) + 1
            job["last_error"] = str(exc) or exc.__class__.__name__
            job["last_error_at"] = time.time()
            age = time.time() - float(job.get("created") or 0)
            if age > DROP_AFTER_SECONDS:
                _log(f"запись старше месяца убрана в карантин: {exc}")
                _save_claim(claim, job)
                if _quarantine(claim, "запись старше месяца", folder) is None:
                    _return_to_queue(path, claim, job)
                continue
            _log_failure(exc)
            _return_to_queue(path, claim, job)
            # Ждём следующего раза: база занята, остальные файлы тоже не пройдут.
            break
        else:
            _drop(claim)
            done += 1
    if done:
        _log(f"дослано записей: {done}")
    return done


def flush(
    data_dir: str, db_path: str, *, batch: int = BATCH
) -> int:
    """Досылает локальную очередь этого компьютера."""
    return _flush_folder(local_dir(), data_dir, db_path, batch=batch)


def flush_inbox(
    data_dir: str, db_path: str, *, batch: int = BATCH
) -> int:
    """Досылает общую очередь писателя."""
    return _flush_folder(
        inbox_dir(data_dir), data_dir, db_path, batch=batch, shared=True
    )


def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _file_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _as_float(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _entry_from_job(job: dict, path: str, *, quarantined: bool) -> QueueEntry:
    """Разбирает запись очереди в строку для страницы админки."""
    # В старых записях очереди сведения об ученике лежали только в
    # drafts_meta (и только при наличии черновиков) — читаем их как запасной
    # вариант, чтобы уже созданные файлы не показывались без ФИО.
    meta = dict(job.get("student") or job.get("drafts_meta") or {})
    record = dict(job.get("record") or {})
    error = str(job.get("last_error") or "")
    if quarantined:
        status = STATUS_QUARANTINE
    elif error:
        status = STATUS_ERROR
    else:
        status = STATUS_WAITING
    return QueueEntry(
        uid=str(job.get("uid") or ""),
        path=path,
        created=_as_float(job.get("created")),
        status=status,
        attempts=_as_int(job.get("attempts")),
        student_name=str(meta.get("student_name") or ""),
        klass=str(meta.get("klass") or ""),
        variant=str(meta.get("variant_num") or record.get("explicit_id") or ""),
        test_date=str(meta.get("test_date") or record.get("test_date") or ""),
        error=error,
        size=_file_size(path),
        quarantined=quarantined,
        student_id=int(meta.get("student_id") or record.get("student_id") or 0),
        computer_name=str(record.get("computer_name") or ""),
    )


def _fill_student_names(entries: list[QueueEntry], root: str) -> list[QueueEntry]:
    """Дополняет старые записи очереди ФИО и классом из базы.

    До появления поля ``student`` сведения об ученике попадали в файл только
    вместе с черновиками. Если база сейчас доступна, имя можно взять по
    сохранённому ``student_id``. Занятость базы ничего не ломает: строка
    просто останется без имени, как и раньше.
    """
    missing = {
        entry.student_id
        for entry in entries
        if entry.student_id and not entry.student_name
    }
    db_path = os.path.join(root, "database.db") if root else ""
    if not missing or not db_path or not os.path.exists(db_path):
        return entries
    try:
        with db_pool.read_connection(db_path, timeout=0.5) as conn:
            placeholders = ",".join("?" for _ in missing)
            rows = conn.execute(
                "SELECT id, lname, fname, och, COALESCE(klass, '') FROM students "
                f"WHERE id IN ({placeholders})",
                tuple(missing),
            ).fetchall()
    except sqlite3.Error:
        return entries
    found = {
        int(row[0]): (f"{row[1]} {row[2]} {row[3]}".strip(), str(row[4] or ""))
        for row in rows
    }
    return [
        replace(
            entry,
            student_name=found[entry.student_id][0],
            klass=entry.klass or found[entry.student_id][1],
        )
        if not entry.student_name and entry.student_id in found
        else entry
        for entry in entries
    ]


def list_queue(data_dir: str | None = None) -> list[QueueEntry]:
    """Записи очереди и карантина, старые сверху.

    Только чтение: файлы не захватываются и не меняются, поэтому страница
    админки может смотреть очередь, пока фон досылает её же.
    """
    result: list[QueueEntry] = []
    folders: list[tuple[str, bool]] = [
        (local_dir(), False),
        (quarantine_dir(), True),
    ]
    root = data_dir or str(getattr(_state, "filepath", "") or "")
    if root:
        inbox = inbox_dir(root)
        folders.append((inbox, False))
        folders.append((os.path.join(inbox, _QUARANTINE_DIR), True))
    for folder, quarantined in folders:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            # Захваченные записи (``.json.claim``) в списке не показываем:
            # их прямо сейчас обрабатывает фон.
            if not name.endswith(_SUFFIX) or name.endswith(_CLAIM_SUFFIX):
                continue
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            try:
                job = _read(path)
            except (OSError, ValueError):
                # Битую запись всё равно показываем: о ней надо знать.
                result.append(
                    QueueEntry(
                        uid="",
                        path=path,
                        created=_file_mtime(path),
                        status=STATUS_ERROR,
                        attempts=0,
                        student_name="",
                        klass="",
                        variant="",
                        test_date="",
                        error="запись повреждена (не читается JSON)",
                        size=_file_size(path),
                        quarantined=quarantined,
                    )
                )
                continue
            result.append(_entry_from_job(job, path, quarantined=quarantined))
    result.sort(key=lambda item: item.created)
    return _fill_student_names(result, root)


def send_now(
    path: str,
    data_dir: str,
    db_path: str,
    *,
    timeout: float = FLUSH_TIMEOUT,
) -> tuple[bool, str]:
    """Пытается дослать одну запись прямо сейчас.

    Возвращает ``(успех, текст ошибки)``. При неудаче запись остаётся на
    месте (в карантине — в карантине) и получает ``last_error`` с причиной:
    страница админки показывает его как «Последняя ошибка».
    """
    if not path or not os.path.isfile(path):
        return False, "запись не найдена"
    target = os.path.abspath(data_dir)
    claim = _claim(path)
    if claim is None:
        return False, "запись занята другой копией программы"
    try:
        job = _read(claim)
    except (OSError, ValueError) as exc:
        _drop(claim)
        return False, f"запись повреждена: {exc}"

    try:
        job_dir = str(job.get("data_dir") or "")
        if job_dir and os.path.abspath(job_dir) != target:
            # Запись сделана для другой папки данных: не смешиваем школы.
            # Причину сохраняем: страница админки показывает её учителю.
            job["last_error"] = "запись сделана для другой папки данных"
            job["last_error_at"] = time.time()
            _return_to_queue(path, claim, job)
            return False, job["last_error"]

        uid = str(job.get("uid") or "")
        saved_id = _saved_test_id(db_path, uid)
        if saved_id is not None:
            # Результат уже в базе: досылаем только черновики.
            error = save_job_drafts(job, saved_id)
            if error:
                raise DraftsNotSaved(saved_id, error)
        else:
            apply_job(db_path, job, timeout=timeout, keep_on_drafts_failure=True)
    except Exception as exc:  # noqa: BLE001 — причину показываем учителю
        job["attempts"] = _as_int(job.get("attempts")) + 1
        job["last_error"] = str(exc) or exc.__class__.__name__
        job["last_error_at"] = time.time()
        _return_to_queue(path, claim, job)
        return False, str(job["last_error"])

    _drop(claim)
    return True, ""


def send_all(data_dir: str, db_path: str) -> tuple[int, int]:
    """Пробует дослать всё из очереди и карантина.

    Возвращает ``(отправлено, с ошибкой)``.
    """
    sent = 0
    failed = 0
    for entry in list_queue():
        ok, _error = send_now(entry.path, data_dir, db_path)
        if ok:
            sent += 1
        else:
            failed += 1
    return sent, failed



def _upload_local_to_inbox(data_dir: str) -> int:
    """Переносит локальные записи в общую очередь.

    Нужно, когда сеть вернулась, а эта копия не является писателем. После
    успешного переноса запись увидит любой писатель школы.
    """
    folder = local_dir()
    if not os.path.isdir(folder):
        return 0
    target = os.path.abspath(data_dir)
    inbox = inbox_dir(target)
    try:
        os.makedirs(inbox, exist_ok=True)
    except OSError:
        return 0

    moved = 0
    for path in _free_jobs(folder)[:BATCH]:
        claim = _claim(path)
        if claim is None:
            continue
        try:
            job = _read(claim)
        except (OSError, ValueError) as exc:
            _log(f"битая локальная запись удалена: {exc}")
            _drop(claim)
            continue

        job_dir = os.path.abspath(str(job.get("data_dir") or ""))
        if job_dir and job_dir != target:
            # Это очередь другого школьного каталога.
            _return_to_queue(path, claim, job)
            continue

        job["data_dir"] = target
        name = os.path.basename(path)
        if name.endswith(_CLAIM_SUFFIX):
            name = name[: -len(_CLAIM_SUFFIX)]
        target_path = os.path.join(inbox, name)
        try:
            atomic_write_text(
                target_path, json.dumps(job, ensure_ascii=False, indent=1)
            )
        except OSError as exc:
            _log_failure(exc)
            _return_to_queue(path, claim, job)
            continue
        _drop(claim)
        moved += 1
    if moved:
        _log(f"перенесено в общую очередь: {moved}")
    return moved


def start_background(data_dir: str, db_path: str) -> None:
    """Запускает фоновую досылку и выборы писателя.

    Писателем становится ровно одна копия программы. Она забирает общую
    очередь и локальную очередь этого компьютера; остальные только
    переносят локальные записи в общую очередь и ждут.
    """
    global _worker
    if not data_dir or not db_path:
        return
    try:
        from app.version import APP_VERSION

        writer_lease.configure(data_dir, version=APP_VERSION)
    except Exception:  # noqa: BLE001 — писатель не должен мешать запуску
        pass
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


def _repair_missing_students(data_dir: str) -> None:
    """Периодически возвращает ФИО записям, сохранённым старыми копиями.

    Старые копии на компьютерах учеников нельзя обновить мгновенно: они
    продолжают писать ``student_id = 0``, когда база занята. Писатель —
    единственный, кто может безопасно исправить такие строки.
    """
    global _last_repair
    now = time.monotonic()
    if now - _last_repair < REPAIR_INTERVAL_SECONDS:
        return
    _last_repair = now
    try:
        from app.core import history_repair

        repaired = history_repair.repair_missing_students(data_dir, timeout=2.0)
        if repaired:
            _log(f"восстановлено записей без ФИО: {len(repaired)}")
    except Exception as exc:  # noqa: BLE001 — фон не должен падать
        _log(f"починка записей без ФИО: {exc}")


def _loop() -> None:
    while True:
        worker = _worker
        if worker is None:
            return
        data_dir = worker["data_dir"]
        db_path = worker["db_path"]
        try:
            if writer_lease.is_writer():
                flush_inbox(data_dir, db_path)
                flush(data_dir, db_path)
                _repair_missing_students(data_dir)
            else:
                # Пока мы не писатель, результаты остаются в общей очереди,
                # а локальные записи переносим туда: их применит владелец.
                _upload_local_to_inbox(data_dir)
                writer_lease.try_acquire()
        except Exception as exc:  # noqa: BLE001 — фон не должен падать
            _log(f"фоновая досылка: {exc}")
        finally:
            try:
                # Не держим соединение с сетевой папкой в фоновом потоке.
                db_pool.close_connection(db_path)
            except Exception:  # noqa: BLE001
                pass
        # Писатель проверяет очередь часто; остальные не так часто, чтобы
        # не дёргать сетевую папку и не мешать writer.lock.
        hold = 2.0 if writer_lease.is_writer() else RETRY_SECONDS
        worker["event"].wait(hold)
        worker["event"].clear()


__all__ = [
    "FAST_TIMEOUT",
    "FLUSH_TIMEOUT",
    "STATUS_ERROR",
    "STATUS_QUARANTINE",
    "STATUS_WAITING",
    "DraftsNotSaved",
    "QueueEntry",
    "apply_job",
    "enqueue",
    "flush",
    "flush_inbox",
    "inbox_dir",
    "list_queue",
    "local_dir",
    "make_job",
    "notify",
    "pending",
    "quarantine_dir",
    "save_job_drafts",
    "send_all",
    "send_now",
    "start_background",
]