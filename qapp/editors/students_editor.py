"""Auto-split from start.py (classes: StudentsEditorWindow)."""

import os
import sqlite3
import tkinter as tk
from tkinter import (
    Button,
    Entry,
    Frame,
    Label,
    Toplevel,
    filedialog,
    messagebox,
    ttk,
)

import pandas as pd
from pandastable import Table

from app import _state
from app._deps import *  # noqa: F401,F403
from app.core.data_manager import read_students_from_db
from app.core.utils import Utils
from app.ui.theme import Theme
from qapp.editors.import_preview import ImportPreviewWindow
from qapp.editors.student_import import ImportStudent, parse_file

STUDENT_COLUMNS = [
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Средний балл",
    "Уровень",
    "Уч. год",
    "Школа",
    "ID",
]


class StudentsEditorWindow:
    """Окно редактирования таблицы учеников."""

    def __init__(self, parent=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = getattr(_state, "filepath", "") or ""
        self.utils = getattr(_state, "utils", None)
        self.db_path = os.path.join(self.filepath, "database.db")
        self.df = None
        self.table = None
        self.root = None
        self.stats_badge = None
        self._show_table()

    def _load_data(self):
        """Загрузка данных из таблицы students в database.db."""
        students = read_students_from_db(self.db_path)
        rows = [
            [
                s.get("klass", ""),
                s.get("lname", ""),
                s.get("fname", ""),
                s.get("och", ""),
                s.get("avg", 0.0),
                s.get("level", 0),
                s.get("academic_year", ""),
                s.get("school", ""),
                s.get("id", ""),
            ]
            for s in students
        ]
        self.df = pd.DataFrame(rows, columns=STUDENT_COLUMNS)

    def _save_data(self):
        """Сохранение данных в таблицу students в database.db."""
        if self.df is None:
            return
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            # Проверяем и добавляем колонки при необходимости
            c.execute("PRAGMA table_info(students)")
            existing_cols = {row[1] for row in c.fetchall()}
            if "academic_year" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
            if "school" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")

            existing_ids = {
                int(r[0]) for r in c.execute("SELECT id FROM students").fetchall()
            }
            seen_ids = set()
            for _, row in self.df.iterrows():
                klass = str(row.get("Класс", "") or "").strip()
                lname = str(row.get("Фамилия", "") or "").strip()
                fname = str(row.get("Имя", "") or "").strip()
                och = str(row.get("Отчество", "") or "").strip()
                academic_year = str(row.get("Уч. год", "") or "").strip()
                school = str(row.get("Школа", "") or "").strip()
                try:
                    avg = float(str(row.get("Средний балл", 0) or 0).replace(",", "."))
                except ValueError:
                    avg = 0.0
                try:
                    level = int(str(row.get("Уровень", 0) or 0))
                except ValueError:
                    level = 0
                raw_id = row.get("ID")
                if raw_id is None or str(raw_id).strip() == "":
                    c.execute(
                        "INSERT INTO students (klass, lname, fname, och, avg, level, skills, academic_year, school) "
                        "VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?)",
                        (klass, lname, fname, och, avg, level, academic_year, school),
                    )
                    seen_ids.add(int(c.lastrowid))
                else:
                    sid = int(raw_id)
                    seen_ids.add(sid)
                    if sid in existing_ids:
                        c.execute(
                            "UPDATE students "
                            "SET klass=?, lname=?, fname=?, och=?, avg=?, level=?, academic_year=?, school=? "
                            "WHERE id=?",
                            (klass, lname, fname, och, avg, level, academic_year, school, sid),
                        )
                    else:
                        c.execute(
                            "INSERT INTO students "
                            "(id, klass, lname, fname, och, avg, level, skills, academic_year, school) "
                            "VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?)",
                            (sid, klass, lname, fname, och, avg, level, academic_year, school),
                        )

            removed_ids = existing_ids - seen_ids
            for sid in removed_ids:
                c.execute("DELETE FROM students WHERE id=?", (sid,))

            conn.commit()
            conn.close()
            messagebox.showinfo("Сохранено", "Данные учеников сохранены в database.db.", parent=self.root)
            self._load_data()
            self._update_table()
        except Exception as e:
            messagebox.showerror("Ошибка сохранения", str(e), parent=self.root)

    def _update_table(self):
        """Обновление таблицы."""
        self.table.model.df = self.df
        self.table.redraw()
        self._update_badge()

    def _update_badge(self):
        """Обновляет счетчик учеников в шапке."""
        if self.stats_badge and self.df is not None:
            self.stats_badge.config(text=f"Всего учеников: {len(self.df)}")

    def _on_import_success(self):
        """Перезагрузка данных в таблице после импорта."""
        self._load_data()
        self._update_table()

    def _add_multiple(self):
        """Открывает окно массового добавления нескольких учеников и импорта из файлов."""
        initial_students = [ImportStudent() for _ in range(5)]
        ImportPreviewWindow(
            students=initial_students,
            source_title="Массовое добавление / Импорт",
            parent=self.root,
            on_success=self._on_import_success,
        )

    def _add_entry(self):
        """Двухпанельный диалог добавления учеников с очередью в правом списке."""
        dialog = Toplevel(self.root)
        dialog.title("Добавление учеников")
        dialog.configure(bg=Theme.BG_BASE)
        dialog.transient(self.root)
        dialog.grab_set()

        w, h = 980, 580
        dialog.geometry(f"{w}x{h}")
        self.root.update_idletasks()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        rw, rh = self.root.winfo_width(), self.root.winfo_height()
        if rw > 100 and rh > 100:
            dialog.geometry(f"{w}x{h}+{rx + (rw - w) // 2}+{ry + (rh - h) // 2}")

        pending_records = []

        # ---------------------------------------------------------------------
        # Верхняя панель (Header)
        # ---------------------------------------------------------------------
        header_frame = Frame(dialog, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        header_frame.pack(fill=tk.X, padx=14, pady=(10, 6))

        h_inner = Frame(header_frame, bg=Theme.BG_PANEL, padx=14, pady=10)
        h_inner.pack(fill=tk.X)

        title_box = Frame(h_inner, bg=Theme.BG_PANEL)
        title_box.pack(side=tk.LEFT)

        Label(
            title_box,
            text="Добавление новых учеников",
            font=Theme.FONT_XLARGE,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w")

        Label(
            title_box,
            text="Заполните анкету слева и добавьте учеников в список перед сохранением",
            font=Theme.FONT_SMALL,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_TERTIARY,
        ).pack(anchor="w", pady=(2, 0))

        pending_badge = Label(
            h_inner,
            text="В списке: 0 учеников",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.PRIMARY_LIGHT,
            fg=Theme.PRIMARY,
            padx=14,
            pady=6,
        )
        pending_badge.pack(side=tk.RIGHT)

        # ---------------------------------------------------------------------
        # Центральная часть: Слева - Анкета, Справа - Список
        # ---------------------------------------------------------------------
        main_content = Frame(dialog, bg=Theme.BG_BASE)
        main_content.pack(fill=tk.BOTH, expand=True, padx=14, pady=4)

        # --- Левая колонка: Анкета ученика ---
        form_card = Frame(main_content, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID, width=380)
        form_card.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 6))
        form_card.pack_propagate(False)

        form_inner = Frame(form_card, bg=Theme.BG_PANEL, padx=16, pady=14)
        form_inner.pack(fill=tk.BOTH, expand=True)

        Label(
            form_inner,
            text="Анкета ученика",
            font=Theme.FONT_LARGE_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(0, 10))

        existing_classes = []
        if self.df is not None and "Класс" in self.df.columns:
            existing_classes = sorted({str(c).strip() for c in self.df["Класс"] if str(c).strip()})

        # Поле: Класс
        Label(
            form_inner,
            text="Класс *",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(2, 1))

        class_var = tk.StringVar(value=existing_classes[0] if existing_classes else "")
        class_combo = ttk.Combobox(
            form_inner,
            textvariable=class_var,
            values=existing_classes,
            font=Theme.FONT_NORMAL,
        )
        class_combo.pack(fill=tk.X, pady=(0, 6))

        # Поле: Фамилия
        Label(
            form_inner,
            text="Фамилия *",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(2, 1))

        surname_entry = Entry(form_inner, font=Theme.FONT_NORMAL)
        surname_entry.pack(fill=tk.X, pady=(0, 6))
        Theme.fix_cyrillic_input(surname_entry)

        # Поле: Имя
        Label(
            form_inner,
            text="Имя *",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(2, 1))

        name_entry = Entry(form_inner, font=Theme.FONT_NORMAL)
        name_entry.pack(fill=tk.X, pady=(0, 6))
        Theme.fix_cyrillic_input(name_entry)

        # Поле: Отчество
        Label(
            form_inner,
            text="Отчество *",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(2, 1))

        patronymic_entry = Entry(form_inner, font=Theme.FONT_NORMAL)
        patronymic_entry.pack(fill=tk.X, pady=(0, 6))
        Theme.fix_cyrillic_input(patronymic_entry)

        # Поля: Учебный год и Школа
        curr_year = getattr(_state, "current_academic_year", "") or ""
        curr_school = getattr(_state, "current_school", "") or ""

        Label(
            form_inner,
            text="Учебный год",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(2, 1))

        year_entry = Entry(form_inner, font=Theme.FONT_NORMAL)
        if curr_year:
            year_entry.insert(0, curr_year)
        year_entry.pack(fill=tk.X, pady=(0, 6))
        Theme.fix_cyrillic_input(year_entry)

        Label(
            form_inner,
            text="Школа",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(anchor="w", pady=(2, 1))

        school_entry = Entry(form_inner, font=Theme.FONT_NORMAL)
        if curr_school:
            school_entry.insert(0, curr_school)
        school_entry.pack(fill=tk.X, pady=(0, 8))
        Theme.fix_cyrillic_input(school_entry)

        form_status_lbl = Label(
            form_inner,
            text="",
            font=Theme.FONT_SMALL,
            bg=Theme.BG_PANEL,
            fg=Theme.DANGER,
        )
        form_status_lbl.pack(anchor="w", pady=(0, 8))

        btn_add_to_list = ttk.Button(
            form_inner,
            text="Добавить в список ->",
            style="Accent.TButton",
        )
        btn_add_to_list.pack(fill=tk.X, pady=(2, 0))

        # --- Правая колонка: Список добавленных учеников ---
        list_card = Frame(main_content, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        list_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))

        list_inner = Frame(list_card, bg=Theme.BG_PANEL, padx=14, pady=12)
        list_inner.pack(fill=tk.BOTH, expand=True)

        list_top_row = Frame(list_inner, bg=Theme.BG_PANEL)
        list_top_row.pack(fill=tk.X, pady=(0, 8))

        Label(
            list_top_row,
            text="Подготовленные записи к внесению",
            font=Theme.FONT_LARGE_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT)

        btn_import_file = ttk.Button(
            list_top_row,
            text="Импорт из файла",
            style="Accent.TButton",
        )
        btn_import_file.pack(side=tk.RIGHT)

        # Treeview таблица очереди
        tree_container = Frame(list_inner, bg=Theme.BG_PANEL)
        tree_container.pack(fill=tk.BOTH, expand=True)

        tree_cols = ("num", "klass", "lname", "fname", "och", "year", "school")
        tree = ttk.Treeview(
            tree_container,
            columns=tree_cols,
            show="headings",
            selectmode="browse",
            style="Treeview",
        )

        tree.heading("num", text="№")
        tree.heading("klass", text="Класс")
        tree.heading("lname", text="Фамилия")
        tree.heading("fname", text="Имя")
        tree.heading("och", text="Отчество")
        tree.heading("year", text="Уч. год")
        tree.heading("school", text="Школа")

        tree.column("num", width=36, anchor="center")
        tree.column("klass", width=70, anchor="center")
        tree.column("lname", width=120, anchor="w")
        tree.column("fname", width=110, anchor="w")
        tree.column("och", width=120, anchor="w")
        tree.column("year", width=85, anchor="center")
        tree.column("school", width=120, anchor="w")

        tree_scroll = ttk.Scrollbar(tree_container, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=tree_scroll.set)

        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Кнопки под списком
        list_btn_row = Frame(list_inner, bg=Theme.BG_PANEL)
        list_btn_row.pack(fill=tk.X, pady=(8, 0))

        btn_del_selected = ttk.Button(
            list_btn_row,
            text="Удалить выбранного",
            style="TButton",
        )
        btn_del_selected.pack(side=tk.LEFT, padx=(0, 6))

        btn_clear_list = ttk.Button(
            list_btn_row,
            text="Очистить список",
            style="TButton",
        )
        btn_clear_list.pack(side=tk.LEFT)

        # ---------------------------------------------------------------------
        # Нижняя панель (Footer)
        # ---------------------------------------------------------------------
        footer_frame = Frame(dialog, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        footer_frame.pack(fill=tk.X, padx=14, pady=(6, 10))

        f_inner = Frame(footer_frame, bg=Theme.BG_PANEL, padx=14, pady=10)
        f_inner.pack(fill=tk.X)

        Label(
            f_inner,
            text="Ученики из правого списка будут внесены в общую таблицу по нажатию кнопки справа.",
            font=Theme.FONT_SMALL,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_TERTIARY,
        ).pack(side=tk.LEFT)

        btn_commit = ttk.Button(
            f_inner,
            text="Внести в общую таблицу (0)",
            style="Success.TButton",
        )
        btn_commit.pack(side=tk.RIGHT, padx=(8, 0))

        btn_cancel = ttk.Button(
            f_inner,
            text="Отмена",
            style="TButton",
            command=dialog.destroy,
        )
        btn_cancel.pack(side=tk.RIGHT)

        # ---------------------------------------------------------------------
        # Логика работы диалога
        # ---------------------------------------------------------------------
        def _refresh_tree_view():
            for item in tree.get_children():
                tree.delete(item)

            for idx, rec in enumerate(pending_records, start=1):
                tree.insert(
                    "",
                    tk.END,
                    values=(
                        idx,
                        rec["Класс"],
                        rec["Фамилия"],
                        rec["Имя"],
                        rec["Отчество"],
                        rec["Уч. год"],
                        rec["Школа"],
                    ),
                )

            count = len(pending_records)
            pending_badge.config(text=f"В списке: {count} уч.")
            btn_commit.config(text=f"Внести в общую таблицу ({count})")

        def _get_form_record(show_error=True):
            k = class_combo.get().strip()
            l = surname_entry.get().strip()
            fn = name_entry.get().strip()
            o = patronymic_entry.get().strip()
            ay = year_entry.get().strip()
            sch = school_entry.get().strip()

            if not k or not l or not fn or not o:
                if show_error:
                    form_status_lbl.config(
                        text="Заполните класс, фамилию, имя и отчество.",
                        fg=Theme.DANGER,
                    )
                return None

            form_status_lbl.config(text="")
            return {
                "Класс": k,
                "Фамилия": l,
                "Имя": fn,
                "Отчество": o,
                "Средний балл": 3.0,
                "Уровень": 0,
                "Уч. год": ay,
                "Школа": sch,
                "ID": "",
            }

        def on_add_to_list():
            rec = _get_form_record(show_error=True)
            if not rec:
                return

            pending_records.append(rec)
            _refresh_tree_view()

            # Очищаем только поля ФИО
            surname_entry.delete(0, tk.END)
            name_entry.delete(0, tk.END)
            patronymic_entry.delete(0, tk.END)

            form_status_lbl.config(
                text=f"{rec['Фамилия']} {rec['Имя']} добавлен в список.",
                fg=Theme.SUCCESS,
            )
            surname_entry.focus()

        def on_delete_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning(
                    "Предупреждение",
                    "Выберите запись в правом списке для удаления.",
                    parent=dialog,
                )
                return

            item = sel[0]
            values = tree.item(item, "values")
            if values:
                try:
                    idx = int(values[0]) - 1
                except (ValueError, TypeError):
                    return
                if 0 <= idx < len(pending_records):
                    pending_records.pop(idx)
                    _refresh_tree_view()

        def on_import_file():
            filepath = filedialog.askopenfilename(
                title="Выберите файл с учениками для импорта",
                filetypes=[
                    ("Все поддерживаемые форматы", "*.xlsx *.csv *.txt *.tsv"),
                    ("Книги Excel (*.xlsx)", "*.xlsx"),
                    ("Файлы CSV (*.csv)", "*.csv"),
                    ("Текстовые файлы (*.txt, *.tsv)", "*.txt *.tsv"),
                ],
                parent=dialog,
            )
            if not filepath:
                return

            res = parse_file(filepath)
            if res.parse_errors and not res.students:
                messagebox.showerror(
                    "Ошибка чтения",
                    "Не удалось прочитать файл:\n" + "\n".join(res.parse_errors[:5]),
                    parent=dialog,
                )
                return

            if not res.students:
                messagebox.showinfo(
                    "Пустой файл",
                    "В файле не найдено записей учеников.",
                    parent=dialog,
                )
                return

            default_year = year_entry.get().strip() or getattr(_state, "current_academic_year", "") or ""
            default_school = school_entry.get().strip() or getattr(_state, "current_school", "") or ""
            default_klass = class_combo.get().strip()

            imported_recs = []
            for st in res.students:
                k = st.klass.strip() or default_klass
                l = st.lname.strip()
                fn = st.fname.strip()
                o = st.och.strip()
                ay = st.academic_year.strip() or default_year
                sch = st.school.strip() or default_school

                imported_recs.append({
                    "Класс": k,
                    "Фамилия": l,
                    "Имя": fn,
                    "Отчество": o,
                    "Средний балл": 3.0,
                    "Уровень": 0,
                    "Уч. год": ay,
                    "Школа": sch,
                    "ID": "",
                })

            if pending_records:
                choice = messagebox.askyesnocancel(
                    "Импорт записей",
                    f"Найдено {len(imported_recs)} учеников в файле.\n\n"
                    "Нажмите 'Да' — чтобы ДОБАВИТЬ их к текущему списку.\n"
                    "Нажмите 'Нет' — чтобы ЗАМЕНИТЬ текущий список.\n"
                    "Нажмите 'Отмена' — чтобы отменить действие.",
                    parent=dialog,
                )
                if choice is True:
                    pending_records.extend(imported_recs)
                elif choice is False:
                    pending_records.clear()
                    pending_records.extend(imported_recs)
                else:
                    return
            else:
                pending_records.extend(imported_recs)

            _refresh_tree_view()
            form_status_lbl.config(
                text=f"Загружено {len(imported_recs)} уч. из файла.",
                fg=Theme.SUCCESS,
            )

        def on_clear_list():
            if not pending_records:
                return
            if messagebox.askyesno(
                "Подтверждение",
                "Очистить весь подготовленный список?",
                parent=dialog,
            ):
                pending_records.clear()
                _refresh_tree_view()

        def on_commit_all():
            # Если в форме остался заполненный ученик, добавляем его
            uncommitted = _get_form_record(show_error=False)
            if uncommitted:
                pending_records.append(uncommitted)

            if not pending_records:
                messagebox.showwarning(
                    "Пустой список",
                    "Добавьте хотя бы одного ученика в список перед внесением.",
                    parent=dialog,
                )
                return

            count = len(pending_records)
            new_df = pd.DataFrame(pending_records, columns=self.df.columns)
            self.df = pd.concat([self.df, new_df], ignore_index=True)
            self._update_table()
            dialog.destroy()
            messagebox.showinfo(
                "Готово",
                f"Добавлено {count} уч. в таблицу.\n"
                "Нажмите «Сохранить в базу» чтобы записать изменения в базу данных.",
                parent=self.root,
            )

        btn_add_to_list.config(command=on_add_to_list)
        btn_import_file.config(command=on_import_file)
        btn_del_selected.config(command=on_delete_selected)
        btn_clear_list.config(command=on_clear_list)
        btn_commit.config(command=on_commit_all)

        _refresh_tree_view()
        surname_entry.focus()

    def _show_table(self):
        """Отображение таблицы со стильным верхним тулбаром."""
        self.root = Toplevel(_state.nachalo)
        self.root.title("Редактор таблицы учеников")
        self.root.configure(bg=Theme.BG_BASE)
        Utils.maximize_window(self.root)

        self._load_data()

        # =========================================================================
        # 1. Верхний кард: Заголовок и Кнопки действий (Toolbar)
        # =========================================================================
        header_card = Frame(self.root, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        header_card.pack(fill=tk.X, padx=14, pady=(10, 6))

        header_inner = Frame(header_card, bg=Theme.BG_PANEL, padx=14, pady=10)
        header_inner.pack(fill=tk.X)

        # Верхний ряд: Название раздела + Бейдж со счетчиком
        top_row = Frame(header_inner, bg=Theme.BG_PANEL)
        top_row.pack(fill=tk.X, pady=(0, 8))

        title_label = Label(
            top_row,
            text="База данных учащихся",
            font=Theme.FONT_XLARGE,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        )
        title_label.pack(side=tk.LEFT)

        count_text = f"Всего учеников: {len(self.df) if self.df is not None else 0}"
        self.stats_badge = Label(
            top_row,
            text=count_text,
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.PRIMARY_LIGHT,
            fg=Theme.PRIMARY,
            padx=12,
            pady=4,
        )
        self.stats_badge.pack(side=tk.RIGHT)

        # Нижний ряд: Кнопки действий
        action_row = Frame(header_inner, bg=Theme.BG_PANEL)
        action_row.pack(fill=tk.X)

        # Кнопка добавления учеников (включает ввод и импорт)
        btn_add = ttk.Button(
            action_row,
            text="Добавить учеников",
            style="Accent.TButton",
            command=self._add_entry,
        )
        btn_add.pack(side=tk.LEFT, padx=(0, 12))

        # Разделитель
        sep1 = Frame(action_row, bg=Theme.BORDER, width=2, height=26)
        sep1.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12))

        # Кнопки сохранения и пересчета
        btn_save = ttk.Button(
            action_row,
            text="Сохранить в базу",
            style="Success.TButton",
            command=self._save_data,
        )
        btn_save.pack(side=tk.LEFT, padx=(0, 6))

        if self.utils and hasattr(self.utils, "pere_stat"):
            btn_recalc = ttk.Button(
                action_row,
                text="Пересчитать ср. балл",
                style="TButton",
                command=self.utils.pere_stat,
            )
            btn_recalc.pack(side=tk.LEFT, padx=(0, 6))

        # Кнопка закрытия справа
        btn_close = ttk.Button(
            action_row,
            text="Закрыть",
            style="TButton",
            command=self.root.destroy,
        )
        btn_close.pack(side=tk.RIGHT)

        # =========================================================================
        # 2. Центральная область: Таблица учеников (pandastable)
        # =========================================================================
        table_container = Frame(self.root, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        table_container.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 6))

        self.table = Table(
            table_container,
            dataframe=self.df,
            showtoolbar=False,
            showstatusbar=True,
        )
        self.table.show()

        # Настраиваем ширины колонок для удобного отображения
        col_widths = {
            "ID": 50,
            "Класс": 70,
            "Фамилия": 160,
            "Имя": 140,
            "Отчество": 160,
            "Средний балл": 110,
            "Уровень": 75,
            "Уч. год": 95,
            "Школа": 160,
        }
        for col, width in col_widths.items():
            self.table.columnwidths[col] = width
        self.table.redraw()

        # =========================================================================
        # 3. Нижняя строка подсказки
        # =========================================================================
        footer = Frame(self.root, bg=Theme.BG_BASE)
        footer.pack(fill=tk.X, padx=18, pady=(0, 8))

        Label(
            footer,
            text="Вы можете редактировать любые ячейки прямо в таблице. После внесения правок нажмите «Сохранить в базу».",
            font=Theme.FONT_SMALL,
            bg=Theme.BG_BASE,
            fg=Theme.TEXT_TERTIARY,
        ).pack(side=tk.LEFT)
