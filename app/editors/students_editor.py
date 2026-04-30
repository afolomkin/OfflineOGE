"""Auto-split from start.py (classes: StudentsEditorWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils


class StudentsEditorWindow:
    """Окно редактирования таблицы учеников."""

    def __init__(self, parent=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.utils = _state.utils
        self.df = None
        self.table = None
        self.root = None
        self._request_password()

    def _request_password(self):
        """Запрос пароля."""
        password = simpledialog.askstring("Пароль", "Введите пароль:", show="*")
        if password == "1":
            self._show_table()
        else:
            messagebox.showerror("Ошибка", "Неверный пароль")

    def _load_data(self):
        """Загрузка данных."""
        self.df = pd.read_csv(
            self.filepath + "/ucheniki.txt", sep="\t", encoding="cp1251"
        )

    def _save_data(self):
        """Сохранение данных."""
        self.df.to_csv(
            self.filepath + "/ucheniki.txt", index=False, sep="\t", encoding="cp1251"
        )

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

        def on_confirm():
            """Обрабатывает the confirm event."""
            new_record = {
                "Класс": class_entry.get(),
                "Фамилия": surname_entry.get(),
                "Имя": name_entry.get(),
                "Отчество": patronymic_entry.get(),
                "Средний балл": grade_entry.get(),
            }
            if all(value != "" for value in new_record.values()):
                new_df = pd.DataFrame([new_record], columns=self.df.columns)
                self.df = pd.concat([self.df, new_df], ignore_index=True)
                self._update_table()
                dialog.destroy()
            else:
                messagebox.showwarning(
                    "Предупреждение", "Все поля должны быть заполнены!"
                )

        Button(dialog, text="Добавить", command=on_confirm).grid(
            row=5, column=0, columnspan=2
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

