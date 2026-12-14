#!/usr/bin/env python3
"""Собирает демонстрационную базу для постов сообщества.

Источник — ``fle13112026/`` (только чтение). Скрипт копирует базу в
``community/demo/base`` и заменяет всё, что может выдать реальную школу:
ФИО учеников, название школы, имена компьютеров, переписку и журнал
приложения. Остальные данные (задания, результаты, навыки) сохраняются,
поэтому графики и отчёты выглядят живыми.

Запуск::

    python tools/community/make_demo_base.py

Повторный запуск пересобирает папку с нуля. Результат — база, на которой
можно безопасно делать скриншоты: в ней нет настоящих имён.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from app.core import settings_repo  # noqa: E402
from app.core.workspace import NEW_WORKSPACE_UI_DEFAULTS  # noqa: E402

SOURCE_DIR = os.path.join(ROOT, "fle13112026")
SOURCE_DB = os.path.join(SOURCE_DIR, "database.db")
TARGET_DIR = os.path.join(ROOT, "community", "demo", "base")
TARGET_DB = os.path.join(TARGET_DIR, "database.db")
REPORT = os.path.join(ROOT, "community", "demo", "build_report.txt")

DEMO_SCHOOL = "Демо-школа № 7"
DEMO_PASSWORD = "demo2026"

# Имена вымышленные, совпадения с реальными людьми случайны.
SURNAMES_M = [
    "Абрамов", "Белов", "Верещагин", "Гордеев", "Дроздов", "Ершов",
    "Жуков", "Зайцев", "Ильин", "Королёв", "Лебедев", "Мельников",
    "Носов", "Орлов", "Панкратов", "Романов", "Соколов", "Тихонов",
    "Ушаков", "Фомин", "Хромов", "Царёв", "Чернов", "Шилов",
    "Щербаков", "Юдин", "Яковлев", "Аверин", "Бирюков", "Власов",
    "Гаврилов", "Дементьев", "Ефимов", "Зимин", "Исаев", "Кузьмин",
    "Лапин", "Морозов", "Наумов", "Осипов", "Петухов", "Рябов",
    "Смирнов", "Трофимов", "Фролов", "Цветков", "Чесноков", "Шестаков",
    "Щукин", "Юрин", "Яшин", "Акимов", "Богданов", "Воронов",
    "Гусев", "Дьяконов", "Ерохин", "Зотов", "Костин", "Лаврентьев",
]

SURNAMES_F = [
    "Абрамова", "Белова", "Верещагина", "Гордеева", "Дроздова", "Ершова",
    "Жукова", "Зайцева", "Ильина", "Королёва", "Лебедева", "Мельникова",
    "Носова", "Орлова", "Панкратова", "Романова", "Соколова", "Тихонова",
    "Ушакова", "Фомина", "Хромова", "Царёва", "Чернова", "Шилова",
    "Щербакова", "Юдина", "Яковлева", "Аверина", "Бирюкова", "Власова",
    "Гаврилова", "Дементьева", "Ефимова", "Зимина", "Исаева", "Кузьмина",
    "Лапина", "Морозова", "Наумова", "Осипова", "Петухова", "Рябова",
    "Смирнова", "Трофимова", "Фролова", "Цветкова", "Чеснокова", "Шестакова",
    "Щукина", "Юрина", "Яшина", "Акимова", "Богданова", "Воронова",
    "Гусева", "Дьяконова", "Ерохина", "Зотова", "Костина", "Лаврентьева",
]

NAMES_M = [
    "Александр", "Алексей", "Андрей", "Артём", "Борис", "Вадим",
    "Василий", "Виктор", "Владимир", "Глеб", "Денис", "Дмитрий",
    "Егор", "Иван", "Игорь", "Кирилл", "Константин", "Лев",
    "Максим", "Марк", "Михаил", "Никита", "Николай", "Олег",
    "Павел", "Пётр", "Роман", "Сергей", "Степан", "Тимофей",
]

NAMES_F = [
    "Александра", "Алина", "Алиса", "Анна", "Арина", "Валерия",
    "Варвара", "Вера", "Виктория", "Дарья", "Диана", "Ева",
    "Екатерина", "Елена", "Елизавета", "Жанна", "Злата", "Ирина",
    "Кира", "Ксения", "Лидия", "Любовь", "Маргарита", "Марина",
    "Мария", "Милана", "Надежда", "Наталья", "Оксана", "Полина",
    "Софья", "Таисия", "Татьяна", "Ульяна", "Юлия", "Яна",
]

PATRONYMICS_M = [
    "Александрович", "Алексеевич", "Андреевич", "Артёмович", "Борисович",
    "Вадимович", "Васильевич", "Викторович", "Владимирович", "Геннадьевич",
    "Денисович", "Дмитриевич", "Евгеньевич", "Иванович", "Игоревич",
    "Кириллович", "Константинович", "Леонидович", "Максимович",
    "Михайлович", "Никитич", "Николаевич", "Олегович", "Павлович",
    "Петрович", "Романович", "Сергеевич", "Степанович", "Тимофеевич",
    "Фёдорович",
]

PATRONYMICS_F = [
    "Александровна", "Алексеевна", "Андреевна", "Артёмовна", "Борисовна",
    "Вадимовна", "Васильевна", "Викторовна", "Владимировна", "Геннадьевна",
    "Денисовна", "Дмитриевна", "Евгеньевна", "Ивановна", "Игоревна",
    "Кирилловна", "Константиновна", "Леонидовна", "Максимовна",
    "Михайловна", "Никитична", "Николаевна", "Олеговна", "Павловна",
    "Петровна", "Романовна", "Сергеевна", "Степановна", "Тимофеевна",
    "Фёдоровна",
]

COMPUTER_NAMES = [
    "Кабинет 1", "Кабинет 2", "Кабинет 3", "Кабинет 4",
    "Кабинет 5", "Кабинет 6", "Кабинет 7", "Кабинет 8",
    "Кабинет 9", "Ноутбук 1", "Ноутбук 2",
]

PLANT_NAMES = [
    "Фикус", "Монстера", "Драцена", "Кактус", "Ромашка",
    "Орхидея", "Папоротник", "Бегония", "Толстянка", "Хлорофитум",
]

DEMO_MESSAGES = [
    ("teacher", "Молодец, что разобрал задание 5. На следующей неделе "
                "напомню про шины — потренируйся на тренировке."),
    ("student", "Спасибо! А можно ещё раз объяснить, почему в задании 8 "
                "столько памяти? Я понял про биты, а дальше путаюсь."),
    ("teacher", "Конечно. Приходи на консультацию в четверг после уроков, "
                "разберём на доске. Возьми черновик с прошлого теста."),
    ("student", "Хорошо, буду. А ещё хочу попробовать сложный вариант, "
                "но боюсь, что оценка испортится."),
    ("teacher", "Сложный вариант пишется в тренировку: в журнал он не идёт. "
                "Оценка не меняется, а ошибки можно разобрать спокойно."),
    ("student", "Тогда попробую в субботу. Спасибо!"),
]


def _pick_names(count: int, rng: random.Random) -> list[tuple[str, str, str]]:
    """Возвращает ``count`` уникальных вымышленных ФИО (фамилия, имя, отчество)."""
    seen: set[tuple[str, str, str]] = set()
    result: list[tuple[str, str, str]] = []
    while len(result) < count:
        if rng.random() < 0.5:
            item = (rng.choice(SURNAMES_M), rng.choice(NAMES_M),
                    rng.choice(PATRONYMICS_M))
        else:
            item = (rng.choice(SURNAMES_F), rng.choice(NAMES_F),
                    rng.choice(PATRONYMICS_F))
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def _copy_source() -> None:
    if not os.path.isfile(SOURCE_DB):
        raise SystemExit(f"нет исходной базы: {SOURCE_DB}")
    if os.path.isdir(TARGET_DIR):
        shutil.rmtree(TARGET_DIR)
    os.makedirs(TARGET_DIR, exist_ok=True)
    shutil.copy2(SOURCE_DB, TARGET_DB)
    for name in ("subject.json", "logo.png"):
        source = os.path.join(SOURCE_DIR, name)
        if os.path.isfile(source):
            shutil.copy2(source, os.path.join(TARGET_DIR, name))
    # Картинки заданий и теория нужны для скриншотов: без них разбор
    # теста и тренировка выглядят пустыми. Раскладка бывает «numbered»
    # (папки 1..N в корне) и «tasks» (подпапка tasks).
    for name in os.listdir(SOURCE_DIR):
        if name.isdigit() and os.path.isdir(os.path.join(SOURCE_DIR, name)):
            shutil.copytree(
                os.path.join(SOURCE_DIR, name),
                os.path.join(TARGET_DIR, name),
            )
    for name in ("tasks", "teoriya"):
        source = os.path.join(SOURCE_DIR, name)
        if os.path.isdir(source):
            shutil.copytree(source, os.path.join(TARGET_DIR, name))


def _anonymize(conn: sqlite3.Connection) -> dict[str, int]:
    rng = random.Random(20261214)
    rows = conn.execute("select id from students order by id").fetchall()
    names = _pick_names(len(rows), rng)
    for (student_id,), (surname, name, patronymic) in zip(rows, names):
        conn.execute(
            "update students set lname = ?, fname = ?, och = ?, school = ? "
            "where id = ?",
            (surname, name, patronymic, DEMO_SCHOOL, student_id),
        )
    students = len(rows)

    computers = conn.execute(
        "select distinct computer_name from test_history "
        "where computer_name is not null and computer_name <> ''"
    ).fetchall()
    for index, (old, ) in enumerate(computers):
        new = f"DEMO-PC-{index + 1:02d}"
        conn.execute(
            "update test_history set computer_name = ? where computer_name = ?",
            (new, old),
        )

    conn.execute("delete from computer_names")
    for index, title in enumerate(COMPUTER_NAMES):
        conn.execute(
            "insert into computer_names(computer_name, display_name, updated_at) "
            "values (?, ?, ?)",
            (f"DEMO-PC-{index + 1:02d}", title,
             time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
    # Верхняя сводка показывает имя этого компьютера. Машина, на которой
    # собирают базу, в кадр попадать не должна — подменяем её на «Кабинет 1».
    host = os.environ.get("COMPUTERNAME") or ""
    if host:
        conn.execute(
            "insert or replace into computer_names("
            "computer_name, display_name, updated_at) values (?, ?, ?)",
            (host, COMPUTER_NAMES[0], time.strftime("%Y-%m-%dT%H:%M:%S")),
        )

    conn.execute("delete from messages")
    conn.execute("delete from app_log")
    _anonymize_cabinet_prefs(conn)

    return {"students": students, "computers": len(computers)}


def _anonymize_cabinet_prefs(conn: sqlite3.Connection) -> None:
    """Названия растений в кабинете могли быть именами людей — заменяем."""
    row = conn.execute(
        "select value from settings where key = 'cabinet_prefs'"
    ).fetchone()
    if not row or not row[0]:
        return
    try:
        data = json.loads(row[0])
    except (TypeError, ValueError):
        return
    rng = random.Random(7)
    students = data.get("students") if isinstance(data, dict) else None
    if isinstance(students, dict):
        for prefs in students.values():
            if isinstance(prefs, dict) and prefs.get("plant_name"):
                prefs["plant_name"] = rng.choice(PLANT_NAMES)
    conn.execute(
        "update settings set value = ? where key = 'cabinet_prefs'",
        (json.dumps(data, ensure_ascii=False),),
    )


def _seed_demo_messages(conn: sqlite3.Connection) -> int:
    """Короткая переписка учителя и ученика — для скриншота кабинета."""
    row = conn.execute(
        "select student_id, count(*) n from test_history "
        "where blocked = 0 group by student_id order by n desc limit 1"
    ).fetchone()
    if row is None:
        return 0
    student_id = row[0]
    base = time.time() - 4 * 24 * 3600
    for index, (sender, text) in enumerate(DEMO_MESSAGES):
        conn.execute(
            "insert into messages(sender_type, sender_id, student_id, "
            "message_text, timestamp, is_read, task_image, reply_to_message_id) "
            "values (?, ?, ?, ?, ?, 1, null, null)",
            (sender, student_id if sender == "student" else None,
             student_id, text,
             time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(base + index * 3600))),
        )
    return student_id


def main() -> int:
    _copy_source()
    conn = sqlite3.connect(TARGET_DB)
    try:
        stats = _anonymize(conn)
        student_id = _seed_demo_messages(conn)
        conn.commit()
    finally:
        conn.close()

    settings_repo.set_settings(
        TARGET_DIR,
        {
            "current_school": DEMO_SCHOOL,
            "organization_name": DEMO_SCHOOL,
            "subject_name": "Информатика",
            **{key: str(value) for key, value in NEW_WORKSPACE_UI_DEFAULTS.items()},
        },
    )
    settings_repo.set_admin_password(TARGET_DIR, DEMO_PASSWORD)

    conn = sqlite3.connect(TARGET_DB)
    try:
        # Контрольная проверка: ни одна строка не должна остаться со старой
        # школой, а переписка должна состоять только из демонстрационной.
        leftover = conn.execute(
            "select count(*) from students where school <> ?", (DEMO_SCHOOL,)
        ).fetchone()[0]
        messages = conn.execute("select count(*) from messages").fetchone()[0]
    finally:
        conn.close()
    if leftover:
        raise SystemExit(f"в базе осталось {leftover} учеников со старой школой")

    report = [
        f"база: {TARGET_DB}",
        f"учеников: {stats['students']} (школа заменена у всех)",
        f"компьютеров: {stats['computers']}",
        f"школа: {DEMO_SCHOOL}",
        f"пароль администратора: {DEMO_PASSWORD}",
        f"сообщений: {messages} (ученик id={student_id})",
        "оформление: светлая тема, эффекты выключены",
    ]
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(report) + "\n")

    print(f"demo base -> {TARGET_DB}")
    print(f"students={stats['students']} computers={stats['computers']} "
          f"messages={messages}")
    print(f"report -> {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
