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
from app.core import settings_repo
from app.core.data_manager import read_students_from_db
from app.core.utils import Utils
from app.ui import icons as ui_icons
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

    def __init__(self, parent=None, embedded=False, container=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.embedded = bool(embedded)
        self.container = container
        self.filepath = getattr(_state, "filepath", "") or ""
        self.utils = getattr(_state, "utils", None)
        self.db_path = os.path.join(self.filepath, "database.db")
        self.df = None
        self.tree = None
        self.root = None
        self.stats_badge = None
        self._show_table(embedded=self.embedded)

    def _msg_parent(self):
        """Возвращает окно для модальных сообщений (Frame → Toplevel)."""
        try:
            return self.root.winfo_toplevel()
        except Exception:
            return self.root

    def _default_year_filter(self):
        """Учебный год из настроек, который показывается по умолчанию."""
        year = ""
        if self.filepath:
            try:
                year = settings_repo.get_current_academic_year(self.filepath)
            except Exception:
                year = ""
        if not year:
            year = str(getattr(_state, "current_academic_year", "") or "")
        return year.strip()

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
            messagebox.showinfo("Сохранено", "Данные учеников сохранены в database.db.", parent=self._msg_parent())
            self._load_data()
            self._update_table()
        except Exception as e:
            messagebox.showerror("Ошибка сохранения", str(e), parent=self._msg_parent())

    def _clear_students_tree(self):
        """Удаляет все строки Treeview, включая скрытые через detach."""
        if self.tree is None:
            return

        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        # detach() убирает строку из get_children(), но не удаляет её из Treeview.
        # Такие строки нужно удалить по ID, иначе при следующей вставке Tk
        # выдаёт ошибку «Item N already exists».
        if self.df is not None and "ID" in self.df.columns:
            for value in self.df["ID"]:
                iid = str(value or "").strip()
                if not iid:
                    continue
                try:
                    if self.tree.exists(iid):
                        self.tree.delete(iid)
                except tk.TclError:
                    pass

    def _insert_student_row(self, row, index):
        """Добавляет одну строку ученика в Treeview."""
        iid = str(row.get("ID", "") or "").strip()
        if not iid:
            iid = f"new_{index}"
        tag = "odd" if index % 2 == 0 else "even"
        is_exam_val = int(row.get("Сдаёт ОГЭ", 0) or 0)
        self.tree.insert(
            "",
            tk.END,
            iid=iid,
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

    def _update_table(self):
        """Перезаполняет Treeview из self.df с учётом фильтров."""
        if self.tree is None or self.df is None:
            return

        if hasattr(self, "_filter_year_var"):
            self._apply_filter()
            return

        self._clear_students_tree()
        for index, (_, row) in enumerate(self.df.iterrows()):
            self._insert_student_row(row, index)
        self._update_badge()
        try:
            if len(self.df):
                self._students_empty_label.place_forget()
            else:
                self._students_empty_label.place(
                    relx=0.5, rely=0.5, anchor="center"
                )
        except Exception:
            pass
        self._draw_students_header()

    def _update_badge(self):
        """Обновляет сводные показатели в шапке."""
        if self.df is None:
            return

        summary_df = self.df
        year_filter_var = getattr(self, "_filter_year_var", None)
        selected_year = (
            year_filter_var.get().strip() if year_filter_var is not None else ""
        )
        if selected_year and selected_year != "Все" and "Уч. год" in self.df.columns:
            summary_df = self.df[
                self.df["Уч. год"].astype(str).str.strip() == selected_year
            ]

        total = len(summary_df)
        exam_count = 0
        if "Сдаёт ОГЭ" in summary_df.columns:
            exam_count = int((summary_df["Сдаёт ОГЭ"] == 1).sum())

        average = 0.0
        if "Средний балл" in summary_df.columns:
            values = []
            for value in summary_df["Средний балл"]:
                try:
                    values.append(float(str(value).replace(",", ".")))
                except (TypeError, ValueError):
                    pass
            if values:
                average = sum(values) / len(values)

        try:
            self._summary_total_label.config(text=str(total))
            self._summary_exam_label.config(text=str(exam_count))
            self._summary_avg_label.config(text=f"{average:.2f}")
            visible = (
                len(self.tree.get_children())
                if self.tree is not None
                else total
            )
            self._summary_visible_label.config(text=str(visible))
        except Exception:
            pass

        if self.stats_badge and self.df is not None:
            self.stats_badge.config(
                text=f"Всего: {total} | Сдают ОГЭ: {exam_count}"
            )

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
            messagebox.showerror("Ошибка", f"Не удалось обновить статус: {e}", parent=self._msg_parent())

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
                parent=self._msg_parent(),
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
            parent=self._msg_parent(),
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
            messagebox.showerror("Ошибка", str(e), parent=self._msg_parent())
            return

        self._load_data()
        self._update_table()

    def _add_multiple(self):
        """Открывает окно массового добавления нескольких учеников и импорта из файлов."""
        initial_students = [ImportStudent() for _ in range(5)]
        ImportPreviewWindow(
            students=initial_students,
            source_title="Массовое добавление / Импорт",
            parent=self._msg_parent(),
            on_success=self._on_import_success,
        )

    def _add_entry(self):
        """Двухпанельный диалог добавления учеников с очередью в правом списке."""
        dialog = Toplevel(self.root)
        dialog.title("Добавление учеников")
        dialog.configure(bg=Theme.BG_BASE)
        dialog.transient(self.root.winfo_toplevel())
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
                parent=self._msg_parent(),
            )

        btn_add_to_list.config(command=on_add_to_list)
        btn_import_file.config(command=on_import_file)
        btn_del_selected.config(command=on_delete_selected)
        btn_clear_list.config(command=on_clear_list)
        btn_commit.config(command=on_commit_all)

        _refresh_tree_view()
        surname_entry.focus()

    def _show_table(self, embedded=False):
        """Современная таблица учеников в отдельном окне или внутри админки."""
        students_bg = "#EEF2FF"
        students_surface = "#FFFFFF"
        students_border = "#E2E8F0"
        students_text = "#0F172A"
        students_muted = "#64748B"
        students_primary = "#2563EB"
        students_primary_hover = "#1D4ED8"
        students_primary_soft = "#DBEAFE"
        students_pale = "#EFF6FF"
        students_danger = "#E11D48"

        if embedded:
            self.root = self.container
            try:
                self.root.configure(bg=students_bg)
            except Exception:
                pass
        else:
            self.root = Toplevel(_state.nachalo)
            self.root.title("Пользователи")
            self.root.configure(bg=students_bg)
            Utils.maximize_window(self.root)

        self._load_data()

        def students_button(
            parent,
            text,
            command,
            primary=False,
            danger=False,
            compact=False,
        ):
            """Единый стиль кнопок раздела «Пользователи»."""
            bg = students_primary if primary else students_surface
            fg = "white" if primary else (
                students_danger if danger else students_text
            )
            active_bg = (
                students_primary_hover if primary else students_pale
            )
            active_fg = "white" if primary else (
                students_danger if danger else students_primary
            )
            return tk.Button(
                parent,
                text=text,
                command=command,
                bg=bg,
                fg=fg,
                activebackground=active_bg,
                activeforeground=active_fg,
                disabledforeground="#94A3B8",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=10 if compact else 14,
                pady=5 if compact else 7,
                font=(
                    Theme.FONT_FAMILY_UI,
                    9 if compact else 10,
                    "bold" if primary else "normal",
                ),
            )

        # ---- Шапка раздела ----
        header_card = Frame(
            self.root,
            bg=students_surface,
            highlightbackground=students_border,
            highlightthickness=1,
        )
        header_card.pack(fill=tk.X, padx=12, pady=(12, 8))

        header_inner = Frame(header_card, bg=students_surface)
        header_inner.pack(fill=tk.X, padx=16, pady=12)

        header_icon = ctk.CTkFrame(
            header_inner,
            width=44,
            height=44,
            corner_radius=12,
            fg_color=students_primary_soft,
        )
        header_icon.pack(side=tk.LEFT, padx=(0, 12))
        header_icon.pack_propagate(False)
        self._students_icon_ref = ui_icons.users(color=students_primary)
        ctk.CTkLabel(
            header_icon,
            text="",
            image=self._students_icon_ref,
        ).pack(expand=True)

        header_title = Frame(header_inner, bg=students_surface)
        header_title.pack(side=tk.LEFT, fill=tk.Y)
        Label(
            header_title,
            text="Пользователи",
            bg=students_surface,
            fg=students_text,
            font=(Theme.FONT_FAMILY_UI, 17, "bold"),
            anchor="w",
        ).pack(anchor="w")
        Label(
            header_title,
            text="База учащихся: классы, учебный год, школа и статус ОГЭ",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 9),
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        header_summary = Frame(header_inner, bg=students_surface)
        header_summary.pack(side=tk.RIGHT, fill=tk.Y)

        def add_summary_chip(title):
            chip = Frame(
                header_summary,
                bg=students_pale,
                highlightbackground=students_primary_soft,
                highlightthickness=1,
            )
            chip.pack(side=tk.LEFT, padx=(0, 6))
            value = Label(
                chip,
                text="0",
                bg=students_pale,
                fg=students_primary,
                font=(Theme.FONT_FAMILY_UI, 14, "bold"),
            )
            value.pack(anchor="w", padx=10, pady=(5, 0))
            Label(
                chip,
                text=title,
                bg=students_pale,
                fg=students_muted,
                font=(Theme.FONT_FAMILY_UI, 8),
            ).pack(anchor="w", padx=10, pady=(0, 5))
            return value

        self._summary_total_label = add_summary_chip("Всего")
        self._summary_visible_label = add_summary_chip("Показано")
        self._summary_exam_label = add_summary_chip("Сдают ОГЭ")
        self._summary_avg_label = add_summary_chip("Средний балл")

        self._save_btn = students_button(
            header_summary,
            "💾 Сохранить изменения",
            self._save_data,
            primary=True,
        )
        self._save_btn.pack(side=tk.LEFT, padx=(8, 0))

        # ---- Фильтры и действия ----
        toolbar_card = Frame(
            self.root,
            bg=students_surface,
            highlightbackground=students_border,
            highlightthickness=1,
        )
        toolbar_card.pack(fill=tk.X, padx=12, pady=(0, 8))

        filters = Frame(toolbar_card, bg=students_surface)
        filters.pack(fill=tk.X, padx=12, pady=(9, 4))

        Label(
            filters,
            text="Поиск:",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self._search_var = tk.StringVar()
        search_entry = ttk.Entry(
            filters, textvariable=self._search_var, width=30
        )
        search_entry.pack(side=tk.LEFT, padx=(0, 12))
        Theme.fix_cyrillic_input(search_entry)

        Label(
            filters,
            text="Класс:",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        classes = ["Все"]
        if self.df is not None and "Класс" in self.df.columns:
            classes += sorted(
                {
                    str(value).strip()
                    for value in self.df["Класс"]
                    if str(value).strip()
                }
            )
        self._filter_class_var = tk.StringVar(value="Все")
        class_combo = ttk.Combobox(
            filters,
            textvariable=self._filter_class_var,
            values=classes,
            font=(Theme.FONT_FAMILY_UI, 9),
            width=10,
            state="readonly",
        )
        class_combo.pack(side=tk.LEFT, padx=(0, 12))

        Label(
            filters,
            text="Уч. год:",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        years = ["Все"]
        if self.df is not None and "Уч. год" in self.df.columns:
            years += sorted(
                {
                    str(value).strip()
                    for value in self.df["Уч. год"]
                    if str(value).strip()
                },
                reverse=True,
            )
        default_year = self._default_year_filter()
        if default_year and default_year not in years:
            years.insert(1, default_year)
        self._filter_year_var = tk.StringVar(value=default_year or "Все")
        year_combo = ttk.Combobox(
            filters,
            textvariable=self._filter_year_var,
            values=years,
            font=(Theme.FONT_FAMILY_UI, 9),
            width=12,
            state="readonly",
        )
        year_combo.pack(side=tk.LEFT, padx=(0, 12))

        Label(
            filters,
            text="Экзамен:",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self._filter_exam_var = tk.StringVar(value="Все")
        exam_combo = ttk.Combobox(
            filters,
            textvariable=self._filter_exam_var,
            values=["Все", "Сдающие ОГЭ", "Не сдающие"],
            font=(Theme.FONT_FAMILY_UI, 9),
            width=13,
            state="readonly",
        )
        exam_combo.pack(side=tk.LEFT, padx=(0, 12))

        clear_btn = students_button(
            filters, "↺ Сбросить", self._clear_filters, compact=True
        )
        clear_btn.pack(side=tk.RIGHT)

        self._selected_label = Label(
            filters,
            text="",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 9),
        )
        self._selected_label.pack(side=tk.RIGHT, padx=(0, 10))

        actions = Frame(toolbar_card, bg=students_surface)
        actions.pack(fill=tk.X, padx=12, pady=(0, 9))

        students_button(
            actions,
            "➕ Добавить учеников",
            self._add_entry,
            primary=True,
        ).pack(side=tk.LEFT, padx=(0, 6))

        students_button(
            actions,
            "🗑 Удалить выбранных",
            self._delete_selected,
            danger=True,
        ).pack(side=tk.LEFT, padx=(0, 12))

        Frame(actions, bg=students_border, width=1, height=24).pack(
            side=tk.LEFT, fill=tk.Y, padx=(0, 12)
        )

        students_button(
            actions,
            "⭐ Сдаёт ОГЭ",
            lambda: self._toggle_exam_status(1),
            compact=True,
        ).pack(side=tk.LEFT, padx=(0, 6))

        students_button(
            actions,
            "Снять отметку",
            lambda: self._toggle_exam_status(0),
            compact=True,
        ).pack(side=tk.LEFT, padx=(0, 12))

        Frame(actions, bg=students_border, width=1, height=24).pack(
            side=tk.LEFT, fill=tk.Y, padx=(0, 12)
        )

        if self.utils and hasattr(self.utils, "pere_stat"):
            students_button(
                actions,
                "🔄 Пересчитать ср. балл",
                self._recalc_averages,
                compact=True,
            ).pack(side=tk.LEFT, padx=(0, 6))

        students_button(
            actions,
            "↻ Обновить",
            self._refresh_data,
            compact=True,
        ).pack(side=tk.LEFT)

        if not embedded:
            students_button(
                actions,
                "Закрыть",
                self.root.destroy,
                compact=True,
            ).pack(side=tk.RIGHT)

        # ---- Таблица ----
        table_card = Frame(
            self.root,
            bg=students_surface,
            highlightbackground=students_border,
            highlightthickness=1,
        )
        table_card.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        table_inner = Frame(table_card, bg=students_surface)
        table_inner.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        students_style = ttk.Style()
        try:
            students_style.configure(
                "Students.Treeview",
                rowheight=34,
                font=(Theme.FONT_FAMILY_UI, 11),
                background=students_surface,
                fieldbackground=students_surface,
                foreground=students_text,
                borderwidth=0,
            )
            students_style.map(
                "Students.Treeview",
                background=[("selected", students_primary_soft)],
                foreground=[("selected", students_primary_hover)],
            )
        except Exception:
            pass

        tree_cols = (
            "id",
            "klass",
            "lname",
            "fname",
            "och",
            "avg",
            "level",
            "year",
            "school",
            "exam",
        )
        headings = {
            "id": ("ID", 60, "center"),
            "klass": ("Класс", 65, "center"),
            "lname": ("Фамилия", 200, "w"),
            "fname": ("Имя", 170, "w"),
            "och": ("Отчество", 190, "w"),
            "avg": ("Ср. балл", 90, "center"),
            "level": ("Уровень", 80, "center"),
            "year": ("Уч. год", 110, "center"),
            "school": ("Школа", 250, "w"),
            "exam": ("Сдаёт ОГЭ", 110, "center"),
        }
        self._students_tree_columns = tree_cols
        self._students_headers = headings

        # Собственная шапка таблицы: на Windows нативная шапка Treeview
        # игнорирует цвет фона, поэтому рисуем её на Canvas.
        self._students_header_canvas = tk.Canvas(
            table_inner,
            height=34,
            bg=students_primary,
            highlightthickness=0,
            bd=0,
        )
        self._students_header_canvas.grid(
            row=0, column=0, sticky="ew"
        )
        header_spacer = Frame(
            table_inner, bg=students_primary, height=34
        )
        header_spacer.grid(row=0, column=1, sticky="nsew")

        self.tree = ttk.Treeview(
            table_inner,
            columns=tree_cols,
            show="",
            selectmode="extended",
            style="Students.Treeview",
        )

        for col, (title, width, anchor) in headings.items():
            self.tree.column(
                col,
                width=width,
                anchor=anchor,
                minwidth=40,
                stretch=col in ("lname", "school"),
            )

        self.tree.tag_configure("odd", background="#F8FAFC")
        self.tree.tag_configure("even", background=students_surface)

        vsb = ttk.Scrollbar(
            table_inner, orient=tk.VERTICAL, command=self.tree.yview
        )
        hsb = ttk.Scrollbar(
            table_inner, orient=tk.HORIZONTAL, command=self.tree.xview
        )

        def on_xscroll(first, last):
            hsb.set(first, last)
            self._draw_students_header()

        self.tree.configure(
            yscrollcommand=vsb.set, xscrollcommand=on_xscroll
        )

        self.tree.grid(row=1, column=0, sticky="nsew")
        vsb.grid(row=1, column=1, sticky="ns")
        hsb.grid(row=2, column=0, sticky="ew")
        table_inner.rowconfigure(1, weight=1)
        table_inner.columnconfigure(0, weight=1)

        self._students_empty_label = Label(
            table_inner,
            text="Ученики не найдены\nИзмените фильтры или добавьте учеников",
            bg=students_surface,
            fg=students_muted,
            font=(Theme.FONT_FAMILY_UI, 10),
            justify="center",
        )

        self._students_header_canvas.bind(
            "<Button-1>", self._on_students_header_click
        )
        self.tree.bind(
            "<Configure>", lambda _e: self._draw_students_header()
        )

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind(
            "<space>", lambda e: (self._toggle_exam_status(), "break")[1]
        )
        self.tree.bind(
            "<Control-a>",
            lambda e: (
                self.tree.selection_set(self.tree.get_children()),
                "break",
            )[1],
        )
        self.tree.bind(
            "<Control-s>", lambda e: (self._save_data(), "break")[1]
        )

        # ---- Подсказка ----
        footer = Frame(self.root, bg=students_bg)
        footer.pack(fill=tk.X, padx=16, pady=(0, 8))
        Label(
            footer,
            text=(
                "Двойной клик или Пробел — переключить статус «Сдаёт ОГЭ». "
                "Ctrl+A — выделить всех, Ctrl+S — сохранить. "
                "Изменения применяются кнопкой «Сохранить изменения»."
            ),
            font=(Theme.FONT_FAMILY_UI, 8),
            bg=students_bg,
            fg=students_muted,
            wraplength=1100,
            justify=tk.LEFT,
        ).pack(side=tk.LEFT)

        # Заполняем таблицу и подключаем фильтры.
        self._sort_col = None
        self._sort_reverse = False
        self._update_table()
        self.root.after_idle(self._draw_students_header)
        self._search_var.trace_add("write", lambda *_: self._apply_filter())
        self._filter_class_var.trace_add(
            "write", lambda *_: self._apply_filter()
        )
        self._filter_year_var.trace_add(
            "write", lambda *_: self._apply_filter()
        )
        self._filter_exam_var.trace_add(
            "write", lambda *_: self._apply_filter()
        )

    def _clear_filters(self):
        """Сбрасывает фильтры раздела «Пользователи»."""
        self._search_var.set("")
        self._filter_class_var.set("Все")
        self._filter_year_var.set(self._default_year_filter() or "Все")
        self._filter_exam_var.set("Все")

    def _refresh_data(self):
        """Перезагружает таблицу учеников из БД."""
        self._load_data()
        self._update_table()

    def _recalc_averages(self):
        """Пересчитывает средние баллы и обновляет таблицу."""
        if not self.utils or not hasattr(self.utils, "refresh_student_progress"):
            return
        try:
            self.utils.refresh_student_progress()
            self._refresh_data()
        except Exception as exc:
            messagebox.showerror(
                "Ошибка", f"Не удалось пересчитать средний балл:\n{exc}",
                parent=self._msg_parent(),
            )

    def _draw_students_header(self):
        """Рисует синюю шапку таблицы с учётом прокрутки и ширины колонок."""
        canvas = getattr(self, "_students_header_canvas", None)
        tree = getattr(self, "tree", None)
        if canvas is None or tree is None:
            return
        try:
            canvas.delete("all")
            columns = self._students_tree_columns
            widths = [int(tree.column(col, "width")) for col in columns]
            total = sum(widths)
            if total <= 0:
                return
            view = tree.xview()
            offset = int(view[0] * total)
            canvas_width = max(canvas.winfo_width(), tree.winfo_width(), 1)
            x = 0
            for col, width in zip(columns, widths):
                x0 = x - offset
                x1 = x0 + width
                if x1 > 0 and x0 < canvas_width:
                    canvas.create_rectangle(
                        x0,
                        0,
                        x1,
                        34,
                        fill="#2563EB",
                        outline="#93C5FD",
                    )
                    title, _, anchor = self._students_headers[col]
                    font = (Theme.FONT_FAMILY_UI, 11, "bold")
                    if anchor == "center":
                        canvas.create_text(
                            (x0 + x1) / 2,
                            17,
                            text=title,
                            fill="white",
                            font=font,
                            anchor="center",
                        )
                    else:
                        canvas.create_text(
                            x0 + 8,
                            17,
                            text=title,
                            fill="white",
                            font=font,
                            anchor="w",
                        )
                    if getattr(self, "_sort_col", None) == col:
                        arrow = (
                            "▼"
                            if getattr(self, "_sort_reverse", False)
                            else "▲"
                        )
                        canvas.create_text(
                            x1 - 8,
                            17,
                            text=arrow,
                            fill="white",
                            font=(Theme.FONT_FAMILY_UI, 8),
                            anchor="e",
                        )
                x += width
        except Exception:
            pass

    def _on_students_header_click(self, event):
        """Сортирует таблицу по колонке, на которой кликнули в шапке."""
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        columns = self._students_tree_columns
        widths = [int(tree.column(col, "width")) for col in columns]
        total = sum(widths)
        if total <= 0:
            return
        offset = int(tree.xview()[0] * total)
        x = event.x + offset
        position = 0
        for col, width in zip(columns, widths):
            if position <= x <= position + width:
                self._sort_tree(col)
                return
            position += width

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
        self._draw_students_header()

    def _apply_filter(self):
        """Фильтрует Treeview по поиску, классу, учебному году и экзамену."""
        query = self._search_var.get().strip().lower()
        klass_filter = self._filter_class_var.get()
        year_filter = self._filter_year_var.get()
        exam_filter = self._filter_exam_var.get()

        if self.df is None:
            return

        self._clear_students_tree()

        shown = 0
        for _, row in self.df.iterrows():
            klass = str(row.get("Класс", "") or "")
            if klass_filter != "Все" and klass != klass_filter:
                continue
            academic_year = str(row.get("Уч. год", "") or "")
            if year_filter != "Все" and academic_year != year_filter:
                continue
            is_exam_val = int(row.get("Сдаёт ОГЭ", 0) or 0)
            if exam_filter == "Сдающие ОГЭ" and is_exam_val != 1:
                continue
            if exam_filter == "Не сдающие" and is_exam_val != 0:
                continue
            if query:
                searchable = " ".join([
                    klass,
                    academic_year,
                    str(row.get("Фамилия", "") or ""),
                    str(row.get("Имя", "") or ""),
                    str(row.get("Отчество", "") or ""),
                    str(row.get("Школа", "") or ""),
                ]).lower()
                if query not in searchable:
                    continue
            self._insert_student_row(row, shown)
            shown += 1

        try:
            self._update_badge()
            if shown:
                self._students_empty_label.place_forget()
            else:
                self._students_empty_label.place(
                    relx=0.5, rely=0.5, anchor="center"
                )
        except Exception:
            pass
        self._draw_students_header()
