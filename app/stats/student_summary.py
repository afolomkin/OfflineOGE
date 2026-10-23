"""Auto-split from start.py (classes: StudentSummaryPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.core import test_history_repo
from app.ui.image_viewer import TaskImageSelector
from app.ui import icons as ui_icons
from app.stats import ui_style, scope


class StudentSummaryPanel:
    """Встраиваемая панель индивидуального анализа ученика."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.students_data = []
        self.combined_data = []
        self.period1_data = []
        self.period2_data = []
        self.tree = None
        self.chart_frame = None
        self.fig = None
        self.canvas = None
        self._setup_style()
        self.students_data = _state.utils.load_student_data(
            academic_year=_state.current_academic_year or None
        )
        self._create_widgets()
        self._set_default_dates()
        if self.class_var.get():
            self._update_surname_list()
        self._load_and_display_data()

    def _setup_style(self):
        """Настройка стилей в палитре раздела «Администратор»."""
        self.style = ttk.Style()
        self.style.theme_use("clam")
        ui_style.setup_tree(self.style, "Custom.Treeview")

    def _get_class_list(self):
        """Получить список классов."""
        try:
            return sorted(set(student[0] for student in self.students_data))
        except Exception:
            return []

    def _get_surnames_for_class(self, class_name):
        """Получить список фамилий для класса."""
        surnames_map = {}
        for student in self.students_data:
            if len(student) > 1 and student[0] == class_name:
                sn = student[1]
                is_ex = int(student[7]) if len(student) > 7 else 0
                if sn not in surnames_map:
                    surnames_map[sn] = False
                if is_ex:
                    surnames_map[sn] = True
        return [f"{sn} *" if surnames_map[sn] else sn for sn in sorted(surnames_map.keys())]

    def _get_names_patronymics(self, class_name, surname):
        """Получить имена и отчества для класса+фамилии."""
        clean_sn = surname.rstrip(" *").strip()
        matching = [
            student
            for student in self.students_data
            if len(student) > 3 and student[0] == class_name and student[1] == clean_sn
        ]
        names = sorted(set(s[2] for s in matching if len(s) > 2))
        patronymics = sorted(set(s[3] for s in matching if len(s) > 3))
        return names, patronymics

    def _on_class_changed(self, event=None):
        """При выборе класса — обновить список фамилий."""
        selected_class = self.class_var.get()
        surnames = self._get_surnames_for_class(selected_class)
        self.surname_combobox["values"] = surnames
        self.surname_var.set("")
        self.name_var.set("")
        self.patronymic_var.set("")
        self.name_combobox["values"] = []
        self.patronymic_combobox["values"] = []
        self._load_and_display_data()

    def _on_surname_changed(self, event=None):
        """При выборе фамилии — обновить имена и отчества."""
        selected_class = self.class_var.get()
        selected_surname = self.surname_var.get()
        if not selected_surname:
            return
        names, patronymics = self._get_names_patronymics(
            selected_class, selected_surname
        )
        self.name_combobox["values"] = names
        self.patronymic_combobox["values"] = patronymics
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _on_name_changed(self, event=None):
        """При выборе имени — загрузить данные."""
        self._load_and_display_data()

    def _set_default_dates(self):
        """Установка дат по умолчанию из периода админ-настроек."""
        (start1, end1), (start2, end2) = scope.split_admin_period()
        self.start_date1_entry.set_date(start1)
        self.end_date1_entry.set_date(end1)
        self.start_date2_entry.set_date(start2)
        self.end_date2_entry.set_date(end2)

    def _create_widgets(self):
        """Создание виджетов."""

        ui_style.page_header(
            self.parent,
            ui_icons.person,
            "Статистика ученика",
            "Сравнение двух периодов и результаты по заданиям",
        )

        filter_frame = ui_style.toolbar(self.parent)


        self.class_var = tk.StringVar()
        self.surname_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self.patronymic_var = tk.StringVar()


        ui_style.field_label(filter_frame, "Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=(0, 5)
        )
        class_values = self._get_class_list()
        self.class_combobox = ttk.Combobox(
            filter_frame,
            textvariable=self.class_var,
            width=10,
            values=class_values,
            state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.class_combobox.grid(row=0, column=1, padx=(0, 10))
        scope.set_default_class(self.class_combobox, class_values)

        ui_style.field_label(filter_frame, "Фамилия:").grid(
            row=0, column=2, sticky=tk.W, padx=(0, 5)
        )
        self.surname_combobox = ttk.Combobox(
            filter_frame, textvariable=self.surname_var, width=12, state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.surname_combobox.grid(row=0, column=3, padx=(0, 10))

        ui_style.field_label(filter_frame, "Имя:").grid(
            row=0, column=4, sticky=tk.W, padx=(0, 5)
        )
        self.name_combobox = ttk.Combobox(
            filter_frame, textvariable=self.name_var, width=12, state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.name_combobox.grid(row=0, column=5, padx=(0, 10))

        ui_style.field_label(filter_frame, "Отчество:").grid(
            row=0, column=6, sticky=tk.W, padx=(0, 5)
        )
        self.patronymic_combobox = ttk.Combobox(
            filter_frame, textvariable=self.patronymic_var, width=12, state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.patronymic_combobox.grid(row=0, column=7, padx=(0, 10))


        period_font = (Theme.FONT_FAMILY_UI, 10)

        ui_style.field_label(filter_frame, "Период 1:", bold=False, fg=ui_style.TEXT).grid(
            row=1, column=0, sticky=tk.W, padx=(0, 2), pady=(6, 0)
        )
        ui_style.field_label(filter_frame, "с:", bold=False, fg=ui_style.MUTED).grid(
            row=1, column=1, sticky=tk.W, padx=(0, 2), pady=(6, 0)
        )
        self.start_date1_entry = DateEntry(
            filter_frame,
            width=10,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date1_entry.grid(row=1, column=2, padx=(0, 4), pady=(6, 0))

        ui_style.field_label(filter_frame, "по:", bold=False, fg=ui_style.MUTED).grid(
            row=1, column=3, sticky=tk.W, padx=(0, 2), pady=(6, 0)
        )
        self.end_date1_entry = DateEntry(
            filter_frame,
            width=10,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date1_entry.grid(row=1, column=4, padx=(0, 12), pady=(6, 0))

        ui_style.field_label(filter_frame, "Период 2:", bold=False, fg=ui_style.TEXT).grid(
            row=1, column=5, sticky=tk.W, padx=(0, 2), pady=(6, 0)
        )
        ui_style.field_label(filter_frame, "с:", bold=False, fg=ui_style.MUTED).grid(
            row=1, column=6, sticky=tk.W, padx=(0, 2), pady=(6, 0)
        )
        self.start_date2_entry = DateEntry(
            filter_frame,
            width=10,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date2_entry.grid(row=1, column=7, padx=(0, 4), pady=(6, 0))

        ui_style.field_label(filter_frame, "по:", bold=False, fg=ui_style.MUTED).grid(
            row=1, column=8, sticky=tk.W, padx=(0, 2), pady=(6, 0)
        )
        self.end_date2_entry = DateEntry(
            filter_frame,
            width=10,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date2_entry.grid(row=1, column=9, padx=(0, 12), pady=(6, 0))

        self.refresh_button = ui_style.primary_button(
            filter_frame, "Обновить", self._load_and_display_data, compact=True
        )
        self.refresh_button.grid(row=1, column=10, padx=(0, 12), pady=(6, 0))


        self.count_label1 = tk.Label(
            filter_frame,
            text="П1: 0",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
        )
        self.count_label1.grid(row=1, column=11, padx=(0, 8), pady=(6, 0))
        self.count_label2 = tk.Label(
            filter_frame,
            text="П2: 0",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
        )
        self.count_label2.grid(row=1, column=12, pady=(6, 0))


        table_card = ui_style.card(self.parent)

        table_frame = tk.Frame(table_card, bg=ui_style.SURFACE)
        table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=6, pady=6)

        columns = (
            "№",
            "Вариант",
            "ФИО",
            "Дата",
            "Класс",
            "Оценка",
            "Зад.1",
            "Зад.2",
            "Зад.3",
            "Зад.4",
            "Зад.5",
            "Зад.6",
            "Зад.7",
            "Зад.8",
            "Зад.9",
            "Зад.10",
            "Сумма",
            "Теория",
        )

        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            style="Custom.Treeview",
            height=10,
        )
        ui_style.tag_rows(self.tree)

        column_widths = {
            "№": 40,
            "Вариант": 60,
            "ФИО": 200,
            "Дата": 90,
            "Класс": 60,
            "Оценка": 60,
            "Сумма": 60,
        }

        for col in columns:
            self.tree.heading(col, text=col)
            if col in column_widths:
                self.tree.column(col, width=column_widths[col], anchor=tk.CENTER)
            elif col.startswith("Зад."):
                self.tree.column(col, width=80, anchor=tk.CENTER)
            else:
                self.tree.column(col, width=100, anchor=tk.CENTER)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)


        bottom_container = tk.Frame(self.parent, bg=ui_style.PAGE_BG)
        bottom_container.pack(side=tk.BOTTOM, fill=tk.X, padx=12, pady=(0, 12))

        table_card.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        button_frame = ui_style.card(bottom_container)
        button_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 6))

        button_inner = tk.Frame(button_frame, bg=ui_style.SURFACE)
        button_inner.pack(fill=tk.X, padx=12, pady=8)

        self.chart_frame = ui_style.card(bottom_container)
        self.chart_frame.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True)
        self.chart_frame.configure(height=260)
        self.chart_frame.pack_propagate(False)

        ui_style.primary_button(
            button_inner, "Экспорт в CSV", self._export_to_csv, compact=True
        ).pack(side=tk.LEFT, padx=(0, 8))

        ui_style.secondary_button(
            button_inner, "Очистить фильтры", self._clear_filters, compact=True
        ).pack(side=tk.LEFT)


        self.class_combobox.bind("<<ComboboxSelected>>", self._update_surname_list)
        self.surname_combobox.bind(
            "<<ComboboxSelected>>", self._update_name_patronymic_list
        )
        self.name_combobox.bind(
            "<<ComboboxSelected>>", self._on_name_or_patronymic_change
        )
        self.patronymic_combobox.bind(
            "<<ComboboxSelected>>", self._on_name_or_patronymic_change
        )
        self.start_date1_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.end_date1_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.start_date2_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.end_date2_entry.bind("<<DateEntrySelected>>", self._on_period_change)

    def _update_surname_list(self, event=None):
        """Обновить список фамилий при выборе класса."""
        selected_class = self.class_var.get()
        surnames = self._get_surnames_for_class(selected_class)
        self.surname_combobox["values"] = surnames
        self.surname_var.set("")
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _update_name_patronymic_list(self, event=None):
        """Обновить список имен и отчеств."""
        selected_class = self.class_var.get()
        selected_surname = self.surname_var.get().rstrip(" *").strip()

        matching_students = [
            student
            for student in self.students_data
            if student[0] == selected_class and student[1] == selected_surname
        ]

        names = sorted(set(student[2] for student in matching_students))
        patronymics = sorted(set(student[3] for student in matching_students))

        self.name_combobox["values"] = names
        self.patronymic_combobox["values"] = patronymics
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _on_name_or_patronymic_change(self, event=None):
        """При выборе имени или отчества."""
        self._load_and_display_data()

    def _on_period_change(self, event=None):
        """При изменении периода."""
        self._load_and_display_data()

    def _clear_filters(self):
        """Очистить фильтры."""
        self.class_var.set("")
        self.surname_var.set("")
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _export_to_csv(self):
        """Экспорт в CSV."""
        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV файлы", "*.csv"), ("Все файлы", "*.*")],
        )
        if file_path:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                headers = [
                    self.tree.heading(col)["text"] for col in self.tree["columns"]
                ]
                writer.writerow(headers)
                for item in self.tree.get_children():
                    writer.writerow(self.tree.item(item)["values"])
            messagebox.showinfo("Успех", f"Данные экспортированы в {file_path}")

    def _load_and_display_data(self):
        """Загрузка и отображение данных."""
        for item in self.tree.get_children():
            self.tree.delete(item)

        db_path = os.path.join(self.filepath, "database.db")
        selected_class = self.class_var.get()
        selected_student_fio = f"{self.surname_var.get().rstrip(' *').strip()} {self.name_var.get()} {self.patronymic_var.get()} ".strip()

        try:
            start1 = datetime.strptime(self.start_date1_entry.get(), "%Y-%m-%d").date()
            end1 = datetime.strptime(self.end_date1_entry.get(), "%Y-%m-%d").date()
            start2 = datetime.strptime(self.start_date2_entry.get(), "%Y-%m-%d").date()
            end2 = datetime.strptime(self.end_date2_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror(
                "Ошибка", "Некорректный формат даты в одном из периодов"
            )
            return

        combined_start = min(start1, start2)
        combined_end = max(end1, end2)


        try:
            file_content = test_history_repo.read_legacy_lines(db_path)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка при чтении test_history: {str(e)}")
            return

        def parse_student(line):
            """Парсит строку в словарь."""
            if not line.strip() or line.startswith("#"):
                return None
            data = line.split("|")
            if len(data) < 49:
                return None

            class_name = data[3].strip()
            try:
                student_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
            except ValueError:
                return None

            if selected_class and class_name != selected_class:
                return None

            fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()} "
            if selected_student_fio and selected_student_fio.lower() not in fio.lower():
                return None

            scores_with_time = []
            for i in range(10):
                score = data[27 + i].strip() if len(data) > 27 + i else "0"
                time_val = data[38 + i].strip() if len(data) > 38 + i else "00:00"
                scores_with_time.append(f"{score} ({time_val})")

            total_score = data[37].strip() if len(data) > 37 else "0"
            grade = data[48].strip() if len(data) > 48 else "-"
            theory = data[50].strip() if len(data) > 50 else "0"

            return {
                "variant": data[0].strip(),
                "fio": fio,
                "date": student_date.strftime("%Y-%m-%d"),
                "class": class_name,
                "grade": grade,
                "scores": scores_with_time,
                "total": total_score,
                "raw_scores": [
                    data[27 + i].strip() if len(data) > 27 + i else "0"
                    for i in range(10)
                ],
                "theory_total": theory,
                "date_obj": student_date,
            }

        combined = []
        p1 = []
        p2 = []

        for line in file_content:
            student = parse_student(line)
            if student is None:
                continue

            if combined_start <= student["date_obj"] <= combined_end:
                combined.append(student)

            if start1 <= student["date_obj"] <= end1:
                p1.append(student)
            if start2 <= student["date_obj"] <= end2:
                p2.append(student)

        self.combined_data = combined
        self.period1_data = p1
        self.period2_data = p2

        self.count_label1.config(text=f"П1: {len(p1)}")
        self.count_label2.config(text=f"П2: {len(p2)}")

        for idx, student in enumerate(combined, start=1):
            row_data = (
                [
                    idx,
                    student["variant"],
                    student["fio"],
                    student["date"],
                    student["class"],
                    student["grade"],
                ]
                + student["scores"]
                + [student["total"], student["theory_total"]]
            )

            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            item_id = self.tree.insert("", "end", values=row_data, tags=(tag,))

            if any(score == "0" for score in student["raw_scores"]):
                self.tree.item(item_id, tags=(tag, "has_zero"))

        self.tree.tag_configure("oddrow", background=ui_style.SURFACE_ALT)
        self.tree.tag_configure("evenrow", background=ui_style.SURFACE)
        self.tree.tag_configure("has_zero", background=ui_style.DANGER_SOFT)


        self._update_task_histogram()

    def _update_task_histogram(self):
        """Обновляет гистограмму: накопленные столбцы в синей гамме."""
        for widget in self.chart_frame.winfo_children():
            widget.destroy()

        if not self.period1_data and not self.period2_data:
            tk.Label(
                self.chart_frame,
                text="Нет данных для отображения графика",
                font=(Theme.FONT_FAMILY_UI, 12),
                bg=ui_style.SURFACE,
                fg=ui_style.MUTED,
            ).pack(expand=True)
            return

        def calc_correct_incorrect(data):
            """Calc correct incorrect."""
            correct = [0] * 10
            incorrect = [0] * 10
            for student in data:
                for i in range(10):
                    try:
                        score = int(student["raw_scores"][i])
                        if score == 1:
                            correct[i] += 1
                        else:
                            incorrect[i] += 1
                    except (IndexError, ValueError):
                        incorrect[i] += 1
            return correct, incorrect

        correct1, incorrect1 = calc_correct_incorrect(self.period1_data)
        correct2, incorrect2 = calc_correct_incorrect(self.period2_data)

        fig, ax = plt.subplots(figsize=(10, 3.5), dpi=100)
        fig.patch.set_facecolor(ui_style.SURFACE)
        ax.set_facecolor(ui_style.SURFACE)

        task_numbers = np.arange(1, 11)
        bar_width = 0.35


        color_correct1 = ui_style.PRIMARY
        color_correct2 = ui_style.INFO
        color_incorrect = ui_style.BORDER


        ax.bar(
            task_numbers - bar_width / 2,
            correct1,
            bar_width,
            color=color_correct1,
            label="П1: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers - bar_width / 2,
            incorrect1,
            bar_width,
            bottom=correct1,
            color=color_incorrect,
            label="П1: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )


        ax.bar(
            task_numbers + bar_width / 2,
            correct2,
            bar_width,
            color=color_correct2,
            label="П2: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers + bar_width / 2,
            incorrect2,
            bar_width,
            bottom=correct2,
            color=color_incorrect,
            label="П2: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )


        for i in range(10):
            total1 = correct1[i] + incorrect1[i]
            total2 = correct2[i] + incorrect2[i]
            if total1 > 0:
                ax.text(
                    task_numbers[i] - bar_width / 2,
                    total1 + 0.1,
                    str(total1),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=ui_style.MUTED,
                )
            if total2 > 0:
                ax.text(
                    task_numbers[i] + bar_width / 2,
                    total2 + 0.1,
                    str(total2),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=ui_style.MUTED,
                )


        ax.set_xticks(task_numbers)
        ax.set_xticklabels([f"№{i}" for i in task_numbers], fontsize=9)
        ax.set_ylabel(
            "Ученики",
            fontsize=10,
            fontweight="bold",
            color=ui_style.TEXT_SECONDARY,
        )
        ax.tick_params(colors=ui_style.TEXT_SECONDARY)


        ax.yaxis.grid(True, linestyle="--", alpha=0.7, color=ui_style.BORDER)
        ax.set_axisbelow(True)


        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(ui_style.BORDER)
        ax.spines["bottom"].set_color(ui_style.BORDER)


        ax.legend(loc="upper right", fontsize=8, frameon=False)

        fig.tight_layout()

        self.canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill="both", expand=True)


        self._update_column_headings()

    def _update_column_headings(self):
        """Обновляет заголовки столбцов заданий: добавляет * если в данных есть ошибки."""

        has_errors = [False] * 10
        for student in self.combined_data:
            for i in range(10):
                try:
                    score = int(student["raw_scores"][i])
                    if score == 0:
                        has_errors[i] = True
                except Exception:
                    pass

        for i in range(10):
            col_name = f"Зад.{i + 1}"
            if has_errors[i]:
                self.tree.heading(col_name, text=f"{col_name}*")
            else:
                self.tree.heading(col_name, text=col_name)

