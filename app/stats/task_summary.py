"""Auto-split from start.py (classes: TaskSummaryPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager, read_students_from_db
from app.core import test_history_repo
from app.ui.image_viewer import TaskImageSelector


class TaskSummaryPanel:
    """Встраиваемая панель статистики по заданиям (heatmap, по ученику, рост класса)."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self._create_widgets()

    def _get_stats_dataframe(self, selected_class=None, start_date=None, end_date=None):
        """Читает test_history и возвращает список словарей."""
        data_list = []
        db_path = os.path.join(self.filepath, "database.db")

        if not os.path.exists(db_path):
            return []

        try:
            lines = test_history_repo.read_legacy_lines(db_path)

            for line in lines:
                parts = line.strip().split("|")
                if len(parts) < 37:
                    continue

                if parts[0].startswith("#"):
                    continue


                row_class = parts[3].strip()
                if selected_class and row_class != selected_class:
                    continue


                try:
                    row_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                except Exception:
                    continue

                if start_date and row_date < start_date:
                    continue
                if end_date and row_date > end_date:
                    continue


                fio = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"


                task_results = {}
                for i in range(10):
                    val = parts[27 + i].strip()
                    task_results[i + 1] = int(val) if val in ["0", "1"] else 0

                data_list.append(
                    {
                        "date": row_date,
                        "class": row_class,
                        "fio": fio,
                        "tasks": task_results,
                    }
                )
            return data_list
        except Exception as e:
            print(f"Ошибка чтения статистики: {e}")
            return []

    def _create_widgets(self):
        """Создание виджетов."""

        self.tabview = ctk.CTkTabview(self.parent)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_heatmap = self.tabview.add("Карта проблем")
        self.tab_student = self.tabview.add("По ученику")
        self.tab_class = self.tabview.add("Рост класса")

        self._build_heatmap_tab()
        self._build_student_tab()
        self._build_class_tab()

    def _build_heatmap_tab(self):
        """Вкладка: Карта проблем."""
        frame = self.tab_heatmap

        ctrl_frame = ctk.CTkFrame(frame)
        ctrl_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(ctrl_frame, text="Класс:").pack(side="left", padx=5)
        self.cb_class_heatmap = ctk.CTkComboBox(
            ctrl_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        )
        self.cb_class_heatmap.pack(side="left", padx=5)
        heatmap_classes = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        if heatmap_classes:
            self.cb_class_heatmap.set(heatmap_classes[0])

        ctk.CTkLabel(ctrl_frame, text="С:").pack(side="left", padx=5)
        self.de_start_heatmap = DateEntry(
            ctrl_frame, width=12, date_pattern="yyyy-mm-dd"
        )
        self.de_start_heatmap.pack(side="left", padx=5)

        ctk.CTkLabel(ctrl_frame, text="По:").pack(side="left", padx=5)
        self.de_end_heatmap = DateEntry(ctrl_frame, width=12, date_pattern="yyyy-mm-dd")
        self.de_end_heatmap.pack(side="left", padx=5)

        self.plot_frame_heatmap = ctk.CTkFrame(frame, fg_color="white")
        self.plot_frame_heatmap.pack(fill="both", expand=True, padx=10, pady=5)

        ctk.CTkButton(
            ctrl_frame, text="Построить карту", command=self._draw_heatmap
        ).pack(side="left", padx=20)

    def _draw_heatmap(self):
        """Построить тепловую карту."""
        for widget in self.plot_frame_heatmap.winfo_children():
            widget.destroy()

        sel_class = self.cb_class_heatmap.get()
        s_date = self.de_start_heatmap.get_date()
        e_date = self.de_end_heatmap.get_date()

        data = self._get_stats_dataframe(sel_class, s_date, e_date)
        if not data:
            ctk.CTkLabel(
                self.plot_frame_heatmap, text="Нет данных за период", text_color="black"
            ).pack(pady=20)
            return

        daily_stats = {}
        for row in data:
            d = row["date"]
            scores = [row["tasks"][i] for i in range(1, 11)]
            if d not in daily_stats:
                daily_stats[d] = []
            daily_stats[d].append(scores)

        sorted_dates = sorted(daily_stats.keys())
        matrix = []
        for d in sorted_dates:
            day_avg = np.mean(daily_stats[d], axis=0)
            matrix.append(1 - day_avg)

        fig = Figure(figsize=(10, 6), dpi=100)
        ax = fig.add_subplot(111)

        data_array = np.array(matrix)
        if len(matrix) < 5:
            data_array = np.repeat(data_array, 3, axis=0)
            display_dates = []
            for d in sorted_dates:
                display_dates.extend([d.strftime("%d.%m"), "", ""])
        else:
            display_dates = [d.strftime("%d.%m") for d in sorted_dates]

        smoothed = gaussian_filter(data_array, sigma=(0.8, 0.5))

        im = ax.imshow(smoothed, aspect="auto", cmap="YlOrRd", interpolation="bicubic")

        ax.set_xticks(range(10))
        ax.set_xticklabels([f"#{i + 1}" for i in range(10)])
        ax.set_yticks(range(len(display_dates)))
        ax.set_yticklabels(display_dates, fontsize=8)

        ax.set_title(f"Карта ошибок: {sel_class}")
        fig.colorbar(im, ax=ax, label="Концентрация ошибок")

        canvas = FigureCanvasTkAgg(fig, master=self.plot_frame_heatmap)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def _build_student_tab(self):
        """Вкладка: По ученику."""
        frame = self.tab_student


        filter_panel = ctk.CTkFrame(frame, width=250)
        filter_panel.pack(side="left", fill="y", padx=10, pady=10)

        ctk.CTkLabel(
            filter_panel, text="1. Выберите класс:", font=(Theme.FONT_FAMILY_UI, 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        self.cb_class_student = ctk.CTkComboBox(
            filter_panel, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        )
        self.cb_class_student.pack(fill="x", padx=10, pady=5)
        student_classes = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        if student_classes:
            self.cb_class_student.set(student_classes[0])

        ctk.CTkLabel(
            filter_panel, text="2. Выберите ученика:", font=(Theme.FONT_FAMILY_UI, 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        self.cb_student = ctk.CTkComboBox(
            filter_panel, values=["Сначала выберите класс"]
        )
        self.cb_student.pack(fill="x", padx=10, pady=5)

        self.cb_class_student.configure(command=self._update_students_list)
        if student_classes:
            self._update_students_list(student_classes[0])

        ctk.CTkLabel(
            filter_panel, text="3. Задания (через запятую):", font=(Theme.FONT_FAMILY_UI, 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        self.entry_tasks_student = ctk.CTkEntry(
            filter_panel, placeholder_text="Например: 1, 5, 8"
        )
        self.entry_tasks_student.pack(fill="x", padx=10, pady=5)
        Theme.fix_cyrillic_input(self.entry_tasks_student)

        ctk.CTkLabel(filter_panel, text="4. Период:", font=(Theme.FONT_FAMILY_UI, 12, "bold")).pack(
            anchor="w", padx=10, pady=(10, 0)
        )
        self.de_s_student = DateEntry(filter_panel, width=12, date_pattern="yyyy-mm-dd")
        self.de_s_student.pack(padx=10, pady=5)
        self.de_e_student = DateEntry(filter_panel, width=12, date_pattern="yyyy-mm-dd")
        self.de_e_student.pack(padx=10, pady=5)


        self.scroll_charts = ctk.CTkScrollableFrame(frame, fg_color="transparent")
        self.scroll_charts.pack(
            side="right", fill="both", expand=True, padx=10, pady=10
        )

        ctk.CTkButton(
            filter_panel, text="Построить графики", command=self._draw_student_chart
        ).pack(fill="x", padx=10, pady=10)

    def _update_students_list(self, choice=None):
        """Обновить список учеников из таблицы students."""
        cls = self.cb_class_student.get()
        s_list = []
        try:
            for s in read_students_from_db(
                self.filepath + "/database.db",
                academic_year=_state.current_academic_year or None,
            ):
                if s["klass"] == cls:
                    s_list.append(
                        f"{s['lname']} {s['fname']} {s['och']}".strip()
                    )
        except Exception:
            pass

        sorted_list = sorted(s_list)
        if sorted_list:
            self.cb_student.configure(values=sorted_list)
            self.cb_student.set(sorted_list[0])
        else:
            self.cb_student.configure(values=["Нет учеников"])
            self.cb_student.set("Нет учеников")

    def _draw_student_chart(self):
        """Построить графики по ученику."""
        for widget in self.scroll_charts.winfo_children():
            widget.destroy()

        sel_class = self.cb_class_student.get()
        sel_student = self.cb_student.get()


        t_str = self.entry_tasks_student.get().strip()
        if not t_str:
            target_tasks = list(range(1, 11))
        else:
            try:
                target_tasks = [
                    int(x.strip()) for x in t_str.split(",") if x.strip().isdigit()
                ]
                target_tasks = [t for t in target_tasks if 1 <= t <= 10]
            except Exception:
                target_tasks = list(range(1, 11))


        data = self._get_stats_dataframe(
            sel_class, self.de_s_student.get_date(), self.de_e_student.get_date()
        )


        student_data = [d for d in data if d["fio"] == sel_student]

        if not student_data:
            ctk.CTkLabel(
                self.scroll_charts,
                text="Нет данных по этому ученику за выбранный период",
                font=(Theme.FONT_FAMILY_UI, 16),
            ).pack(pady=20)
            return


        for task_num in target_tasks:

            date_results = {}

            for row in student_data:
                d = row["date"]
                res = row["tasks"].get(task_num, 0)
                if d not in date_results:
                    date_results[d] = []
                date_results[d].append(res)

            if not date_results:
                continue

            sorted_dates = sorted(date_results.keys())


            task_frame = ctk.CTkFrame(self.scroll_charts, fg_color="#f8f9fa")
            task_frame.pack(fill="x", pady=10, padx=5)

            fig, ax = plt.subplots(figsize=(10, 4), dpi=80)
            fig.patch.set_facecolor("#f8f9fa")
            ax.set_facecolor(Theme.BG_BASE)


            x_pos = range(len(sorted_dates))
            display_dates = [d.strftime("%d.%m") for d in sorted_dates]


            for i, d in enumerate(sorted_dates):
                results = date_results[d]

                avg_result = sum(results) / len(results) if results else 0


                if avg_result >= 0.5:
                    color = "#4CAF50"
                    label_text = "1"
                else:
                    color = "#F44336"
                    label_text = "0"

                ax.bar(
                    i,
                    1.0,
                    color=color,
                    edgecolor="white",
                    linewidth=0.5,
                    width=0.8,
                )

                ax.text(
                    i,
                    0.5,
                    label_text,
                    ha="center",
                    va="center",
                    fontsize=10,
                    color="white",
                    fontweight="bold",
                )


            ax.set_xticks(list(x_pos))
            ax.set_xticklabels(display_dates, rotation=45, ha="right", fontsize=9)
            ax.set_ylabel("Попытки", fontsize=10, fontweight="bold")
            ax.set_ylim(0, 1.1)
            ax.set_title(f"Задание №{task_num}", fontsize=12, fontweight="bold")


            from matplotlib.patches import Patch

            legend_elements = [
                Patch(facecolor="#4CAF50", label="Верно"),
                Patch(facecolor="#F44336", label="Ошибка"),
            ]
            ax.legend(
                handles=legend_elements, loc="upper right", fontsize=8, frameon=False
            )


            ax.yaxis.grid(True, linestyle="--", alpha=0.5, color="gray")
            ax.set_axisbelow(True)


            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)

            fig.tight_layout()

            chart_container = ctk.CTkFrame(task_frame, fg_color="white")
            chart_container.pack(fill="both", expand=True, padx=5, pady=5)

            canvas = FigureCanvasTkAgg(fig, master=chart_container)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)

    def _build_class_tab(self):
        """Вкладка: Рост класса."""
        frame = self.tab_class

        ctrl_frame = ctk.CTkFrame(frame)
        ctrl_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(ctrl_frame, text="Класс:").pack(side="left", padx=5)
        self.cb_class_growth = ctk.CTkComboBox(
            ctrl_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        )
        self.cb_class_growth.pack(side="left", padx=5)
        growth_classes = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        if growth_classes:
            self.cb_class_growth.set(growth_classes[0])

        ctk.CTkLabel(ctrl_frame, text="С:").pack(side="left", padx=5)
        self.de_start_growth = DateEntry(
            ctrl_frame, width=12, date_pattern="yyyy-mm-dd"
        )
        self.de_start_growth.pack(side="left", padx=5)

        ctk.CTkLabel(ctrl_frame, text="По:").pack(side="left", padx=5)
        self.de_end_growth = DateEntry(ctrl_frame, width=12, date_pattern="yyyy-mm-dd")
        self.de_end_growth.pack(side="left", padx=5)

        self.plot_frame_growth = ctk.CTkFrame(frame, fg_color="white")
        self.plot_frame_growth.pack(fill="both", expand=True, padx=10, pady=5)

        ctk.CTkButton(
            ctrl_frame, text="Показать рост", command=self._draw_class_growth
        ).pack(side="left", padx=20)

    def _draw_class_growth(self):
        """Построить график роста класса."""
        for widget in self.plot_frame_growth.winfo_children():
            widget.destroy()

        sel_class = self.cb_class_growth.get()
        s_date = self.de_start_growth.get_date()
        e_date = self.de_end_growth.get_date()

        data = self._get_stats_dataframe(sel_class, s_date, e_date)
        if not data:
            ctk.CTkLabel(
                self.plot_frame_growth, text="Нет данных за период", text_color="black"
            ).pack(pady=20)
            return


        daily_scores = {}
        for row in data:
            d = row["date"]
            if d not in daily_scores:
                daily_scores[d] = []
            total = sum(row["tasks"].values())
            daily_scores[d].append(total)

        sorted_dates = sorted(daily_scores.keys())
        averages = [np.mean(daily_scores[d]) for d in sorted_dates]

        fig, ax = plt.subplots(figsize=(10, 6), dpi=100)
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        display_dates = [d.strftime("%d.%m") for d in sorted_dates]
        ax.plot(
            display_dates,
            averages,
            "g-o",
            linewidth=2,
            markersize=6,
            label="Средний балл",
        )

        ax.set_title(f"Рост класса: {sel_class}", fontsize=14, fontweight="bold")
        ax.set_xlabel("Дата")
        ax.set_ylabel("Средний балл")
        ax.set_ylim(0, 11)
        ax.grid(True, alpha=0.3)
        ax.legend()

        fig.autofmt_xdate()
        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=self.plot_frame_growth)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

