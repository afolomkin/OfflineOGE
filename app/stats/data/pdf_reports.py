"""Генерация PDF-вариантов и домашней работы (reportlab).

Портировано из легаси-панелей: ``app/stats/class_summary.py``
(вариант по проблемам, пакет вариантов) и
``app/skills/student_panel.py`` (PDF домашней работы).
Tk-виджеты заменены на колбэки прогресса.
"""

from __future__ import annotations

import os
from datetime import datetime

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.task_storage import TaskStorage
from app.core.tasks_repository import active_task_filenames


def _setup_font(c: pdf_canvas.Canvas, size: int = 14, bold: bool = False) -> None:
    """Arial из системных шрифтов Windows, иначе Helvetica (как в легаси)."""
    name = "Arial-Bold" if bold else "Arial"
    path = "C:\\Windows\\Fonts\\arialbd.ttf" if bold else "C:\\Windows\\Fonts\\arial.ttf"
    if os.path.exists(path):
        try:
            pdfmetrics.registerFont(TTFont(name, path))
            c.setFont(name, size)
            return
        except Exception:
            pass
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)


def _draw_image(c: pdf_canvas.Canvas, img_path: str, x: float, y: float, draw_w: float) -> float:
    """Рисует изображение, возвращает занятую высоту."""
    img = Image.open(img_path)
    width, height = img.size
    aspect = height / width
    draw_h = draw_w * aspect
    c.drawImage(img_path, x, y - draw_h, width=draw_w, height=draw_h)
    return draw_h


def generate_problem_variant_pdf(
    filepath: str, class_name: str, tasks_to_print: list[tuple[int, str]]
) -> str:
    """PDF «вариант для работы над ошибками».

    ``tasks_to_print`` — список (номер задания, полный путь к картинке).
    Возвращает путь к созданному PDF.
    """
    pdf_path = os.path.join(filepath, "generated_variant.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
    width, height = A4

    _setup_font(c, 14)
    y = height - 50
    c.drawString(50, y, f"Вариант для работы над ошибками (Класс: {class_name})")
    y -= 30

    for task_num, img_path in tasks_to_print:
        if y < 150:
            c.showPage()
            _setup_font(c, 12)
            y = height - 50
        c.drawString(50, y, f"Задание №{task_num}:")
        y -= 20
        try:
            draw_h = _draw_image(c, img_path, 50, y, 500)
            y -= draw_h + 40
            if y < 50:
                c.showPage()
                y = height - 50
        except Exception:
            c.drawString(50, y, f"[Ошибка загрузки изображения: {img_path}]")
            y -= 30
    c.save()
    return pdf_path


def generate_batch_variants(
    filepath: str,
    counts: list[int],
    num_variants: int,
    progress=None,
) -> list[str]:
    """Пакет вариантов: ``counts[i]`` заданий типа i+1 на вариант.

    ``progress(done: float, text: str)`` — колбэк для прогресса.
    Возвращает список путей к созданным PDF.
    """
    import random

    num_tasks = len(counts)
    all_images: list[tuple[int, list[str]]] = []
    current_date = datetime.now().strftime("%d.%m.%Y")

    if progress:
        progress(0.0, "Загрузка изображений...")

    storage = TaskStorage(filepath)
    active_names = active_task_filenames(filepath)
    for task_num in range(1, num_tasks + 1):
        if counts[task_num - 1] == 0:
            continue
        # Выключенные задания в пакет вариантов не попадают.
        images = [
            full
            for name, full in storage.task_files(task_num)
            if (active_names is None or name in active_names)
            and full.lower().endswith((".png", ".jpg", ".jpeg"))
        ]
        if images:
            all_images.append((task_num, images))

    if not all_images:
        return []

    created: list[str] = []
    total_steps = num_variants * 2
    step = 0

    for variant_num in range(1, num_variants + 1):
        random_variant_id = random.randint(100000, 99999999)
        tasks_to_print: list[tuple[int, str]] = []
        for task_num, images_list in all_images:
            need = counts[task_num - 1]
            if need > 0:
                random.shuffle(images_list)
                for img_path in images_list[:need]:
                    tasks_to_print.append((task_num, img_path))

        total_tasks = len(tasks_to_print)
        total_pages = total_tasks // 4 + 1
        pdf_path = os.path.join(filepath, f"variant_{variant_num:02d}.pdf")
        c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
        _width, height = A4
        current_page = 1

        def draw_header() -> None:
            _setup_font(c, 12)
            c.drawString(
                50, height - 30,
                f"Вариант №{random_variant_id} от {current_date}. "
                f"Страница {current_page} из {total_pages}",
            )

        draw_header()
        y = height - 50 - 60

        for task_idx, (t_num, img_path) in enumerate(tasks_to_print):
            if y < 150 or (task_idx > 0 and task_idx % 4 == 0):
                c.showPage()
                current_page += 1
                draw_header()
                y = height - 100
            _setup_font(c, 12)
            c.drawString(50, y, f"Задание №{t_num}:")
            y -= 20
            try:
                draw_h = _draw_image(c, img_path, 50, y, 500)
                y -= draw_h + 40
                if y < 50:
                    c.showPage()
                    current_page += 1
                    draw_header()
                    y = height - 100
            except Exception:
                c.drawString(50, y, f"[Ошибка: {os.path.basename(img_path)}]")
                y -= 30
        c.save()
        created.append(pdf_path)

        step += 1
        if progress:
            progress(step / total_steps, f"Создано {variant_num}/{num_variants} вариантов...")

    return created


def generate_homework_pdf(
    filepath: str,
    student_fio: str,
    tasks_map: list[tuple[int, list[tuple[str, float, str]], str | None]],
) -> str:
    """PDF домашней работы.

    ``tasks_map`` — список кортежей
    ``(номер_задания, [(навык, процент, приоритет), ...], путь_к_картинке|None)``.
    Возвращает путь к созданному PDF.
    """
    safe_name = student_fio.replace(" ", "_")
    pdf_path = os.path.join(filepath, f"homework_{safe_name}.pdf")
    c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
    _width, height = A4

    _setup_font(c, 18, bold=True)
    c.drawString(50, height - 50, "Домашняя работа")
    _setup_font(c, 13, bold=True)
    c.drawString(50, height - 73, f"Ученик: {student_fio}")
    _setup_font(c, 10)
    c.drawString(
        50, height - 90,
        f"Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
    )
    c.drawString(50, height - 105, "Задания подобраны по отрабатываемым навыкам:")

    y = height - 135
    for task_type, skills, img_path in tasks_map:
        if y < 220:
            c.showPage()
            y = height - 50
        _setup_font(c, 14, bold=True)
        c.drawString(50, y, f"Задание №{task_type}")
        y -= 20
        _setup_font(c, 10)
        c.drawString(50, y, "Навыки:")
        y -= 14
        for name, percent, priority in skills:
            if y < 120:
                c.showPage()
                y = height - 50
            c.drawString(
                65, y,
                f"— {name} (прогресс: {percent}%, приоритет: {priority})",
            )
            y -= 14
        y -= 10

        if img_path and os.path.exists(img_path):
            try:
                img = Image.open(img_path)
                iw, ih = img.size
                aspect = ih / iw
                draw_w = min(460, _width - 100)
                draw_h = draw_w * aspect
                if draw_h > height - 220:
                    draw_h = height - 220
                    draw_w = draw_h / aspect if aspect > 0 else draw_w
                if y - draw_h < 90:
                    c.showPage()
                    y = height - 50
                    _setup_font(c, 13, bold=True)
                    c.drawString(50, y, f"Задание №{task_type} (продолжение)")
                    y -= 25
                c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                y -= draw_h + 20
            except Exception as exc:
                print(f"[pdf_reports] image draw error: {exc}")

        if y < 60:
            c.showPage()
            y = height - 50
        _setup_font(c, 11)
        c.drawString(50, y, "Ответ: _____________________________________________")
        y -= 35

    c.save()
    return pdf_path


def generate_parent_meeting_pdf(
    pdf_path: str,
    report,
    *,
    school: str = "",
    teacher: str = "",
) -> str:
    """PDF «Сводка к родительскому собранию» (A4, готов к печати).

    ``report`` — :class:`app.stats.data.parent_meeting.ParentMeetingReport`.
    Возвращает путь к созданному файлу.
    """
    regular, bold = _register_meeting_fonts()

    styles = {
        "title": ParagraphStyle(
            "mtitle", fontName=bold, fontSize=17, leading=21,
            textColor=colors.HexColor("#111827"), spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "msub", fontName=regular, fontSize=9.5, leading=13,
            textColor=colors.HexColor("#6B7280"), spaceAfter=10,
        ),
        "section": ParagraphStyle(
            "msec", fontName=bold, fontSize=12, leading=15,
            textColor=colors.HexColor("#111827"), spaceBefore=8, spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "mbody", fontName=regular, fontSize=9.5, leading=13,
            textColor=colors.HexColor("#1F2937"),
        ),
        "cell": ParagraphStyle(
            "mcell", fontName=regular, fontSize=8.5, leading=10.5,
            textColor=colors.HexColor("#1F2937"),
        ),
        "cell_bold": ParagraphStyle(
            "mcellb", fontName=bold, fontSize=8.5, leading=10.5,
            textColor=colors.HexColor("#1F2937"),
        ),
        "small": ParagraphStyle(
            "msmall", fontName=regular, fontSize=8, leading=10,
            textColor=colors.HexColor("#6B7280"),
        ),
    }

    story: list = []
    story.append(Paragraph(f"Итоги класса {report.klass}", styles["title"]))
    subtitle = (
        f"{school + ' · ' if school else ''}"
        f"период {report.date_from.strftime('%d.%m.%Y')}–"
        f"{report.date_to.strftime('%d.%m.%Y')} · "
        f"отчёт для родительского собрания"
    )
    story.append(Paragraph(subtitle, styles["subtitle"]))

    kpi = Table(
        [
            [
                _kpi_cell("Учеников", str(report.students_total), regular, bold),
                _kpi_cell("Прошли тесты", f"{report.students_tested}", regular, bold),
                _kpi_cell("Средний балл", _num(report.average_score), regular, bold),
                _kpi_cell("Средняя оценка", _num(report.average_grade), regular, bold),
            ]
        ],
        colWidths=[45.5 * mm] * 4,
    )
    kpi.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF4FB")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#D7E3F4")),
                ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#D7E3F4")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi)
    story.append(Spacer(1, 4))

    story.append(Paragraph("Распределение оценок", styles["section"]))
    total_tests = report.tests_total or 1
    grade_rows = [["Оценка", "Работ", "Доля"]]
    for grade, count in report.grade_counts:
        grade_rows.append([str(grade), str(count), f"{round(count * 100 / total_tests)}%"])
    story.append(_meeting_table(grade_rows, [30 * mm, 30 * mm, 30 * mm]))

    if report.weak_tasks or report.strong_tasks:
        story.append(Paragraph("Задания", styles["section"]))
        task_rows = [["Итог", "Задание", "Верно", "Всего", "%"]]
        for task in report.weak_tasks:
            task_rows.append(
                ["Западает", f"№{task.number}", str(task.solved), str(task.attempts), f"{task.percent}%"]
            )
        for task in report.strong_tasks:
            task_rows.append(
                ["Получается", f"№{task.number}", str(task.solved), str(task.attempts), f"{task.percent}%"]
            )
        story.append(_meeting_table(task_rows, [28 * mm, 30 * mm, 24 * mm, 24 * mm, 20 * mm]))
    elif report.tasks:
        story.append(Paragraph("Задания", styles["section"]))
        story.append(
            Paragraph(
                "Все задания решают верно примерно одинаково — от 70 до 85% попыток.",
                styles["body"],
            )
        )

    if report.conclusions:
        story.append(Paragraph("Выводы", styles["section"]))
        for line in report.conclusions:
            story.append(Paragraph(line, styles["body"], bulletText="•"))

    story.append(Paragraph("Ученики", styles["section"]))
    student_rows = [
        [
            Paragraph("№", styles["cell_bold"]),
            Paragraph("ФИО", styles["cell_bold"]),
            Paragraph("Тестов", styles["cell_bold"]),
            Paragraph("Балл", styles["cell_bold"]),
            Paragraph("Оценка", styles["cell_bold"]),
            Paragraph("Последний тест", styles["cell_bold"]),
            Paragraph("Статус", styles["cell_bold"]),
        ]
    ]
    for index, row in enumerate(report.rows, start=1):
        student_rows.append(
            [
                Paragraph(str(index), styles["cell"]),
                Paragraph(_escape(row.fio), styles["cell"]),
                Paragraph(str(row.tests), styles["cell"]),
                Paragraph(_num(row.average_score) if row.tests else "—", styles["cell"]),
                Paragraph(_num(row.average_grade) if row.tests else "—", styles["cell"]),
                Paragraph(
                    _format_day(row.last_date) if row.last_date else "—",
                    styles["cell"],
                ),
                Paragraph(_escape(row.status), styles["cell"]),
            ]
        )
    table = Table(
        student_rows,
        colWidths=[9 * mm, 70 * mm, 18 * mm, 16 * mm, 18 * mm, 28 * mm, 23 * mm],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2F7")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D8DEE7")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("ALIGN", (2, 0), (-1, -1), "CENTER"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(table)

    if teacher:
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"Учитель: {_escape(teacher)}", styles["small"]))

    os.makedirs(os.path.dirname(os.path.abspath(pdf_path)), exist_ok=True)
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=14 * mm,
        title=f"Итоги класса {report.klass}",
    )

    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(colors.HexColor("#9CA3AF"))
        canvas.drawRightString(A4[0] - 14 * mm, 8 * mm, f"стр. {doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return pdf_path


def generate_student_parent_pdf(
    pdf_path: str,
    report,
    *,
    school: str = "",
) -> str:
    """PDF «Результаты ученика» для родителей (A4, готов к печати).

    ``report`` — :class:`app.stats.data.parent_meeting.StudentParentReport`.
    """
    regular, bold = _register_meeting_fonts()
    styles = {
        "title": ParagraphStyle(
            "stitle", fontName=bold, fontSize=17, leading=21,
            textColor=colors.HexColor("#111827"), spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "ssub", fontName=regular, fontSize=9.5, leading=13,
            textColor=colors.HexColor("#6B7280"), spaceAfter=10,
        ),
        "section": ParagraphStyle(
            "ssec", fontName=bold, fontSize=12, leading=15,
            textColor=colors.HexColor("#111827"), spaceBefore=8, spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "sbody", fontName=regular, fontSize=9.5, leading=13,
            textColor=colors.HexColor("#1F2937"),
        ),
        "small": ParagraphStyle(
            "ssmall", fontName=regular, fontSize=8, leading=10,
            textColor=colors.HexColor("#6B7280"),
        ),
    }

    def _task_time(seconds: float) -> str:
        total = max(0, int(round(seconds)))
        return f"{total // 60}:{total % 60:02d}"

    story: list = []
    story.append(Paragraph("Результаты ученика", styles["title"]))
    subtitle = (
        f"{_escape(report.fio)} · {_escape(report.klass)} · "
        f"{school + ' · ' if school else ''}"
        f"период {report.date_from.strftime('%d.%m.%Y')}–"
        f"{report.date_to.strftime('%d.%m.%Y')}"
    )
    story.append(Paragraph(subtitle, styles["subtitle"]))

    kpi = Table(
        [
            [
                _kpi_cell("Работ", str(report.tests), regular, bold),
                _kpi_cell("Средний балл", _num(report.average_score), regular, bold),
                _kpi_cell("Средняя оценка", _num(report.average_grade), regular, bold),
                _kpi_cell("Доля решённого", f"{report.average_percent}%", regular, bold),
            ]
        ],
        colWidths=[45.5 * mm] * 4,
    )
    kpi.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF4FB")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#D7E3F4")),
                ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#D7E3F4")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi)
    story.append(Spacer(1, 4))

    if report.tasks:
        story.append(Paragraph("Задания", styles["section"]))
        rows = [["Задание", "Верно", "Всего", "% верных", "Ср. время"]]
        for task in report.tasks:
            rows.append(
                [
                    f"№{task.number}",
                    str(task.solved),
                    str(task.attempts),
                    f"{task.percent}%",
                    _task_time(task.average_seconds),
                ]
            )
        story.append(
            _meeting_table(rows, [34 * mm, 26 * mm, 26 * mm, 32 * mm, 32 * mm])
        )

    if report.conclusions:
        story.append(Paragraph("Выводы и рекомендации", styles["section"]))
        for line in report.conclusions:
            story.append(Paragraph(_escape(line), styles["body"], bulletText="•"))

    story.append(Spacer(1, 8))
    if school:
        story.append(Paragraph(f"Школа: {_escape(school)}", styles["small"]))
    story.append(
        Paragraph(
            "Отчёт подготовлен автоматически по результатам проверочных "
            "работ в программе OfflineOGE.",
            styles["small"],
        )
    )

    os.makedirs(os.path.dirname(os.path.abspath(pdf_path)), exist_ok=True)
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=14 * mm,
        title=f"Результаты ученика: {report.fio}",
    )

    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(colors.HexColor("#9CA3AF"))
        canvas.drawRightString(A4[0] - 14 * mm, 8 * mm, f"стр. {doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return pdf_path


_MEETING_FONTS: tuple[str, str] | None = None


def _register_meeting_fonts() -> tuple[str, str]:
    global _MEETING_FONTS
    if _MEETING_FONTS is not None:
        return _MEETING_FONTS
    regular, bold = "Helvetica", "Helvetica-Bold"
    candidates = (
        ("Arial", "C:\\Windows\\Fonts\\arial.ttf", "Arial-Bold", "C:\\Windows\\Fonts\\arialbd.ttf"),
    )
    for name, path, bold_name, bold_path in candidates:
        if os.path.exists(path) and os.path.exists(bold_path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                pdfmetrics.registerFont(TTFont(bold_name, bold_path))
                regular, bold = name, bold_name
                break
            except Exception:
                regular, bold = "Helvetica", "Helvetica-Bold"
    _MEETING_FONTS = (regular, bold)
    return _MEETING_FONTS


def _kpi_cell(caption: str, value: str, regular: str, bold: str):
    return [
        Paragraph(
            _escape(value),
            ParagraphStyle(
                "kpi", fontName=bold, fontSize=15, leading=18,
                textColor=colors.HexColor("#111827"), alignment=1,
            ),
        ),
        Paragraph(
            _escape(caption),
            ParagraphStyle(
                "kpic", fontName=regular, fontSize=8,
                leading=10, textColor=colors.HexColor("#6B7280"), alignment=1,
            ),
        ),
    ]


def _meeting_table(rows: list[list[str]], widths: list[float]) -> Table:
    regular, bold = _register_meeting_fonts()
    data = [
        [
            Paragraph(_escape(str(cell)), ParagraphStyle(
                "th", fontName=bold, fontSize=8.5, leading=10.5,
                textColor=colors.HexColor("#111827"),
            ))
            for cell in rows[0]
        ]
    ]
    for row in rows[1:]:
        data.append(
            [
                Paragraph(_escape(str(cell)), ParagraphStyle(
                    "td", fontName=regular, fontSize=8.5, leading=10.5,
                    textColor=colors.HexColor("#1F2937"),
                ))
                for cell in row
            ]
        )
    table = Table(data, colWidths=widths)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2F7")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D8DEE7")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def _num(value: float) -> str:
    return f"{value:.1f}".replace(".", ",") if value else "—"


def _format_day(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return value or "—"


def _escape(value: str) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


__all__ = [
    "generate_batch_variants",
    "generate_homework_pdf",
    "generate_parent_meeting_pdf",
    "generate_problem_variant_pdf",
]
