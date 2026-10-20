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

from app import _state
from app._deps import *  # noqa: F401,F403
from app.core.data_manager import read_students_from_db
from app.core.utils import Utils
from app.ui.theme import Theme
from app.editors.import_preview import ImportPreviewWindow
from app.editors.student_import import ImportStudent, bulk_insert, parse_file

STUDENT_COLUMNS = [
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Средний балл",
    "Уровень",
    "Уч. год",
    "Школа",
    "Сдаёт ОГЭ",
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
        self.tree = None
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
                int(s.get("is_exam", 0) or 0),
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
            if "is_exam" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN is_exam INTEGER NOT NULL DEFAULT 0")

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
                    is_exam = int(row.get("Сдаёт ОГЭ", 0) or 0)
                except (ValueError, TypeError):
                    is_exam = 0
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
                        "INSERT INTO students (klass, lname, fname, och, avg, level, skills, academic_year, school, is_exam) "
                        "VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)",
                        (klass, lname, fname, och, avg, level, academic_year, school, is_exam),
                    )
                    seen_ids.add(int(c.lastrowid))
                else:
                    sid = int(raw_id)
                    seen_ids.add(sid)
                    if sid in existing_ids:
                        c.execute(
                            "UPDATE students "
                            "SET klass=?, lname=?, fname=?, och=?, avg=?, level=?, academic_year=?, school=?, is_exam=? "
                            "WHERE id=?",
                            (klass, lname, fname, och, avg, level, academic_year, school, is_exam, sid),
                        )
                    else:
                        c.execute(
                            "INSERT INTO students "
                            "(id, klass, lname, fname, och, avg, level, skills, academic_year, school, is_exam) "
                            "VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)",
                            (sid, klass, lname, fname, och, avg, level, academic_year, school, is_exam),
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
        """Перезаполняет Treeview из self.df."""
        if self.tree is None or self.df is None:
            return
        self.tree.delete(*self.tree.get_children())
        for _, row in self.df.iterrows():
            tag = "odd" if (_ % 2 == 0) else "even"
            is_exam_val = int(row.get("Сдаёт ОГЭ", 0) or 0)
            self.tree.insert(
                "",
                tk.END,
                iid=str(row.get("ID", "")),
                values=(
                    str(row.get("ID", "") or ""),
                    str(row.get("Класс", "") or ""),
                    str(row.get("Фамилия", "") or ""),
                    str(row.get("Имя", "") or ""),
                    str(row.get("Отчество", "") or ""),
                    f"{float(row.get('Средний балл', 3.0) or 3.0):.2f}",
                    str(row.get("Уровень", 0) or 0),
                    str(row.get("Уч. год", "") or ""),
                    str(row.get("Школа", "") or ""),
                    "✔ Да" if is_exam_val else "—",
                ),
                tags=(tag,),
            )
        self._update_badge()

    def _update_badge(self):
        """Обновляет счетчик учеников в шапке."""
        if self.stats_badge and self.df is not None:
            total = len(self.df)
            exam_count = int((self.df["Сдаёт ОГЭ"] == 1).sum()) if "Сдаёт ОГЭ" in self.df.columns else 0
            self.stats_badge.config(text=f"Всего: {total} | Сдают ОГЭ: {exam_count}")

    def _on_tree_double_click(self, event):
        """Двойной клик по строке переключает статус сдачи ОГЭ."""
        item = self.tree.identify_row(event.y)
        if item:
            self._toggle_exam_status()

    def _toggle_exam_status(self, set_val=None):
        """Переключает или устанавливает статус сдачи ОГЭ для выбранных строк."""
        selection = self.tree.selection()
        if not selection or self.df is None:
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            for iid in selection:
                mask = self.df["ID"].astype(str) == str(iid)
                if not mask.any():
                    continue
                curr = int(self.df.loc[mask, "Сдаёт ОГЭ"].iloc[0] or 0)
                new_val = (1 - curr) if set_val is None else int(set_val)
                self.df.loc[mask, "Сдаёт ОГЭ"] = new_val

                try:
                    sid = int(iid)
                    c.execute("UPDATE students SET is_exam=? WHERE id=?", (new_val, sid))
                except ValueError:
                    pass

                if self.tree.exists(iid):
                    self.tree.set(iid, "exam", "✔ Да" if new_val else "—")
            conn.commit()
            conn.close()
            self._update_badge()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось обновить статус: {e}", parent=self.root)

    def _on_import_success(self):
        """Перезагрузка данных в таблице после импорта."""
        self._load_data()
        self._update_table()

    def _delete_selected(self):
        """Удаляет выбранных в Treeview учеников из БД и таблицы."""
        selection = self.tree.selection()
        if not selection:
            messagebox.showwarning(
                "Не выбрано",
                "Выберите одного или нескольких учеников в таблице для удаления.",
                parent=self.root,
            )
            return

        # Собираем имена для подтверждения
        names = []
        for iid in selection:
            vals = self.tree.item(iid, "values")
            if vals:
                names.append(f"{vals[2]} {vals[3]}")  # Фамилия Имя

        preview = "\n".join(names[:10])
        if len(names) > 10:
            preview += f"\n... и ещё {len(names) - 10}"

        if not messagebox.askyesno(
            "Подтверждение удаления",
            f"Удалить {len(names)} уч. из базы данных?\n\n{preview}",
            parent=self.root,
        ):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            ids_to_delete = []
            for iid in selection:
                try:
                    ids_to_delete.append(int(iid))
                except ValueError:
                    pass
            if ids_to_delete:
                placeholders = ",".join("?" * len(ids_to_delete))
                c.execute(f"DELETE FROM students WHERE id IN ({placeholders})", ids_to_delete)
            conn.commit()
            conn.close()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e), parent=self.root)
            return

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

        w, h = 1280, 780
        dialog.resizable(True, True)
        dialog.minsize(980, 620)
        self.root.update_idletasks()
        # Центрируем по экрану
        sw = dialog.winfo_screenwidth()
        sh = dialog.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        dialog.geometry(f"{w}x{h}+{x}+{y}")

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
        form_card = Frame(main_content, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID, width=420)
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

            # Преобразуем в ImportStudent и вставляем напрямую в БД
            # (SQLite выдаст ID сразу — после перечитывания они появятся в таблице)
            students_to_insert = [
                ImportStudent(
                    klass=r["Класс"],
                    lname=r["Фамилия"],
                    fname=r["Имя"],
                    och=r["Отчество"],
                    academic_year=r["Уч. год"],
                    school=r["Школа"],
                )
                for r in pending_records
            ]

            try:
                inserted = bulk_insert(self.db_path, students_to_insert)
            except Exception as exc:
                messagebox.showerror(
                    "Ошибка записи",
                    f"Не удалось сохранить учеников в базу данных:\n{exc}",
                    parent=dialog,
                )
                return

            # Перечитываем таблицу из БД — ID теперь заполнены
            self._load_data()
            self._update_table()
            dialog.destroy()
            messagebox.showinfo(
                "Готово",
                f"Добавлено и сохранено: {inserted} уч.",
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
        """Отображение таблицы учеников с тулбаром и Treeview."""
        self.root = Toplevel(_state.nachalo)
        self.root.title("Редактор таблицы учеников")
        self.root.configure(bg=Theme.BG_BASE)
        Utils.maximize_window(self.root)

        self._load_data()

        # =========================================================================
        # 1. Шапка: заголовок + бейдж
        # =========================================================================
        header_card = Frame(self.root, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        header_card.pack(fill=tk.X, padx=14, pady=(10, 6))

        header_inner = Frame(header_card, bg=Theme.BG_PANEL, padx=14, pady=10)
        header_inner.pack(fill=tk.X)

        top_row = Frame(header_inner, bg=Theme.BG_PANEL)
        top_row.pack(fill=tk.X, pady=(0, 8))

        Label(
            top_row,
            text="База данных учащихся",
            font=Theme.FONT_XLARGE,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT)

        count = len(self.df) if self.df is not None else 0
        self.stats_badge = Label(
            top_row,
            text=f"Всего учеников: {count}",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.PRIMARY_LIGHT,
            fg=Theme.PRIMARY,
            padx=12,
            pady=4,
        )
        self.stats_badge.pack(side=tk.RIGHT)

        # =========================================================================
        # 2. Тулбар: кнопки действий
        # =========================================================================
        action_row = Frame(header_inner, bg=Theme.BG_PANEL)
        action_row.pack(fill=tk.X)

        ttk.Button(
            action_row,
            text="Добавить учеников",
            style="Accent.TButton",
            command=self._add_entry,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            action_row,
            text="Удалить выбранных",
            style="Danger.TButton",
            command=self._delete_selected,
        ).pack(side=tk.LEFT, padx=(0, 12))

        Frame(action_row, bg=Theme.BORDER, width=2, height=26).pack(
            side=tk.LEFT, fill=tk.Y, padx=(0, 12)
        )

        ttk.Button(
            action_row,
            text="⭐ Сдаёт ОГЭ",
            style="Accent.TButton",
            command=lambda: self._toggle_exam_status(1),
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            action_row,
            text="Снять отметку",
            style="TButton",
            command=lambda: self._toggle_exam_status(0),
        ).pack(side=tk.LEFT, padx=(0, 12))

        Frame(action_row, bg=Theme.BORDER, width=2, height=26).pack(
            side=tk.LEFT, fill=tk.Y, padx=(0, 12)
        )

        ttk.Button(
            action_row,
            text="Сохранить изменения",
            style="Success.TButton",
            command=self._save_data,
        ).pack(side=tk.LEFT, padx=(0, 6))

        if self.utils and hasattr(self.utils, "pere_stat"):
            ttk.Button(
                action_row,
                text="Пересчитать ср. балл",
                style="TButton",
                command=self.utils.pere_stat,
            ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            action_row,
            text="Закрыть",
            style="TButton",
            command=self.root.destroy,
        ).pack(side=tk.RIGHT)

        # =========================================================================
        # 3. Строка поиска
        # =========================================================================
        search_card = Frame(self.root, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        search_card.pack(fill=tk.X, padx=14, pady=(0, 6))

        search_inner = Frame(search_card, bg=Theme.BG_PANEL, padx=14, pady=8)
        search_inner.pack(fill=tk.X)

        Label(
            search_inner,
            text="Поиск:",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT, padx=(0, 6))

        self._search_var = tk.StringVar()
        search_entry = Entry(
            search_inner,
            textvariable=self._search_var,
            font=Theme.FONT_NORMAL,
            width=30,
        )
        search_entry.pack(side=tk.LEFT, padx=(0, 8))
        Theme.fix_cyrillic_input(search_entry)

        Label(
            search_inner,
            text="Класс:",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT, padx=(0, 4))

        self._filter_class_var = tk.StringVar(value="Все")
        classes = ["Все"]
        if self.df is not None and "Класс" in self.df.columns:
            classes += sorted({str(c).strip() for c in self.df["Класс"] if str(c).strip()})
        class_combo = ttk.Combobox(
            search_inner,
            textvariable=self._filter_class_var,
            values=classes,
            font=Theme.FONT_NORMAL,
            width=8,
            state="readonly",
        )
        class_combo.pack(side=tk.LEFT, padx=(0, 8))

        Label(
            search_inner,
            text="Экзамен:",
            font=Theme.FONT_NORMAL_BOLD,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
        ).pack(side=tk.LEFT, padx=(6, 4))

        self._filter_exam_var = tk.StringVar(value="Все")
        exam_combo = ttk.Combobox(
            search_inner,
            textvariable=self._filter_exam_var,
            values=["Все", "Сдающие ОГЭ", "Не сдающие"],
            font=Theme.FONT_NORMAL,
            width=13,
            state="readonly",
        )
        exam_combo.pack(side=tk.LEFT, padx=(0, 8))

        self._selected_label = Label(
            search_inner,
            text="",
            font=Theme.FONT_SMALL,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_TERTIARY,
        )
        self._selected_label.pack(side=tk.RIGHT)

        # =========================================================================
        # 4. Центральная таблица — Treeview
        # =========================================================================
        table_card = Frame(self.root, bg=Theme.BG_PANEL, bd=1, relief=tk.SOLID)
        table_card.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 6))

        table_inner = Frame(table_card, bg=Theme.BG_PANEL, padx=6, pady=6)
        table_inner.pack(fill=tk.BOTH, expand=True)

        tree_cols = ("id", "klass", "lname", "fname", "och", "avg", "level", "year", "school", "exam")
        self.tree = ttk.Treeview(
            table_inner,
            columns=tree_cols,
            show="headings",
            selectmode="extended",
        )

        headings = {
            "id":     ("ID",          50,  "center"),
            "klass":  ("Класс",       75,  "center"),
            "lname":  ("Фамилия",     170, "w"),
            "fname":  ("Имя",         150, "w"),
            "och":    ("Отчество",    170, "w"),
            "avg":    ("Ср. балл",    90,  "center"),
            "level":  ("Уровень",     75,  "center"),
            "year":   ("Уч. год",     95,  "center"),
            "school": ("Школа",       180, "w"),
            "exam":   ("Сдаёт ОГЭ",   95,  "center"),
        }
        for col, (title, width, anchor) in headings.items():
            self.tree.heading(col, text=title, anchor=anchor,
                              command=lambda c=col: self._sort_tree(c))
            self.tree.column(col, width=width, anchor=anchor, minwidth=40)

        # Цветовое чередование строк
        self.tree.tag_configure("odd",  background="#FFFFFF")
        self.tree.tag_configure("even", background="#F5F7FA")

        vsb = ttk.Scrollbar(table_inner, orient=tk.VERTICAL,   command=self.tree.yview)
        hsb = ttk.Scrollbar(table_inner, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_inner.rowconfigure(0, weight=1)
        table_inner.columnconfigure(0, weight=1)

        # Обработчики событий таблицы
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<space>", lambda e: (self._toggle_exam_status(), "break")[1])

        # =========================================================================
        # 5. Подсказка внизу
        # =========================================================================
        footer = Frame(self.root, bg=Theme.BG_BASE)
        footer.pack(fill=tk.X, padx=18, pady=(0, 8))
        Label(
            footer,
            text="Двойной клик или Пробел — переключить статус «Сдаёт ОГЭ». Кнопки «⭐ Сдаёт ОГЭ» / «Снять отметку» для выбранных строк. "
                 "Ctrl+A — выделить всех, «Удалить выбранных» для удаления.",
            font=Theme.FONT_SMALL,
            bg=Theme.BG_BASE,
            fg=Theme.TEXT_TERTIARY,
            wraplength=950,
            justify=tk.LEFT,
        ).pack(side=tk.LEFT)

        # Заполняем таблицу данными
        self._update_table()

        # Фильтрация по поиску, классу и экзамену
        self._search_var.trace_add("write", lambda *_: self._apply_filter())
        self._filter_class_var.trace_add("write", lambda *_: self._apply_filter())
        self._filter_exam_var.trace_add("write", lambda *_: self._apply_filter())

        # Сортировка
        self._sort_col = None
        self._sort_reverse = False

    def _on_tree_select(self, _event=None):
        """Обновляет метку «выбрано N» при изменении выделения."""
        n = len(self.tree.selection())
        if n:
            self._selected_label.config(text=f"Выбрано: {n}")
        else:
            self._selected_label.config(text="")

    def _sort_tree(self, col: str):
        """Сортирует Treeview по нажатой колонке."""
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = False
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            items.sort(key=lambda t: float(t[0]) if t[0].replace(".", "", 1).isdigit() else t[0].lower(),
                       reverse=self._sort_reverse)
        except Exception:
            items.sort(key=lambda t: t[0].lower(), reverse=self._sort_reverse)
        for idx, (_, k) in enumerate(items):
            self.tree.move(k, "", idx)
            self.tree.item(k, tags=("odd" if idx % 2 == 0 else "even",))

    def _apply_filter(self):
        """Фильтрует строки Treeview по тексту поиска, классу и статусу экзамена."""
        query = self._search_var.get().strip().lower()
        klass_filter = self._filter_class_var.get()
        exam_filter = self._filter_exam_var.get()

        if self.df is None:
            return

        for child in self.tree.get_children():
            self.tree.detach(child)

        shown = 0
        all_items = list(self.df.iterrows())
        for idx, (_, row) in enumerate(all_items):
            klass = str(row.get("Класс", "") or "")
            if klass_filter != "Все" and klass != klass_filter:
                continue
            is_exam_val = int(row.get("Сдаёт ОГЭ", 0) or 0)
            if exam_filter == "Сдающие ОГЭ" and is_exam_val != 1:
                continue
            if exam_filter == "Не сдающие" and is_exam_val != 0:
                continue
            if query:
                searchable = " ".join([
                    klass,
                    str(row.get("Фамилия", "") or ""),
                    str(row.get("Имя", "") or ""),
                    str(row.get("Отчество", "") or ""),
                    str(row.get("Школа", "") or ""),
                ]).lower()
                if query not in searchable:
                    continue
            iid = str(row.get("ID", "") or "")
            tag = "odd" if shown % 2 == 0 else "even"
            if self.tree.exists(iid):
                self.tree.reattach(iid, "", tk.END)
                self.tree.item(iid, tags=(tag,))
                shown += 1
