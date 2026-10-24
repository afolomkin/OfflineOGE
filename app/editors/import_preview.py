"""Окно предпросмотра импорта и массового добавления учеников.

Позволяет в табличном виде (pandastable) просматривать, редактировать и валидировать
записи учеников перед добавлением в базу данных.
Поддерживает:
- Цветовую индикацию (зеленый = готов, желтый = дубликат, красный = ошибка)
- Индивидуальное редактирование любых ячеек прямо в таблице
- Массовую установку учебного года и школы (ко всем или к выделенным строкам)
- Добавление и удаление строк
- Перевалидацию на лету
- Выборочный импорт дубликатов при необходимости
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import (
    Button,
    Checkbutton,
    Entry,
    Frame,
    Label,
    Toplevel,
    filedialog,
    messagebox,
    ttk,
)
from typing import Callable, List, Optional

import pandas as pd
from pandastable import Table

from app import _state
from app._deps import *  # noqa: F401,F403
import tkinter as tk
import tkinter.ttk as ttk
from tkinter import Entry, Frame, Label, Toplevel, messagebox, filedialog

from app.core.utils import Utils
from app.ui.theme import Theme
from app.editors.student_import import (
    ImportStudent,
    bulk_insert,
    parse_file,
    validate_students,
)

PREVIEW_COLUMNS = [
    "Статус",
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Уч. год",
    "Школа",
    "Примечание",
]

COLOR_OK = "#DFF6DD"         # Theme.SUCCESS_LIGHT (зеленый)
COLOR_DUPLICATE = "#FFF4CE"  # Theme.WARNING_LIGHT (желтый)
COLOR_ERROR = "#FDE7E9"      # Theme.DANGER_LIGHT (красный)


class ImportPreviewWindow:
    """Окно предпросмотра и редактирования учеников перед импортом."""

    def __init__(
        self,
        students: list[ImportStudent],
        source_title: str = "Импорт",
        parent=None,
        on_success: Callable[[], None] | None = None,
    ):
        self.parent = parent
        self.on_success = on_success
        self.filepath = getattr(_state, "filepath", "") or ""
        self.db_path = os.path.join(self.filepath, "database.db")
        self.source_title = source_title
        self.students = list(students)

        # Создаем окно Toplevel
        self.root = Toplevel(parent)
        self.root.title(f"Предпросмотр — {source_title}")
        Utils.maximize_window(self.root)

        # Переменные для массовых полей
        curr_ay = getattr(_state, "current_academic_year", "") or ""
        curr_school = getattr(_state, "current_school", "") or ""
        self.year_var = tk.StringVar(value=curr_ay)
        self.school_var = tk.StringVar(value=curr_school)
        self.allow_duplicates_var = tk.BooleanVar(value=False)

        # Выполняем первоначальную валидацию
        validate_students(self.students, self.db_path)

        # Строим UI
        self._build_ui()

    def _students_to_df(self) -> pd.DataFrame:
        """Преобразует список ImportStudent в DataFrame для таблицы."""
        rows = []
        for s in self.students:
            if s.status == "ok":
                status_str = "Готов"
            elif s.status == "duplicate":
                status_str = "Дубликат"
            else:
                status_str = "Ошибка"

            rows.append(
                [
                    status_str,
                    s.klass,
                    s.lname,
                    s.fname,
                    s.och,
                    s.academic_year,
                    s.school,
                    s.error_msg,
                ]
            )

        if not rows:
            return pd.DataFrame(columns=PREVIEW_COLUMNS)
        return pd.DataFrame(rows, columns=PREVIEW_COLUMNS)

    def _build_ui(self):
        """Создает элементы интерфейса окна предпросмотра."""
        # 1. Header Frame
        header_frame = Frame(self.root, bg=Theme.BG_PANEL, bd=0)
        header_frame.pack(fill=tk.X, padx=14, pady=(10, 6))

        title_lbl = Label(
            header_frame,
            text=f"Предпросмотр: {self.source_title}",
            font=Theme.FONT_XLARGE,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        )
        title_lbl.pack(side=tk.LEFT, padx=4)

        self.stats_label = Label(
            header_frame,
            text="",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_SECONDARY,
        )
        self.stats_label.pack(side=tk.RIGHT, padx=8)

        # 2. Controls Toolbar
        toolbar_frame = Frame(self.root, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        toolbar_frame.pack(fill=tk.X, padx=14, pady=4)

        # Внутренний контейнер с отступами
        tool_inner = Frame(toolbar_frame, bg=Theme.BG_PANEL)
        tool_inner.pack(fill=tk.X, padx=10, pady=8)

        # Кнопка загрузки файла
        btn_load_file = ttk.Button(
            tool_inner,
            text="Загрузить из файла",
            style="Accent.TButton",
            command=self._load_from_file_dialog,
        )
        btn_load_file.pack(side=tk.LEFT, padx=(0, 12))

        # Разделитель после кнопки импорта
        sep0 = Frame(tool_inner, bg=Theme.BORDER, width=2, height=26)
        sep0.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12))

        # Массовые поля: Учебный год и Школа
        Label(
            tool_inner,
            text="Учебный год:",
            font=Theme.FONT_NORMAL,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT, padx=(0, 4))

        self.entry_year = Entry(
            tool_inner,
            textvariable=self.year_var,
            width=14,
            font=Theme.FONT_NORMAL,
        )
        self.entry_year.pack(side=tk.LEFT, padx=(0, 14))
        Theme.fix_cyrillic_input(self.entry_year)

        Label(
            tool_inner,
            text="Школа:",
            font=Theme.FONT_NORMAL,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT, padx=(0, 4))

        self.entry_school = Entry(
            tool_inner,
            textvariable=self.school_var,
            width=20,
            font=Theme.FONT_NORMAL,
        )
        self.entry_school.pack(side=tk.LEFT, padx=(0, 14))
        Theme.fix_cyrillic_input(self.entry_school)

        # Кнопки применения массовых значений
        btn_apply_all = ttk.Button(
            tool_inner,
            text="Применить ко всем",
            style="TButton",
            command=self._apply_fields_to_all,
        )
        btn_apply_all.pack(side=tk.LEFT, padx=3)

        btn_apply_sel = ttk.Button(
            tool_inner,
            text="К выбранным",
            style="TButton",
            command=self._apply_fields_to_selected,
        )
        btn_apply_sel.pack(side=tk.LEFT, padx=3)

        # Разделитель
        sep = Frame(tool_inner, bg=Theme.BORDER, width=2, height=26)
        sep.pack(side=tk.LEFT, fill=tk.Y, padx=10)

        # Кнопки работы со строками
        btn_add = ttk.Button(
            tool_inner,
            text="+ Добавить строку",
            style="TButton",
            command=self._add_row,
        )
        btn_add.pack(side=tk.LEFT, padx=3)

        btn_del = ttk.Button(
            tool_inner,
            text="Удалить выбранные",
            style="Danger.TButton",
            command=self._delete_selected_rows,
        )
        btn_del.pack(side=tk.LEFT, padx=3)

        btn_recalc = ttk.Button(
            tool_inner,
            text="Перевалидировать",
            style="Accent.TButton",
            command=self._revalidate,
        )
        btn_recalc.pack(side=tk.RIGHT, padx=3)

        # 3. Таблица (pandastable)
        self.table_frame = Frame(self.root, bg=Theme.BG_BASE)
        self.table_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)

        df = self._students_to_df()
        self.table = Table(
            self.table_frame,
            dataframe=df,
            showtoolbar=False,
            showstatusbar=True,
        )
        self.table.show()

        # 4. Footer Panel
        footer_frame = Frame(self.root, bg=Theme.BG_PANEL, bd=0)
        footer_frame.pack(fill=tk.X, padx=14, pady=(6, 12))

        # Легенда статусов слева
        legend_frame = Frame(footer_frame, bg=Theme.BG_PANEL)
        legend_frame.pack(side=tk.LEFT, padx=4)

        for color, text in [
            (COLOR_OK, "Готов к импорту"),
            (COLOR_DUPLICATE, "Дубликат (пропускается)"),
            (COLOR_ERROR, "Ошибка (пропускается)"),
        ]:
            cbox = Frame(legend_frame, bg=color, width=16, height=16, bd=1, relief=tk.SOLID)
            cbox.pack(side=tk.LEFT, padx=(0, 4))
            cbox.pack_propagate(False)
            Label(
                legend_frame,
                text=text,
                font=Theme.FONT_SMALL,
                bg=Theme.BG_PANEL,
                fg=Theme.TEXT_SECONDARY,
            ).pack(side=tk.LEFT, padx=(0, 14))

        # Чекбокс разрешения импорта дубликатов
        chk_dup = Checkbutton(
            legend_frame,
            text="Импортировать также дубликаты",
            variable=self.allow_duplicates_var,
            command=self._on_toggle_duplicates,
            bg=Theme.BG_PANEL,
            activebackground=Theme.BG_PANEL,
            font=Theme.FONT_SMALL_BOLD,
            fg=Theme.TEXT_PRIMARY,
        )
        chk_dup.pack(side=tk.LEFT, padx=10)

        # Кнопки справа
        self.btn_import = ttk.Button(
            footer_frame,
            text="Импортировать",
            style="Success.TButton",
            command=self._execute_import,
        )
        self.btn_import.pack(side=tk.RIGHT, padx=6)

        btn_cancel = ttk.Button(
            footer_frame,
            text="Отмена",
            style="TButton",
            command=self.root.destroy,
        )
        btn_cancel.pack(side=tk.RIGHT, padx=6)

        # Применяем цветовую подсветку и обновляем статистику
        self._apply_row_colors()
        self._update_stats_display()

    def _sync_students_from_table(self):
        """Считывает отредактированные данные из таблицы обратно в self.students."""
        try:
            self.table.storeCurrent()
        except Exception:
            pass

        df = self.table.model.df
        new_students = []

        for idx, row in df.iterrows():
            st = ImportStudent(
                klass=str(row.get("Класс", "") or "").strip(),
                lname=str(row.get("Фамилия", "") or "").strip(),
                fname=str(row.get("Имя", "") or "").strip(),
                och=str(row.get("Отчество", "") or "").strip(),
                academic_year=str(row.get("Уч. год", "") or "").strip(),
                school=str(row.get("Школа", "") or "").strip(),
            )
            new_students.append(st)

        self.students = new_students

    def _get_selected_row_indices(self) -> list[int]:
        """Возвращает список выделенных строк в таблице."""
        if hasattr(self.table, "multiplerowlist") and self.table.multiplerowlist:
            return list(self.table.multiplerowlist)
        cur = self.table.getSelectedRow()
        if cur is not None and cur >= 0:
            return [cur]
        return []

    def _load_from_file_dialog(self):
        """Открывает диалог выбора файла и добавляет/заменяет записи."""
        filepath = filedialog.askopenfilename(
            title="Выберите файл с учениками для импорта",
            filetypes=[
                ("Все поддерживаемые форматы", "*.xlsx *.csv *.txt *.tsv"),
                ("Книги Excel (*.xlsx)", "*.xlsx"),
                ("Файлы CSV (*.csv)", "*.csv"),
                ("Текстовые файлы (*.txt, *.tsv)", "*.txt *.tsv"),
            ],
            parent=self.root,
        )
        if not filepath:
            return

        res = parse_file(filepath)
        if res.parse_errors and not res.students:
            messagebox.showerror(
                "Ошибка чтения",
                "Не удалось прочитать файл:\n" + "\n".join(res.parse_errors[:5]),
                parent=self.root,
            )
            return

        if not res.students:
            messagebox.showinfo(
                "Пустой файл",
                "В файле не найдено записей учеников.",
                parent=self.root,
            )
            return

        has_empty_only = all(not s.klass and not s.lname for s in self.students)
        if has_empty_only:
            self.students = res.students
        else:
            choice = messagebox.askyesnocancel(
                "Добавление записей",
                f"Найдено {len(res.students)} учеников в файле.\n\n"
                "Нажмите 'Да' — чтобы ДОБАВИТЬ их к текущему списку.\n"
                "Нажмите 'Нет' — чтобы ЗАМЕНИТЬ текущий список.\n"
                "Нажмите 'Отмена' — чтобы отменить действие.",
                parent=self.root,
            )
            if choice is True:
                self.students.extend(res.students)
            elif choice is False:
                self.students = res.students
            else:
                return

        self.source_title = os.path.basename(filepath)
        self.root.title(f"Предпросмотр — {self.source_title}")
        self._revalidate()

    def _apply_fields_to_all(self):
        """Заполняет учебный год и школу во всех строках."""
        self._sync_students_from_table()
        year = self.year_var.get().strip()
        school = self.school_var.get().strip()

        for st in self.students:
            if year:
                st.academic_year = year
            if school:
                st.school = school

        self._revalidate()

    def _apply_fields_to_selected(self):
        """Заполняет учебный год и школу только в выбранных строках."""
        self._sync_students_from_table()
        selected = self._get_selected_row_indices()
        if not selected:
            messagebox.showwarning(
                "Предупреждение",
                "Сначала выделите одну или несколько строк в таблице.",
                parent=self.root,
            )
            return

        year = self.year_var.get().strip()
        school = self.school_var.get().strip()

        for idx in selected:
            if 0 <= idx < len(self.students):
                st = self.students[idx]
                if year:
                    st.academic_year = year
                if school:
                    st.school = school

        self._revalidate()

    def _add_row(self):
        """Добавляет новую пустую строку в конец таблицы."""
        self._sync_students_from_table()
        new_st = ImportStudent(
            klass="",
            lname="",
            fname="",
            och="",
            academic_year=self.year_var.get().strip(),
            school=self.school_var.get().strip(),
        )
        self.students.append(new_st)
        self._revalidate()

    def _delete_selected_rows(self):
        """Удаляет выделенные строки из таблицы."""
        self._sync_students_from_table()
        selected = sorted(self._get_selected_row_indices(), reverse=True)
        if not selected:
            messagebox.showwarning(
                "Предупреждение",
                "Выберите строки для удаления.",
                parent=self.root,
            )
            return

        if not messagebox.askyesno(
            "Подтверждение",
            f"Удалить выбранные строки ({len(selected)} шт.)?",
            parent=self.root,
        ):
            return

        for idx in selected:
            if 0 <= idx < len(self.students):
                self.students.pop(idx)

        self._revalidate()

    def _revalidate(self):
        """Считывает таблицу, выполняет валидацию, перекрашивает строки."""
        self._sync_students_from_table()
        validate_students(self.students, self.db_path)

        # Обновляем данные в таблице
        df = self._students_to_df()
        self.table.model.df = df
        self.table.redraw()

        self._apply_row_colors()
        self._update_stats_display()

    def _apply_row_colors(self):
        """Раскрашивает строки таблицы в соответствии со статусом."""
        try:
            self.table.resetColors()
            for idx, st in enumerate(self.students):
                if st.status == "ok":
                    clr = COLOR_OK
                elif st.status == "duplicate":
                    clr = COLOR_DUPLICATE
                else:
                    clr = COLOR_ERROR
                self.table.setRowColors(rows=[idx], clr=clr, cols="all")
        except Exception as exc:
            print(f"[ImportPreview] Ошибка раскраски таблицы: {exc}")

    def _on_toggle_duplicates(self):
        """Срабатывает при переключении чекбокса разрешения дубликатов."""
        self._update_stats_display()

    def _update_stats_display(self):
        """Обновляет текст счетчиков и кнопки импорта."""
        total = len(self.students)
        ok_count = sum(1 for s in self.students if s.status == "ok")
        dup_count = sum(1 for s in self.students if s.status == "duplicate")
        err_count = sum(1 for s in self.students if s.status == "error")

        self.stats_label.config(
            text=f"Всего: {total}   |   Готовы: {ok_count}   |   Дубликаты: {dup_count}   |   Ошибки: {err_count}"
        )

        import_count = ok_count + (dup_count if self.allow_duplicates_var.get() else 0)
        self.btn_import.config(text=f"Импортировать ({import_count} уч.)")

        if import_count > 0:
            self.btn_import.state(["!disabled"])
        else:
            self.btn_import.state(["disabled"])

    def _execute_import(self):
        """Выполняет импорт готовых записей в базу данных."""
        self._sync_students_from_table()
        validate_students(self.students, self.db_path)

        include_dups = self.allow_duplicates_var.get()
        candidates = []
        for st in self.students:
            if st.status == "ok":
                candidates.append(st)
            elif include_dups and st.status == "duplicate":
                candidates.append(st)

        if not candidates:
            messagebox.showwarning(
                "Предупреждение",
                "Нет доступных для импорта записей. Исправьте ошибки в таблице.",
            )
            return

        confirm_msg = (
            f"Будет добавлено {len(candidates)} учеников в базу данных.\n"
            f"Учебный год: {self.year_var.get().strip() or 'как в строках'}\n"
            f"Школа: {self.school_var.get().strip() or 'как в строках'}\n\n"
            f"Продолжить?"
        )
        if not messagebox.askyesno("Подтверждение импорта", confirm_msg):
            return

        try:
            inserted = bulk_insert(
                self.db_path,
                candidates,
                academic_year=self.year_var.get().strip(),
                school=self.school_var.get().strip(),
            )
            messagebox.showinfo(
                "Успешно",
                f"Успешно добавлено {inserted} учеников в базу данных.",
            )
            if self.on_success:
                try:
                    self.on_success()
                except Exception as exc:
                    print(f"[ImportPreview] on_success callback error: {exc}")

            self.root.destroy()
        except Exception as exc:
            messagebox.showerror(
                "Ошибка сохранения",
                f"Не удалось добавить учеников в базу данных:\n{exc}",
            )
