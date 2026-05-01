"""Auto-split from start.py (classes: StudentSkillHistoryWindow, ClassSkillHistoryWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports


class StudentSkillHistoryWindow:
    """Окно отображения истории навыков конкретного ученика."""

    def __init__(
        self,
        parent=None,
        student_id=None,
        student_name="",
        class_name="",
        parent_frame=None,
    ):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.student_id = student_id
        self.student_name = student_name
        self.class_name = class_name
        self.db_path = _state.filepath + "/database.db"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title(
                f"История навыков: {student_name} ({class_name} класс)"
            )
            self.window.geometry("1200x700")

        self.skill_vars = {}
        self.selected_skills = []

        self._create_widgets()
        self._load_skills_list()
        self._load_history_data()

    def _create_widgets(self):
        """Создание элементов управления."""

        control_frame = ttk.LabelFrame(
            self.window, text="Настройка отображения", padding=10
        )
        control_frame.pack(fill=tk.X, padx=10, pady=5)


        ttk.Label(
            control_frame,
            text="Выберите навыки для отображения:",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(anchor=tk.W)

        skills_frame = ttk.Frame(control_frame)
        skills_frame.pack(fill=tk.X, pady=5)

        self.skills_checkboxes = {}
        self._create_skills_checkboxes(skills_frame)


        btn_frame = ttk.Frame(control_frame)
        btn_frame.pack(fill=tk.X, pady=5)

        ttk.Button(
            btn_frame, text="Обновить график", command=self._load_history_data
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(
            btn_frame, text="Экспорт в Excel", command=self._export_to_excel
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Закрыть", command=self.window.destroy).pack(
            side=tk.RIGHT, padx=5
        )


        self.chart_frame = ttk.Frame(self.window)
        self.chart_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _create_skills_checkboxes(self, parent):
        """Создание чекбоксов для выбора навыков."""
        self.skills_canvas = tk.Canvas(parent, height=120)
        scrollbar = ttk.Scrollbar(
            parent, orient="vertical", command=self.skills_canvas.yview
        )
        self.skills_scrollable_frame = ttk.Frame(self.skills_canvas)

        self.skills_scrollable_frame.bind(
            "<Configure>",
            lambda e: self.skills_canvas.configure(
                scrollregion=self.skills_canvas.bbox("all")
            ),
        )

        self.skills_canvas.create_window(
            (0, 0), window=self.skills_scrollable_frame, anchor="nw"
        )
        self.skills_canvas.configure(yscrollcommand=scrollbar.set)

        self.skills_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def _load_skills_list(self):
        """Загрузка списка навыков из БД."""
        if not os.path.exists(self.db_path):
            messagebox.showerror("Ошибка", "База данных не найдена")
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute(
                "SELECT skill_id, skill_name, task_type FROM skills ORDER BY task_type, skill_id"
            )
            skills = c.fetchall()


            row, col = 0, 0
            for skill_id, skill_name, task_type in skills:
                var = tk.BooleanVar(value=True)
                cb = ttk.Checkbutton(
                    self.skills_scrollable_frame,
                    text=f"Зад.{task_type}: {skill_name}",
                    variable=var,
                )
                cb.grid(row=row, column=col, sticky=tk.W, padx=5, pady=2)
                self.skill_vars[skill_id] = {
                    "var": var,
                    "name": skill_name,
                    "task_type": task_type,
                }

                col += 1
                if col >= 3:
                    col = 0
                    row += 1

            conn.close()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить навыки: {e}")

    def _load_history_data(self):
        """Загрузка и отображение истории навыков."""
        if not os.path.exists(self.db_path):
            messagebox.showerror("Ошибка", "База данных не найдена")
            return

        if self.student_id is None:
            return


        selected_skill_ids = [
            skill_id for skill_id, data in self.skill_vars.items() if data["var"].get()
        ]

        if not selected_skill_ids:
            messagebox.showwarning("Внимание", "Выберите хотя бы один навык")
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()


            c.execute(
                """
                SELECT test_date, total_score, grade, skills
                FROM test_history
                WHERE student_id = ?
                ORDER BY test_date
            """,
                (self.student_id,),
            )

            history_rows = c.fetchall()
            conn.close()

            if not history_rows:
                messagebox.showinfo("Информация", "Нет данных о пройденных тестах")
                return


            self._plot_skills_chart(history_rows, selected_skill_ids)

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить историю: {e}")

    def _plot_skills_chart(self, history_rows, selected_skill_ids):
        """Построение графика изменения навыков."""
        for widget in self.chart_frame.winfo_children():
            widget.destroy()


        dates = []
        skills_data = {skill_id: [] for skill_id in selected_skill_ids}
        scores = []

        for test_date, total_score, grade, skills_json in history_rows:
            dates.append(test_date)
            scores.append(total_score)

            try:
                skills = json.loads(skills_json) if skills_json else {}
                for skill_id in selected_skill_ids:
                    skill_value = float(skills.get(str(skill_id), 0.0))
                    skills_data[skill_id].append(
                        skill_value * 10
                    )
            except Exception:
                for skill_id in selected_skill_ids:
                    skills_data[skill_id].append(0)

        fig = Figure(figsize=(11, 5), facecolor="white")


        ax1 = fig.add_subplot(211)
        ax1.plot(dates, scores, "g-", linewidth=2, marker="o", label="Баллы")
        ax1.set_ylabel("Баллы", fontsize=10, fontweight="bold")
        ax1.set_title(
            f"{self.student_name} ({self.class_name} класс) - История результатов",
            fontsize=12,
            fontweight="bold",
            color="blue",
        )
        ax1.legend(loc="upper left")
        ax1.grid(True, alpha=0.3)
        ax1.set_xticks(range(len(dates)))
        ax1.set_xticklabels(dates, rotation=45, ha="right", fontsize=8)


        ax2 = fig.add_subplot(212)
        colors = [
            "red",
            "blue",
            "orange",
            "purple",
            "brown",
            "pink",
            "gray",
            "olive",
            "cyan",
            "yellow",
        ]

        for idx, skill_id in enumerate(selected_skill_ids):
            color = colors[idx % len(colors)]
            skill_name = self.skill_vars[skill_id]["name"]
            ax2.plot(
                dates,
                skills_data[skill_id],
                color=color,
                linewidth=2,
                marker="o",
                label=f"Навык: {skill_name}",
            )

        ax2.set_ylabel("Уровень навыка (0-10)", fontsize=10, fontweight="bold")
        ax2.set_xlabel("Дата", fontsize=10, fontweight="bold")
        ax2.legend(loc="upper left", fontsize=8)
        ax2.grid(True, alpha=0.3)
        ax2.set_xticks(range(len(dates)))
        ax2.set_xticklabels(dates, rotation=45, ha="right", fontsize=8)
        ax2.set_ylim(0, 10)

        fig.tight_layout()


        canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _export_to_excel(self):
        """Экспорт данных в Excel."""
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute(
                """
                SELECT test_date, variant_number, total_score, grade
                FROM test_history
                WHERE student_id = ?
                ORDER BY test_date
            """,
                (self.student_id,),
            )

            history_rows = c.fetchall()
            conn.close()

            if not history_rows:
                messagebox.showinfo("Информация", "Нет данных для экспорта")
                return


            df = pd.DataFrame(
                history_rows, columns=["Дата", "Вариант", "Баллы", "Оценка"]
            )
            df.insert(0, "Ученик", f"{self.student_name} ({self.class_name} класс)")


            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"история_{self.student_name.replace(' ', '_')}_{timestamp}.xlsx"
            df.to_excel(filename, index=False, sheet_name="История тестов")

            messagebox.showinfo("Успех", f"Данные экспортированы в {filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось экспортировать данные: {e}")


class ClassSkillHistoryWindow:
    """Окно отображения истории навыков всего класса."""

    def __init__(self, parent=None, class_name="", parent_frame=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.class_name = class_name
        self.db_path = _state.filepath + "/database.db"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title(f"История навыков класса: {class_name}")
            self.window.geometry("1400x800")

        self.student_var = tk.StringVar()
        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()

        self._create_widgets()
        self._load_students_list()
        self._load_history_data()

    def _create_widgets(self):
        """Создание элементов управления."""

        filter_frame = ttk.LabelFrame(self.window, text="Фильтры", padding=10)
        filter_frame.pack(fill=tk.X, padx=10, pady=5)


        ttk.Label(filter_frame, text="Ученик:").grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=5
        )
        self.student_combo = ttk.Combobox(
            filter_frame, textvariable=self.student_var, width=40, state="readonly"
        )
        self.student_combo.grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        self.student_combo.bind(
            "<<ComboboxSelected>>", lambda e: self._load_history_data()
        )


        ttk.Label(filter_frame, text="Дата (с):").grid(
            row=0, column=2, sticky=tk.W, padx=20, pady=5
        )
        self.date_from_entry = DateEntry(
            filter_frame,
            textvariable=self.date_from_var,
            width=12,
            date_pattern="yyyy-mm-dd",
        )
        self.date_from_entry.grid(row=0, column=3, padx=5, pady=5)


        ttk.Label(filter_frame, text="Дата (по):").grid(
            row=0, column=4, sticky=tk.W, padx=10, pady=5
        )
        self.date_to_entry = DateEntry(
            filter_frame,
            textvariable=self.date_to_var,
            width=12,
            date_pattern="yyyy-mm-dd",
        )
        self.date_to_entry.grid(row=0, column=5, padx=5, pady=5)


        btn_frame = ttk.Frame(filter_frame)
        btn_frame.grid(row=0, column=6, padx=20)
        ttk.Button(btn_frame, text="Применить", command=self._load_history_data).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(
            btn_frame, text="Экспорт в Excel", command=self._export_to_excel
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Закрыть", command=self.window.destroy).pack(
            side=tk.LEFT, padx=5
        )


        table_frame = ttk.LabelFrame(self.window, text="История тестов", padding=10)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)


        columns = ("Дата", "Вариант", "Баллы", "Оценка", "Навыки")
        self.tree = ttk.Treeview(
            table_frame, columns=columns, show="headings", height=20
        )

        for col in columns:
            self.tree.heading(col, text=col)
            if col == "Навыки":
                self.tree.column(col, width=600)
            else:
                self.tree.column(col, width=100, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(
            table_frame, orient=tk.VERTICAL, command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)


        ttk.Button(
            self.window,
            text="Показать график выбранного ученика",
            command=self._show_student_chart,
        ).pack(pady=5)

    def _load_students_list(self):
        """Загрузка списка учеников класса."""
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute(
                """
                SELECT DISTINCT th.student_id, th.lname, th.fname, th.och
                FROM test_history th
                WHERE th.class = ?
                ORDER BY th.lname, th.fname
            """,
                (self.class_name,),
            )

            students = c.fetchall()
            conn.close()

            students_list = [f"{row[1]} {row[2]} {row[3]}".strip() for row in students]
            self.student_combo["values"] = students_list
            if students_list:
                self.student_combo.set(students_list[0])

        except Exception as e:
            print(f"Ошибка загрузки учеников: {e}")

    def _load_history_data(self):
        """Загрузка и отображение истории тестов."""
        if not os.path.exists(self.db_path):
            return


        for item in self.tree.get_children():
            self.tree.delete(item)

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()


            selected_student = self.student_var.get()
            date_from = self.date_from_var.get()
            date_to = self.date_to_var.get()

            query = "SELECT test_date, variant_number, total_score, grade, skills, student_id, lname, fname, och FROM test_history WHERE class = ?"
            params = [self.class_name]

            if selected_student:

                parts = selected_student.strip().split()
                if len(parts) >= 2:
                    lname = parts[0]
                    fname = parts[1]
                    query += " AND lname = ? AND fname = ?"
                    params.extend([lname, fname])

            if date_from:
                query += " AND test_date >= ?"
                params.append(date_from)

            if date_to:
                query += " AND test_date <= ?"
                params.append(date_to)

            query += " ORDER BY test_date DESC"

            c.execute(query, params)
            rows = c.fetchall()
            conn.close()


            c_skills = sqlite3.connect(self.db_path)
            cur = c_skills.cursor()
            cur.execute("SELECT skill_id, skill_name FROM skills ORDER BY skill_id")
            skills_list = cur.fetchall()
            c_skills.close()

            for row in rows:
                (
                    test_date,
                    variant,
                    score,
                    grade,
                    skills_json,
                    student_id,
                    lname,
                    fname,
                    och,
                ) = row


                skills_str = ""
                try:
                    skills = json.loads(skills_json) if skills_json else {}
                    skills_parts = []
                    for skill_id, skill_name in skills_list:
                        if str(skill_id) in skills:
                            val = (
                                float(skills[str(skill_id)]) * 10
                            )
                            skills_parts.append(f"{skill_name}: {val:.1f}")
                    skills_str = " | ".join(skills_parts)
                except Exception:
                    skills_str = "Ошибка загрузки"

                self.tree.insert(
                    "", tk.END, values=(test_date, variant, score, grade, skills_str)
                )

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить историю: {e}")

    def _show_student_chart(self):
        """Показать график выбранного ученика."""
        selected_item = self.tree.focus()
        if not selected_item:
            messagebox.showwarning("Внимание", "Выберите запись в таблице")
            return


        values = self.tree.item(selected_item, "values")
        if not values:
            return


        selected_student = self.student_var.get()
        if not selected_student:
            messagebox.showwarning("Внимание", "Выберите ученика")
            return


        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            parts = selected_student.strip().split()
            lname = parts[0]
            fname = parts[1] if len(parts) > 1 else ""

            c.execute(
                """
                SELECT DISTINCT student_id, class
                FROM test_history
                WHERE lname = ? AND fname = ? AND class = ?
            """,
                (lname, fname, self.class_name),
            )

            row = c.fetchone()
            conn.close()

            if row:
                student_id, class_name = row

                StudentSkillHistoryWindow(
                    parent=self.window,
                    student_id=student_id,
                    student_name=selected_student,
                    class_name=class_name,
                )
            else:
                messagebox.showerror("Ошибка", "Не удалось найти ученика в базе данных")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось открыть график: {e}")

    def _export_to_excel(self):
        """Экспорт данных в Excel."""
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            query = "SELECT test_date, lname, fname, och, variant_number, total_score, grade FROM test_history WHERE class = ? ORDER BY test_date"
            params = [self.class_name]

            c.execute(query, params)
            rows = c.fetchall()
            conn.close()

            if not rows:
                messagebox.showinfo("Информация", "Нет данных для экспорта")
                return


            df = pd.DataFrame(
                rows,
                columns=[
                    "Дата",
                    "Фамилия",
                    "Имя",
                    "Отчество",
                    "Вариант",
                    "Баллы",
                    "Оценка",
                ],
            )
            df.insert(0, "Класс", self.class_name)


            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"класс_{self.class_name}_история_{timestamp}.xlsx"
            df.to_excel(filename, index=False, sheet_name=f"Класс {self.class_name}")

            messagebox.showinfo("Успех", f"Данные экспортированы в {filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось экспортировать данные: {e}")

