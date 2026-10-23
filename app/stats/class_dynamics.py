"""Auto-split from start.py (classes: ClassDynamicsPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.core import test_history_repo
from app.ui import icons as ui_icons
from app.stats import ui_style, scope


class ClassDynamicsPanel:
    """Встраиваемая панель динамики оценок класса за период."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.student_data = {}
        self._create_widgets()

    def _create_widgets(self):
        """Создание виджетов."""

        ui_style.page_header(
            self.parent,
            ui_icons.dynamics,
            "Динамика класса",
            "Изменение оценок учеников за выбранный период",
        )

        filter_frame = ui_style.toolbar(self.parent)

        ui_style.field_label(filter_frame, "Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=(0, 5)
        )
        self.class_combobox = ttk.Combobox(
            filter_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None), width=10, state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.class_combobox.grid(row=0, column=1, padx=(0, 10))
        scope.set_default_class(self.class_combobox, self.class_combobox["values"])

        ui_style.field_label(filter_frame, "Период с:").grid(
            row=0, column=2, padx=(0, 5)
        )
        period_start, period_end = scope.admin_period()

        self.start_date_entry = DateEntry(
            filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date_entry.set_date(period_start)
        self.start_date_entry.grid(row=0, column=3, padx=(0, 8))

        ui_style.field_label(filter_frame, "по:").grid(row=0, column=4, padx=(0, 5))
        self.end_date_entry = DateEntry(
            filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date_entry.set_date(period_end)
        self.end_date_entry.grid(row=0, column=5, padx=(0, 12))

        ui_style.primary_button(
            filter_frame, "Показать", self._show_dynamics, compact=True
        ).grid(row=0, column=6, padx=(0, 8))


        self.chart_container = tk.Frame(self.parent, bg=ui_style.PAGE_BG)
        self.chart_container.pack(fill=BOTH, expand=True, padx=12, pady=(0, 12))


        self.chart_container.configure(height=700)
        self.chart_container.pack_propagate(False)

    def _show_dynamics(self):
        """Показать динамику класса."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            return

        try:
            start_date = datetime.strptime(
                self.start_date_entry.get(), "%Y-%m-%d"
            ).date()
            end_date = datetime.strptime(self.end_date_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return


        for widget in self.chart_container.winfo_children():
            widget.destroy()


        self.student_data = {}
        db_path = os.path.join(self.filepath, "database.db")

        try:
            for line in test_history_repo.iter_legacy_lines(db_path):
                parts = line.strip().split("|")
                if len(parts) < 49:
                    continue

                class_name = parts[3].strip()
                if class_name != selected_class:
                    continue

                try:
                    record_date = datetime.strptime(
                        parts[2].strip(), "%Y-%m-%d"
                    ).date()
                except ValueError:
                    continue

                if record_date < start_date or record_date > end_date:
                    continue

                surname = parts[4].strip()
                name = parts[5].strip()
                full_name = f"{surname} {name}"

                try:
                    score = int(parts[37].strip())
                except Exception:
                    score = 0

                if full_name not in self.student_data:
                    self.student_data[full_name] = []
                self.student_data[full_name].append((record_date, score))
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")
            return

        if not self.student_data:
            Label(
                self.chart_container,
                text=f"Нет данных для класса {selected_class} за выбранный период",
                font=(Theme.FONT_FAMILY_UI, 14),
                bg=ui_style.PAGE_BG,
                fg=ui_style.MUTED,
            ).pack(pady=50)
            return


        for student in self.student_data:
            self.student_data[student].sort(key=lambda x: x[0])

        period_str = (
            f"{start_date.strftime('%d.%m.%Y')} - {end_date.strftime('%d.%m.%Y')}"
        )
        header = Label(
            self.chart_container,
            text=f"Динамика оценок: {selected_class} класс ({period_str})",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg=ui_style.PAGE_BG,
            fg=ui_style.TEXT,
        )
        header.pack(fill=X, pady=(10, 5))

        info = Label(
            self.chart_container,
            text=f"Количество учеников: {len(self.student_data)}",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=ui_style.PAGE_BG,
            fg=ui_style.MUTED,
        )
        info.pack()


        num_students = len(self.student_data)


        fig_width = 16
        fig_height_per_student = 2.8
        fig_height = max(num_students * fig_height_per_student + 2, 8)

        fig = Figure(
            figsize=(fig_width, fig_height),
            facecolor=ui_style.SURFACE,
            dpi=90,
        )
        fig.suptitle(
            f"Динамика баллов: {selected_class} класс",
            fontsize=16,
            fontweight="bold",
            color=ui_style.TEXT,
            y=0.995,
        )

        colors = list(ui_style.CHART_COLORS)

        for idx, (student_name, scores) in enumerate(
            sorted(self.student_data.items()), 1
        ):
            ax = fig.add_subplot(num_students, 1, idx)
            ax.set_facecolor(ui_style.SURFACE)

            dates = [item[0].strftime("%d.%m") for item in scores]
            score_values = [item[1] for item in scores]
            color = colors[(idx - 1) % len(colors)]

            avg_score = sum(score_values) / len(score_values)
            avg_grade = _state.utils.calculate_grade(avg_score)

            ax.plot(
                dates,
                score_values,
                marker="o",
                linestyle="-",
                linewidth=3,
                color=color,
                markersize=9,
                label=student_name,
            )
            ax.fill_between(range(len(dates)), score_values, alpha=0.15, color=color)

            for i, (date_str, sc) in enumerate(zip(dates, score_values)):
                grade = _state.utils.calculate_grade(sc)
                ax.annotate(
                    f"{grade} ({sc})",
                    (i, sc),
                    textcoords="offset points",
                    xytext=(0, 15),
                    ha="center",
                    fontsize=10,
                    fontweight="bold",
                    color=color,
                )

            ax.axhline(
                y=avg_score, color=ui_style.MUTED, linestyle="--", linewidth=1.5, alpha=0.7
            )
            ax.set_title(
                f"{student_name} | Ср. балл: {avg_score:.1f} | Ср. оценка: {avg_grade}",
                fontsize=12,
                fontweight="bold",
                pad=10,
            )
            ax.set_ylabel("Баллы", fontsize=11, labelpad=8)
            ax.set_xlabel("Дата", fontsize=11, labelpad=8)
            ax.set_ylim(-1, 13)
            ax.set_yticks(range(0, 13))
            ax.set_yticklabels(range(0, 13), fontsize=10)
            ax.tick_params(axis="x", rotation=30, labelsize=9, pad=5)
            ax.grid(True, color=ui_style.BORDER, linestyle="--", alpha=0.8)
            ax.set_axisbelow(True)
            ax.legend(loc="upper right", fontsize=10)


        fig.subplots_adjust(
            left=0.1,
            right=0.95,
            top=0.95,
            bottom=0.05,
            hspace=0.45,
        )


        scroll_main = ui_style.card(self.chart_container)
        scroll_main.pack(fill=BOTH, expand=True, padx=10, pady=10)

        canvas_outer = tk.Canvas(scroll_main, bg=ui_style.SURFACE, highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            scroll_main, orient="vertical", command=canvas_outer.yview
        )
        scroll_inner = Frame(canvas_outer, bg=ui_style.SURFACE)

        scroll_inner.bind(
            "<Configure>",
            lambda e: canvas_outer.configure(scrollregion=canvas_outer.bbox("all")),
        )

        canvas_outer.create_window((0, 0), window=scroll_inner, anchor="nw")
        canvas_outer.configure(yscrollcommand=scrollbar.set)

        canvas_outer.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        canvas = FigureCanvasTkAgg(fig, master=scroll_inner)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="x", expand=False)


        def _on_mousewheel(event):
            canvas_outer.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas_outer.bind("<MouseWheel>", _on_mousewheel)
        scroll_inner.bind("<MouseWheel>", _on_mousewheel)

