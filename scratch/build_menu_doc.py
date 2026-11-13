# -*- coding: utf-8 -*-
"""Сборка документа «Описание главного меню OfflineOGE» со скриншотами."""
from __future__ import annotations

import os
from datetime import date

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(REPO, "scratch", "shots", "menu")
OUTPUT = os.path.join(REPO, "OfflineOGE_Главное_меню.docx")

ACCENT = RGBColor(0x1F, 0x4E, 0x8C)
GREY = RGBColor(0x60, 0x6A, 0x76)
DARK = RGBColor(0x24, 0x2A, 0x33)

doc = Document()

# --------------------------------------------------------------------- стили
normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.font.size = Pt(11.5)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
normal.paragraph_format.line_spacing = 1.15
normal.paragraph_format.space_after = Pt(6)

for name, size, color, before, after in (
    ("Heading 1", 16, ACCENT, 18, 8),
    ("Heading 2", 13, ACCENT, 14, 6),
):
    style = doc.styles[name]
    style.font.name = "Times New Roman"
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    style.font.size = Pt(size)
    style.font.bold = True
    style.font.color.rgb = color
    style.paragraph_format.space_before = Pt(before)
    style.paragraph_format.space_after = Pt(after)
    style.paragraph_format.keep_with_next = True

# ------------------------------------------------------------------- страница
section = doc.sections[0]
section.page_width = Cm(21)
section.page_height = Cm(29.7)
section.left_margin = Cm(2.2)
section.right_margin = Cm(1.8)
section.top_margin = Cm(1.8)
section.bottom_margin = Cm(1.8)


def add_page_number(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)
    run.font.size = Pt(9)
    run.font.color.rgb = GREY


header_par = section.header.paragraphs[0]
header_par.text = "OfflineOGE — описание главного меню"
header_par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
for run in header_par.runs:
    run.font.size = Pt(9)
    run.font.color.rgb = GREY

footer_par = section.footer.paragraphs[0]
footer_par.alignment = WD_ALIGN_PARAGRAPH.CENTER
add_page_number(footer_par)


def para(text: str = "", *, align=WD_ALIGN_PARAGRAPH.JUSTIFY, bold=False,
         italic=False, size=None, color=None, space_after=None):
    p = doc.add_paragraph()
    p.alignment = align
    if text:
        run = p.add_run(text)
        run.bold = bold
        run.italic = italic
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = color
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def bullet(text: str) -> None:
    p = doc.add_paragraph(text, style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def shade(cell, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tc_pr.append(shd)


def make_table(headers, rows, widths=None) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    # Шапка повторяется, если таблица переносится на следующую страницу.
    head_row = table.rows[0]
    tr_pr = head_row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)
    head = head_row.cells
    for index, text in enumerate(headers):
        head[index].text = ""
        run = head[index].paragraphs[0].add_run(text)
        run.bold = True
        run.font.size = Pt(10.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        head[index].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        shade(head[index], "1F4E8C")
    for row_data in rows:
        row = table.add_row()
        # Строка не разрывается между страницами.
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        cells = row.cells
        for index, text in enumerate(row_data):
            cells[index].text = ""
            run = cells[index].paragraphs[0].add_run(text)
            run.font.size = Pt(10.5)
            cells[index].paragraphs[0].paragraph_format.space_after = Pt(2)
    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                row.cells[index].width = Cm(width)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


figure_no = 0


def figure(name: str, caption: str, width_cm: float = 17.0) -> None:
    global figure_no
    path = os.path.join(SHOTS, name + ".png")
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    figure_no += 1
    holder = doc.add_paragraph()
    holder.alignment = WD_ALIGN_PARAGRAPH.CENTER
    holder.paragraph_format.space_before = Pt(6)
    holder.paragraph_format.space_after = Pt(4)
    holder.paragraph_format.keep_with_next = True
    holder.add_run().add_picture(path, width=Cm(width_cm))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(12)
    run = cap.add_run(f"Рисунок {figure_no} — {caption}")
    run.italic = True
    run.font.size = Pt(9.5)
    run.font.color.rgb = GREY


def page_break() -> None:
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# ---------------------------------------------------------------- титульный
for _ in range(6):
    doc.add_paragraph()

title = doc.add_paragraph()
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = title.add_run("OfflineOGE")
run.font.size = Pt(34)
run.font.bold = True
run.font.color.rgb = ACCENT
run.font.name = "Times New Roman"

subtitle = doc.add_paragraph()
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = subtitle.add_run("Описание главного меню")
run.font.size = Pt(22)
run.font.bold = True
run.font.color.rgb = DARK

subtitle2 = doc.add_paragraph()
subtitle2.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = subtitle2.add_run("Назначение разделов и снимки экрана")
run.font.size = Pt(13)
run.font.color.rgb = GREY

for _ in range(9):
    doc.add_paragraph()

for text in (
    "Персонализированная подготовка к ОГЭ по информатике",
    "Версия интерфейса: 4.0.6",
    f"Дата подготовки документа: {date.today().strftime('%d.%m.%Y')}",
):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(text)
    run.font.size = Pt(11)
    run.font.color.rgb = GREY

page_break()

# ------------------------------------------------------------------ введение
doc.add_heading("1. Как устроено главное меню", level=1)

para(
    "Главное окно OfflineOGE разделено на две части. Слева расположена "
    "панель навигации (сайдбар) шириной 280 px, справа — рабочая область, "
    "в которой открывается выбранный раздел. Сайдбар виден на всех основных "
    "экранах и служит единственной точкой перехода между разделами программы."
)
para(
    "Сверху панели находится фирменный блок: логотип, название OfflineOGE и "
    "подзаголовок с предметом. Ниже идут пункты меню, а в самом низу — "
    "название образовательной организации и пункт «Выход». Если пунктов "
    "меню больше, чем позволяет высота окна, панель прокручивается."
)
para(
    "При запуске программы всегда открывается раздел «Главная». Выбранный "
    "пункт подсвечивается голубым фоном и синей полосой слева — по этой "
    "подсветке видно, где находится пользователь."
)

figure("menu_01_home", "Главное окно программы: сайдбар и раздел «Главная»")

doc.add_heading("Пункты главного меню", level=2)

make_table(
    ("Пункт меню", "Значок", "Назначение"),
    (
        ("Главная", "домик", "Сводный экран с графиками по школе: успеваемость, рейтинги, динамика."),
        ("Мой прогресс", "выпускник", "Личный кабинет ученика: уровень, XP, план на сегодня, карта навыков."),
        ("Тестирование", "кнопка воспроизведения", "Выбор ученика и даты, запуск адаптивного варианта и импорт работы учителя."),
        ("Статистика", "столбчатая диаграмма", "Отдельное окно «Центр статистики» с отчётами по классам и ученикам."),
        ("Администратор", "шестерёнка", "Отдельное окно панели администратора: данные, навыки, аналитика, настройки."),
        ("Выход", "стрелка из двери", "Завершает работу программы."),
    ),
    widths=(3.4, 4.2, 9.4),
)

doc.add_heading("Особенности поведения", level=2)

bullet(
    "«Главная», «Мой прогресс» и «Тестирование» открываются внутри главного "
    "окна — рабочая область просто меняет содержимое."
)
bullet(
    "«Статистика» и «Администратор» открываются отдельными окнами. После "
    "возврата в главное окно подсветка меню автоматически встаёт на «Главную»."
)
bullet(
    "«Мой прогресс» и запущенный тест временно скрывают сайдбар, чтобы "
    "ученику ничего не мешало. Вернуться можно кнопками «На главную»/«Выйти»."
)
bullet(
    "Клик по логотипу в верхней части панели открывает окно «О программе»."
)

page_break()

# -------------------------------------------------------------------- главная
doc.add_heading("2. Главная", level=1)

para(
    "Раздел «Главная» — это сводка по всей школе за выбранный период. "
    "В верхней строке показаны ключевые показатели: количество заданий в "
    "тренажёре, самый трудолюбивый ученик, число пройденных тестов, а также "
    "кнопка «Мой прогресс» для быстрого входа в личный кабинет."
)
para(
    "Внешний вид раздела показан на рисунке 1. Ниже расположены шесть "
    "карточек с диаграммами:"
)
bullet("«Решаемость заданий» — процент верных ответов по номерам заданий в двух периодах.")
bullet("«Топ учеников (рейтинг)» — рейтинг по объёму и качеству работы.")
bullet("«Классы: средний балл и тесты» — сравнение классов по среднему баллу и числу тестов.")
bullet("«Навыки (успеваемость)» — освоение навыков по классам.")
bullet("«Топ учеников (средний балл)» — лучшие средние баллы.")
bullet("«Динамика: тесты по дням, теория по классам» — активность во времени и использование теории.")

doc.add_heading("3. Мой прогресс", level=1)

para(
    "Пункт «Мой прогресс» открывает личный кабинет ученика. Пароль не нужен: "
    "ученик выбирает свой класс и ФИО в диалоге «Кто ты?». Такая схема "
    "рассчитана на работу за одним компьютером в классе или дома."
)
para(
    "В диалоге последовательно выбираются класс, фамилия, имя и отчество. "
    "Кнопка «Открыть кабинет» становится активной только после того, как "
    "выбраны все поля. Кнопка «Отмена» возвращает в главное окно."
)

figure("menu_03_profile_picker", "Диалог входа в личный кабинет", 10.5)

para(
    "После входа открывается кабинет ученика. В шапке видны ФИО, класс, "
    "уровень и три счётчика: XP всего, тестов, заданий. Ниже — полоса "
    "прогресса до следующего уровня и число освоенных навыков."
)
para("Основные блоки кабинета:")
bullet("«Твой прирост» — сравнение последних тестов с предыдущими и место в рейтинге класса.")
bullet("«План на сегодня» — короткие шаги, которые дадут наибольший эффект.")
bullet("«Быстрые действия» — пройти тест, разминка, почта.")
bullet("«Растение» — игровая мотивация: растение растёт за решённые задания.")
bullet("«Карта навыков» — освоенность микронавыков по номерам заданий.")

figure("menu_04_cabinet", "Личный кабинет ученика в разделе «Мой прогресс»")

para(
    "Сайдбар на время работы кабинета скрыт. Выйти можно кнопкой «Выйти» в "
    "шапке. Если ученик ничего не делает 5 минут, кабинет закрывается сам — "
    "это защищает данные при работе за общим компьютером."
)

doc.add_heading("4. Тестирование", level=1)

para(
    "Раздел «Тестирование» запускает адаптивный вариант для конкретного "
    "ученика. Сначала выбираются класс, фамилия, имя и отчество, затем дата "
    "теста. Фамилии, отмеченные звёздочкой, означают, что ученик сдаёт ОГЭ."
)
para(
    "Кнопка «Приступить к тесту» открывает вариант на весь экран и скрывает "
    "сайдбар. Кнопка «Импортировать тест от учителя» загружает работу, "
    "выполненную на бумаге или в другом файле, а «На главную» возвращает в "
    "сводку без запуска теста."
)

figure("menu_02_testing", "Раздел «Тестирование»: выбор ученика, даты и запуск варианта", 17.0)

page_break()

# ---------------------------------------------------------------- статистика
doc.add_heading("5. Статистика", level=1)

para(
    "Пункт «Статистика» открывает отдельное окно «Центр статистики». Это "
    "рабочее место учителя: здесь собраны отчёты по классам, ученикам, "
    "заданиям и теории. Окно можно развернуть на весь экран, а закрывается "
    "оно пунктом «Выход» в его собственном сайдбаре."
)
para("Пункты меню статистики сгруппированы по смыслу:")
bullet("«Основное»: статистика класса, статистика по заданиям, динамика класса.")
bullet("«Ученики»: индивидуальный анализ, навыки ученика, навыки класса.")
bullet("«Теория»: анализ использования теории, график использования теории.")
bullet("«Прочее»: проверка времени.")
bullet(
    "«Учителю»: сводка к родительскому собранию, сводка класса за неделю, "
    "кто выпал, протокол контрольной, сравнение классов, эффект тренировок, "
    "до/после по заданиям, прогресс класса, анализ ошибок, анализ "
    "утомляемости, паттерны решений."
)

figure("menu_05_stats", "Окно «Центр статистики»: сайдбар с отчётами и раздел «Динамика класса»")

doc.add_heading("6. Администратор", level=1)

para(
    "Пункт «Администратор» предназначен для учителя или администратора школы. "
    "Перед открытием панели программа запрашивает пароль (он задаётся в "
    "настройках). Без верного пароля окно не откроется."
)

figure("menu_06_admin_password", "Запрос пароля перед открытием панели администратора", 7.5)

para(
    "После ввода пароля открывается отдельное окно «Панель администратора». "
    "Его меню также сгруппировано: «Основные», «Навыки», «Аналитика», "
    "«Обслуживание» и «Прочее»."
)
bullet("«Основные»: записи тестирований, пользователи, достижения, черновики решений.")
bullet("«Навыки»: навыки ученика, отчёт навыков, проблемные навыки, приоритеты навыков.")
bullet("«Аналитика»: динамика, аналитика навыков, отчёт по теории.")
bullet("«Обслуживание»: здоровье базы, журнал действий.")
bullet(
    "«Прочее»: переписка, редактор навыков, задания для тестов, корректировка "
    "уровней, сброс к эталону, настройка."
)
para(
    "Редактор навыков и редактор заданий открываются не внутри панели, а "
    "отдельными окнами — так удобнее работать с большими таблицами."
)

figure("menu_07_admin", "Панель администратора: раздел «Записи тестирований»")

page_break()

# --------------------------------------------------------------- о программе
doc.add_heading("7. О программе", level=1)

para(
    "Окно «О программе» открывается кликом по логотипу в верхней части "
    "сайдбара. В нём указаны название, версия, назначение программы и "
    "авторский коллектив. Окно закрывается кнопкой «Закрыть»."
)

figure("menu_08_about", "Окно «О программе»", 11.5)

doc.add_heading("8. Выход", level=1)

para(
    "Пункт «Выход» расположен в самом низу сайдбара, под названием "
    "образовательной организации. Он полностью завершает работу программы. "
    "Перед выходом стоит убедиться, что все нужные изменения сохранены: "
    "окна статистики и администратора закрываются отдельно, но пункт «Выход» "
    "в главном окне закрывает приложение целиком."
)

doc.add_heading("9. Краткая шпаргалка", level=1)

make_table(
    ("Задача", "Что нажать"),
    (
        ("Посмотреть общую картину по школе", "Главная"),
        ("Открыть личный кабинет ученика", "Мой прогресс → выбрать класс и ФИО"),
        ("Начать тест или импортировать работу", "Тестирование"),
        ("Построить отчёт по классу или ученику", "Статистика → выбрать отчёт"),
        ("Изменить данные, навыки или настройки", "Администратор → ввести пароль"),
        ("Узнать версию программы", "Клик по логотипу → «О программе»"),
        ("Завершить работу программы", "Выход"),
    ),
    widths=(11.0, 6.0),
)

para(
    "Все снимки экрана сделаны в текущей версии интерфейса на демонстрационных "
    "данных. Названия организации, учеников и числовые показатели на реальном "
    "компьютере будут отличаться.",
    italic=True,
    size=10,
    color=GREY,
)

doc.core_properties.title = "OfflineOGE — описание главного меню"
doc.core_properties.subject = "Руководство пользователя: главное меню"
doc.core_properties.author = "OfflineOGE"
doc.save(OUTPUT)
print("saved:", OUTPUT)
