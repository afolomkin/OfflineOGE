#!/usr/bin/env python3
"""Стенд скриншотов для постов сообщества.

Работает на демонстрационной базе ``community/demo/base`` (её собирает
``tools/community/make_demo_base.py``). Настоящих учеников в кадр не
попадает: в базе только вымышленные имена.

Запуск::

    python tools/community/shots.py                # все кадры
    python tools/community/shots.py --list
    python tools/community/shots.py main review    # только выбранные
    python tools/community/shots.py --width 1600 --height 1000

Кадры складываются в ``community/assets``. Размер задаётся в логических
пикселях: при масштабе Windows 125% PNG получится в 1,25 раза больше.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("OFFLINEOGE_NO_UPDATE", "1")
# В кадр не должно попасть имя рабочей машины: верхняя сводка показывает
# системное имя, если для него нет переименования. В демо-базе DEMO-PC-01
# назван «Кабинет 1», поэтому подменяем переменную до старта Qt.
os.environ["COMPUTERNAME"] = "DEMO-PC-01"
# Локальные данные (недавние ученики, тема оформления) тоже отдельные:
# иначе в кадр попадут имена, набранные на рабочем компьютере.
DEMO_LOCAL = os.path.join(ROOT, "community", "demo", "local")
os.environ["LOCALAPPDATA"] = DEMO_LOCAL

BASE = os.path.join(ROOT, "community", "demo", "base")
OUT = os.path.join(ROOT, "community", "assets")

DEFAULT_WIDTH = 1600
DEFAULT_HEIGHT = 1000


def _require_base() -> None:
    if not os.path.isfile(os.path.join(BASE, "database.db")):
        raise SystemExit(
            "нет демонстрационной базы: сначала запустите "
            "python tools/community/make_demo_base.py"
        )


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{os.path.join(BASE, 'database.db')}?mode=ro",
                           uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _primary_class(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "select klass, count(*) n from students where academic_year = "
        "(select value from settings where key = 'current_academic_year') "
        "group by klass order by n desc limit 1"
    ).fetchone()
    return row["klass"] if row else ""


def _seed_recent_students(conn: sqlite3.Connection) -> None:
    """Кладёт в локальную папку стенда двух демо-учеников.

    Полоска «Недавние на этом компьютере» читает файл из ``LOCALAPPDATA``:
    без подмены в кадр попадут имена с рабочего компьютера.
    """
    rows = conn.execute(
        "select lname, fname, och, klass from students "
        "where academic_year = "
        "(select value from settings where key = 'current_academic_year') "
        "order by lname limit 40"
    ).fetchall()
    recent: list[dict] = []
    surnames: set[str] = set()
    for row in rows:
        surname = str(row["lname"] or "")
        if surname in surnames:
            continue
        surnames.add(surname)
        recent.append(
            {
                "klass": str(row["klass"] or ""),
                "lname": surname,
                "fname": str(row["fname"] or ""),
                "och": str(row["och"] or ""),
            }
        )
        if len(recent) >= 2:
            break
    folder = os.path.join(DEMO_LOCAL, "OfflineOGE")
    os.makedirs(folder, exist_ok=True)
    with open(
        os.path.join(folder, "recent_students.json"), "w", encoding="utf-8"
    ) as handle:
        json.dump(recent, handle, ensure_ascii=False, indent=2)


def _school_period(conn: sqlite3.Connection) -> tuple[str, str]:
    """Учебный год из настроек, но не дальше сегодняшнего дня."""
    values = {
        row["key"]: row["value"]
        for row in conn.execute(
            "select key, value from settings where key in "
            "('graph_start_date', 'graph_end_date')"
        )
    }
    start = str(values.get("graph_start_date") or "")
    end = str(values.get("graph_end_date") or "")
    today = time.strftime("%Y-%m-%d")
    if end and end > today:
        end = today
    return start, end


def _pick_case(conn: sqlite3.Connection):
    """Ученик и свежий тест с 4–6 ошибками: его интересно разбирать."""
    rows = conn.execute(
        "select t.*, s.lname, s.fname, s.och, s.klass, s.plant_stage "
        "from test_history t join students s on s.id = t.student_id "
        "where t.blocked = 0 and s.academic_year = "
        "(select value from settings where key = 'current_academic_year') "
        "order by t.test_date desc limit 400"
    ).fetchall()
    fallback = None
    chosen = None
    for row in rows:
        try:
            tasks = json.loads(row["tasks"] or "{}")
        except (TypeError, ValueError):
            continue
        wrong = sum(
            1 for slot in tasks.values()
            if isinstance(slot, dict) and not int(slot.get("is_solved", 0) or 0)
        )
        if fallback is None:
            fallback = row
        if 4 <= wrong <= 6:
            chosen = row
            break
    if chosen is None:
        chosen = fallback
    if chosen is None:
        raise SystemExit("в демо-базе нет тестов")
    student = {
        "id": chosen["student_id"],
        "lname": chosen["lname"],
        "fname": chosen["fname"],
        "och": chosen["och"],
        "klass": chosen["klass"],
        "plant_stage": chosen["plant_stage"],
    }
    return student, chosen


# --------------------------------------------------------------------- boot
class _Env:
    app = None
    width = DEFAULT_WIDTH
    height = DEFAULT_HEIGHT
    student = None
    test = None


def _pump(seconds: float = 2.0) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        _Env.app.processEvents()
        time.sleep(0.02)


def _fit(widget) -> None:
    """Ставит окно ровно в доступную область экрана.

    Главное окно и диалоги сами разворачиваются на весь экран; если просто
    вызвать ``resize``, Qt оставляет пустую полосу. Поэтому сначала снимаем
    максимизацию, потом задаём геометрию.
    """
    from PySide6.QtCore import Qt

    from app.ui_qt.design.widgets import available_geometry

    area = available_geometry(widget)
    width = min(_Env.width, area.width())
    height = min(_Env.height, area.height())
    widget.setWindowState(Qt.WindowNoState)
    widget.setGeometry(0, 0, width, height)


def _save(widget, name: str) -> str:
    from PySide6.QtGui import QColor, QImage, QPainter

    from app.ui_qt.theme import Theme

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{name}.png")
    image = widget.grab().toImage()
    # При масштабе Windows 125% QPixmap хранит физические пиксели, но
    # рисуется в логических. Снимаем DPR, иначе при наложении на фон
    # картинка уменьшается и снизу остаётся пустая полоса.
    image.setDevicePixelRatio(1.0)
    if image.hasAlphaChannel():
        base = QImage(image.size(), QImage.Format_RGB32)
        base.fill(QColor(Theme.BG_BASE))
        painter = QPainter(base)
        painter.drawImage(0, 0, image)
        painter.end()
        image = base
    if not image.save(path):
        raise SystemExit(f"не удалось сохранить {path}")
    print(f"  {name}.png  {image.width()}x{image.height()}")
    return path


def _result_for(row: sqlite3.Row, student: sqlite3.Row):
    """Собирает TestResult из записи журнала — для страницы результата."""
    from app.ui_qt.testing.session import TestResult

    tasks = json.loads(row["tasks"] or "{}")
    numbers = sorted(
        (int(key) for key in tasks if str(key).isdigit())
    )
    scores = [
        1 if int(tasks[str(number)].get("is_solved", 0) or 0) else 0
        for number in numbers
    ]
    wrong = [number for number, score in zip(numbers, scores) if not score]
    duration = str(row["duration"] or "00:00")
    try:
        minutes, seconds = (int(part) for part in duration.split(":"))
    except ValueError:
        minutes, seconds = 0, 0
    fio = " ".join(
        part for part in (student["lname"], student["fname"], student["och"]) if part
    )
    return TestResult(
        grade=int(row["grade"] or 0),
        total_score=int(row["total_score"] or sum(scores)),
        total_tasks=len(numbers),
        time_str=duration,
        scores=scores,
        tasks_payload=tasks,
        drafts={},
        test_id=int(row["id"]),
        compliment="",
        recommendations=[
            f"Разберите задание {number}: похожее задание есть в тренировке."
            for number in wrong[:3]
        ],
        theory_available=True,
        student_id=int(student["id"]),
        student_fio=fio,
        klass=str(student["klass"] or ""),
        variant=str(row["id"])[-2:],
        test_date=str(row["test_date"] or ""),
        duration_seconds=minutes * 60 + seconds,
        theory_total=int(row["theory_total"] or 0),
        plant_stage=int(student["plant_stage"] or 0),
        level=0,
        images=[
            str(tasks[str(number)].get("image", ""))
            for number in numbers
        ],
        correct_answers=[],
        per_task_seconds=[],
        theory_used={},
    )


# ------------------------------------------------------------------- shots
SHOTS: dict[str, tuple[str, object]] = {}


def shot(name: str, title: str):
    def register(func):
        SHOTS[name] = (title, func)
        return func

    return register


@shot("main", "Главная страница программы")
def _shot_main() -> None:
    from app.ui_qt.main_window import MainWindow

    win = MainWindow()
    win.show()
    _pump(3.0)
    _fit(win)
    _pump(1.5)
    _save(win, "main")
    win.close()
    _pump(0.5)


@shot("stats-home", "Центр статистики: обзор")
def _shot_stats_home() -> None:
    from app.ui_qt.stats.window import StatisticsWindow

    win = StatisticsWindow()
    win.show()
    win.navigate("home")
    _pump(3.0)
    _fit(win)
    _pump(1.5)
    _save(win, "stats-home")
    win.close()
    _pump(0.5)


def _stats_section(section: str, name: str) -> None:
    from app.ui_qt.stats.window import StatisticsWindow

    win = StatisticsWindow()
    win.show()
    win.navigate(section)
    _pump(3.5)
    _fit(win)
    _pump(1.5)
    page = win.select(section)
    if page is not None:
        conn = _connect()
        klass = _primary_class(conn)
        start, end = _school_period(conn)
        conn.close()
        combo = getattr(page, "class_combo", None)
        if combo is not None and klass:
            index = combo.findText(klass)
            if index >= 0 and combo.currentIndex() != index:
                combo.setCurrentIndex(index)
                _pump(2.0)
        # Период «последний месяц» на демо-базе часто пустой: ставим учебный
        # год из настроек, иначе отчёт выглядит как «данных нет».
        start_edit = getattr(page, "start_edit", None)
        end_edit = getattr(page, "end_edit", None)
        if start_edit is not None and end_edit is not None and start and end:
            from PySide6.QtCore import QDate

            start_edit.setDate(QDate.fromString(start, "yyyy-MM-dd"))
            end_edit.setDate(QDate.fromString(end, "yyyy-MM-dd"))
            page.refresh()
            _pump(2.5)

        period_sel = getattr(page, "period", None)
        if (
            period_sel is not None
            and hasattr(period_sel, "set_period")
            and start
            and end
        ):
            from datetime import date

            period_sel.set_period(date.fromisoformat(start), date.fromisoformat(end))
            page.refresh()
            _pump(2.5)

        # Некоторые отчёты считаются только по кнопке.
        from PySide6.QtWidgets import QPushButton

        for button in page.findChildren(QPushButton):
            if button.text().strip().startswith("Анализировать"):
                button.click()
                _pump(3.0)
                break
    _save(win, name)
    win.close()
    _pump(0.5)


@shot("parent-meeting", "Отчёт к родительскому собранию")
def _shot_parent_meeting() -> None:
    _stats_section("parent_meeting", "parent-meeting")


@shot("class-stats", "Статистика класса")
def _shot_class_stats() -> None:
    _stats_section("class_stats", "class-stats")


@shot("variants-pick", "Подбор варианта: банк заданий и отобранные задания")
def _shot_variants_pick() -> None:
    from app.ui_qt.editors.teacher_pick import TeacherPickDialog

    dialog = TeacherPickDialog()
    dialog.show()
    _pump(3.0)
    _fit(dialog)
    _pump(1.0)

    # Одно задание кладём в подбор и выделяем его же в банке: справа видно
    # набор, слева — предпросмотр того, что только что добавили.
    same = [
        task for task in dialog.tasks if task.get("task_num_int") == 9
    ] or list(dialog.tasks[:2])
    if same:
        task = same[-1]
        dialog.picked_paths = [task.get("image_path", "")]
        dialog._refresh_pick_view()
        dialog.bank_table.setCurrentCell(dialog.tasks.index(task), 0)
        _pump(1.5)
    _save(dialog, "variants-pick")
    dialog.close()
    _pump(0.5)


@shot("variants-target", "Кому предназначен вариант")
def _shot_variants_target() -> None:
    from app.ui_qt.editors.variant_target import VariantTargetDialog

    dialog = VariantTargetDialog()
    dialog.show()
    _pump(2.0)
    _save(dialog, "variants-target")
    dialog.close()
    _pump(0.5)


@shot("review", "Разбор теста: задание с ошибкой")
def _shot_review() -> None:
    from app.ui_qt.student.test_review import TestReviewDialog

    dialog = TestReviewDialog(
        int(_Env.student["id"]), int(_Env.test["id"]), BASE
    )
    dialog.show()
    _pump(2.0)
    _fit(dialog)
    _pump(1.0)
    dialog._on_select()
    _pump(1.5)
    _save(dialog, "review")
    dialog.close()
    _pump(0.5)


@shot("result", "Страница результата теста")
def _shot_result() -> None:
    from app.ui_qt.testing.result_page import ResultPage

    page = ResultPage(_result_for(_Env.test, _Env.student))
    page.show()
    _pump(2.0)
    _fit(page)
    _pump(1.0)
    _save(page, "result")
    page.close()
    _pump(0.5)


@shot("cabinet", "Кабинет ученика")
def _shot_cabinet() -> None:
    from app.core.student_profile_repo import load_profile
    from app.ui_qt.student.cabinet import StudentProfilePage

    profile = load_profile(int(_Env.student["id"]), BASE)
    page = StudentProfilePage()
    page.set_profile(profile)
    page.show()
    _pump(2.5)
    _fit(page)
    _pump(1.5)
    _save(page, "cabinet")
    page.close()
    _pump(0.5)


@shot("cabinet-plant", "Кабинет ученика: сад растений")
def _shot_cabinet_plant() -> None:
    from PySide6.QtWidgets import QLabel

    from app.core.student_profile_repo import load_profile
    from app.ui_qt.student.cabinet import StudentProfilePage

    profile = load_profile(int(_Env.student["id"]), BASE)
    page = StudentProfilePage()
    page.set_profile(profile)
    page.show()
    _pump(2.5)
    _fit(page)
    _pump(1.5)

    target = None
    for label in page.findChildren(QLabel):
        if label.text().startswith("Сад растений"):
            target = label
            break
    card = target
    while card is not None and type(card).__name__ != "Card":
        card = card.parentWidget()
    if card is not None:
        _save(card, "cabinet-plant")
    else:
        _save(page, "cabinet-plant")
    page.close()
    _pump(0.5)


# -------------------------------------------------------------------- main
def _bootstrap() -> None:
    import app.main_qt as main_qt
    from app.ui_qt.theme_switch import apply_theme

    main_qt.read_set_txt = lambda: BASE
    _Env.app = main_qt._create_app()
    main_qt._bootstrap_state(probe_busy=False)
    # Для публикаций — светлая тема и никаких сезонных украшений.
    apply_theme(_Env.app, "light")
    _pump(0.5)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="имена кадров (по умолчанию все)")
    parser.add_argument("--list", action="store_true", help="показать список кадров")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    args = parser.parse_args(argv)

    if args.list:
        for name, (title, _func) in SHOTS.items():
            print(f"  {name:16} {title}")
        return 0

    _require_base()
    names = args.names or list(SHOTS)
    unknown = [name for name in names if name not in SHOTS]
    if unknown:
        raise SystemExit(f"неизвестные кадры: {', '.join(unknown)}")

    _Env.width = args.width
    _Env.height = args.height
    _bootstrap()

    conn = _connect()
    _Env.student, _Env.test = _pick_case(conn)
    _seed_recent_students(conn)
    conn.close()
    print(
        f"демо-ученик: {_Env.student['lname']} {_Env.student['fname']} "
        f"({_Env.student['klass']}), тест: "
        f"{_Env.test['id'] if _Env.test else 'нет'}"
    )

    for name in names:
        title, func = SHOTS[name]
        print(f"[{name}] {title}")
        try:
            func()
        except Exception as exc:  # noqa: BLE001 — один кадр не должен всё ронять
            print(f"  ошибка: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
