"""Auto-split from start.py (classes: StudentsEditorWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import read_students_from_db


STUDENT_COLUMNS = [
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Средний балл",
    "Уровень",
    "Школа",
    "ID",
]


class StudentsEditorWindow:
    """Окно редактирования таблицы учеников."""

    def __init__(self, parent=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.utils = _state.utils
        self.db_path = os.path.join(self.filepath, "database.db")
        self.df = None
        self.table = None
        self.root = None
        self._show_table()

    def _load_data(self):
        """Загрузка данных из таблицы students в database.db."""
        students = read_students_from_db(self.db_path)
        rows = [
            [
                s["klass"],
                s["lname"],
                s["fname"],
                s["och"],
                s["avg"],
                s["level"],
                s["school"],
                s["id"],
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
            existing_ids = {
                int(r[0]) for r in c.execute("SELECT id FROM students").fetchall()
            }
            seen_ids = set()
            for _, row in self.df.iterrows():
                klass = str(row.get("Класс", "") or "").strip()
                lname = str(row.get("Фамилия", "") or "").strip()
                fname = str(row.get("Имя", "") or "").strip()
                och = str(row.get("Отчество", "") or "").strip()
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
                        "INSERT INTO students (klass, lname, fname, och, avg, level, school, skills) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, '{}')",
                        (klass, lname, fname, och, avg, level, school),
                    )
                    seen_ids.add(int(c.lastrowid))
                else:
                    sid = int(raw_id)
                    seen_ids.add(sid)
                    if sid in existing_ids:
                        c.execute(
                            "UPDATE students "
                            "SET klass=?, lname=?, fname=?, och=?, avg=?, level=?, school=? "
                            "WHERE id=?",
                            (klass, lname, fname, och, avg, level, school, sid),
                        )
                    else:
                        c.execute(
                            "INSERT INTO students "
                            "(id, klass, lname, fname, och, avg, level, school, skills) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')",
                            (sid, klass, lname, fname, och, avg, level, school),
                        )

            removed_ids = existing_ids - seen_ids
            for sid in removed_ids:
                c.execute("DELETE FROM students WHERE id=?", (sid,))

            conn.commit()
            conn.close()
            messagebox.showinfo("Сохранено", "Данные учеников сохранены в database.db.")
        except Exception as e:
            messagebox.showerror("Ошибка сохранения", str(e))

    def _update_table(self):
        """Обновление таблицы."""
        self.table.model.df = self.df
        self.table.redraw()

    def _add_entry(self):
        """Диалог добавления записи."""
        dialog = Tk()
        dialog.title("Добавить новую запись")

        Label(dialog, text="Класс:").grid(row=0, column=0)
        class_entry = Entry(dialog)
        class_entry.grid(row=0, column=1)
        Theme.fix_cyrillic_input(class_entry)

        Label(dialog, text="Фамилия:").grid(row=1, column=0)
        surname_entry = Entry(dialog)
        surname_entry.grid(row=1, column=1)
        Theme.fix_cyrillic_input(surname_entry)

        Label(dialog, text="Имя:").grid(row=2, column=0)
        name_entry = Entry(dialog)
        name_entry.grid(row=2, column=1)
        Theme.fix_cyrillic_input(name_entry)

        Label(dialog, text="Отчество:").grid(row=3, column=0)
        patronymic_entry = Entry(dialog)
        patronymic_entry.grid(row=3, column=1)
        Theme.fix_cyrillic_input(patronymic_entry)

        Label(dialog, text="Средний балл:").grid(row=4, column=0)
        grade_entry = Entry(dialog)
        grade_entry.grid(row=4, column=1)

        Label(dialog, text="Школа:").grid(row=5, column=0)
        school_entry = Entry(dialog)
        school_entry.grid(row=5, column=1)
        Theme.fix_cyrillic_input(school_entry)
        school_entry.insert(0, _state.current_school)

        def on_confirm():
            """Обрабатывает the confirm event."""
            new_record = {
                "Класс": class_entry.get(),
                "Фамилия": surname_entry.get(),
                "Имя": name_entry.get(),
                "Отчество": patronymic_entry.get(),
                "Средний балл": grade_entry.get(),
                "Уровень": 0,
                "Школа": school_entry.get(),
                "ID": "",
            }
            required = ("Класс", "Фамилия", "Имя", "Отчество", "Средний балл")
            if all(str(new_record[k]).strip() for k in required):
                new_df = pd.DataFrame([new_record], columns=self.df.columns)
                self.df = pd.concat([self.df, new_df], ignore_index=True)
                self._update_table()
                dialog.destroy()
            else:
                messagebox.showwarning(
                    "Предупреждение", "Все поля должны быть заполнены!"
                )

        Button(dialog, text="Добавить", command=on_confirm).grid(
            row=6, column=0, columnspan=2
        )
        dialog.mainloop()

    def _show_table(self):
        """Отображение таблицы."""
        self.root = Tk()
        self.root.title("Редактор таблицы")
        Utils.maximize_window(self.root)

        self._load_data()

        frame = Frame(self.root)
        frame.pack(fill="both", expand=True)

        self.table = Table(
            frame, dataframe=self.df, showtoolbar=False, showstatusbar=False
        )
        self.table.show()

        Button(self.root, text="Добавить запись", command=self._add_entry).pack(
            side=LEFT, padx=10, pady=10
        )
        Button(self.root, text="Сохранить изменения", command=self._save_data).pack(
            side=LEFT, padx=10, pady=10
        )
        Button(self.root, text="Выйти без сохранения", command=self.root.destroy).pack(
            side=LEFT, padx=10, pady=10
        )
        Button(
            self.root, text="Ручной пересчёт ср.балла", command=self.utils.pere_stat
        ).pack(side=LEFT, padx=10, pady=10)

        self.root.mainloop()
