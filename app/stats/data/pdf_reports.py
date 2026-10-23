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
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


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
    import glob
    import random

    num_tasks = 10
    all_images: list[tuple[int, list[str]]] = []
    current_date = datetime.now().strftime("%d.%m.%Y")

    if progress:
        progress(0.0, "Загрузка изображений...")

    for task_num in range(1, num_tasks + 1):
        if counts[task_num - 1] == 0:
            continue
        task_dir = os.path.join(filepath, str(task_num))
        if not os.path.isdir(task_dir):
            continue
        images: list[str] = []
        for ext in ("*.png", "*.jpg", "*.jpeg"):
            images.extend(glob.glob(os.path.join(task_dir, ext)))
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


__all__ = [
    "generate_batch_variants",
    "generate_homework_pdf",
    "generate_problem_variant_pdf",
]
