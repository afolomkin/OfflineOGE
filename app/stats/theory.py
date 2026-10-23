"""Auto-split from start.py (classes: TheoryAnalysisPanel, TheoryGraphPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.core import test_history_repo
from app.ui import icons as ui_icons
from app.stats import ui_style, scope


class TheoryAnalysisPanel:
    """Встраиваемая панель анализа использования теории за 2 периода."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self._create_widgets()

    def _create_widgets(self):
        """Создание виджетов."""
        ui_style.page_header(
            self.parent,
            ui_icons.book,
            "Анализ теории",
            "Сравнение использования подсказок за два периода",
        )


        filter_frame = ui_style.toolbar(self.parent)

        ui_style.field_label(filter_frame, "Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=(0, 5)
        )
        self.class_combobox = ttk.Combobox(
            filter_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None), width=10, state="readonly"
        )
        self.class_combobox.grid(row=0, column=1, padx=(0, 10))
        scope.set_default_class(self.class_combobox, self.class_combobox["values"])

        ui_style.field_label(filter_frame, "Период 1 с:").grid(row=0, column=2, padx=(0, 5))
        (start1, end1), (start2, end2) = scope.split_admin_period()

        self.period1_start = DateEntry(
            filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period1_start.set_date(start1)
        self.period1_start.grid(row=0, column=3, padx=(0, 8))

        ui_style.field_label(filter_frame, "по:").grid(row=0, column=4, padx=(0, 5))
        self.period1_end = DateEntry(
            filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period1_end.set_date(end1)
        self.period1_end.grid(row=0, column=5, padx=(0, 12))

        ui_style.field_label(filter_frame, "Период 2 с:").grid(row=0, column=6, padx=(0, 5))
        self.period2_start = DateEntry(
            filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period2_start.set_date(start2)
        self.period2_start.grid(row=0, column=7, padx=(0, 8))

        ui_style.field_label(filter_frame, "по:").grid(row=0, column=8, padx=(0, 5))
        self.period2_end = DateEntry(
            filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period2_end.set_date(end2)
        self.period2_end.grid(row=0, column=9, padx=(0, 12))

        ui_style.primary_button(
            filter_frame,
            "Анализировать",
            self._analyze_theory,
            compact=True,
        ).grid(row=0, column=10)


        self.results_container = tk.Frame(self.parent, bg=ui_style.PAGE_BG)
        self.results_container.pack(fill=BOTH, expand=True, padx=12, pady=(0, 12))

    def _analyze_theory(self):
        """Анализ использования теории за 2 периода."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            return

        try:
            p1_start = datetime.strptime(self.period1_start.get(), "%Y-%m-%d").date()
            p1_end = datetime.strptime(self.period1_end.get(), "%Y-%m-%d").date()
            p2_start = datetime.strptime(self.period2_start.get(), "%Y-%m-%d").date()
            p2_end = datetime.strptime(self.period2_end.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return


        for widget in self.results_container.winfo_children():
            widget.destroy()


        student_theory = {}
        db_path = os.path.join(self.filepath, "database.db")

        try:
            for line in test_history_repo.iter_legacy_lines(db_path):
                parts = line.strip().split("|")
                if len(parts) < 50:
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

                fio = f"{parts[4].strip()} {parts[5].strip()}"


                try:
                    theory_count = int(parts[50].strip())
                except Exception:
                    theory_count = 0

                if fio not in student_theory:
                    student_theory[fio] = {
                        "period1": 0,
                        "period2": 0,
                        "p1_sessions": 0,
                        "p2_sessions": 0,
                    }

                if p1_start <= record_date <= p1_end:
                    student_theory[fio]["period1"] += theory_count
                    student_theory[fio]["p1_sessions"] += 1
                elif p2_start <= record_date <= p2_end:
                    student_theory[fio]["period2"] += theory_count
                    student_theory[fio]["p2_sessions"] += 1
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")
            return

        if not student_theory:
            Label(
                self.results_container,
                text=f"Нет данных для класса {selected_class}",
                font=(Theme.FONT_FAMILY_UI, 14),
                bg=ui_style.PAGE_BG,
                fg=ui_style.MUTED,
            ).pack(pady=50)
            return


        table_card = ui_style.card(self.results_container)
        table_card.pack(fill=BOTH, expand=True)

        table_frame = tk.Frame(table_card, bg=ui_style.SURFACE)
        table_frame.pack(fill=BOTH, expand=True, padx=8, pady=8)

        columns = ("ФИО", "Период 1 (откр.)", "Период 2 (откр.)", "Изменение", "Тренд")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=20)

        style = ttk.Style()
        ui_style.setup_tree(style, "Theory.Treeview")

        tree.configure(style="Theory.Treeview")

        tree.heading("ФИО", text="ФИО")
        tree.heading("Период 1 (откр.)", text="Период 1 (открытий)")
        tree.heading("Период 2 (откр.)", text="Период 2 (открытий)")
        tree.heading("Изменение", text="Изменение")
        tree.heading("Тренд", text="Тренд")

        tree.column("ФИО", width=300, anchor=tk.W)
        for col in columns[1:]:
            tree.column(col, width=180, anchor=tk.CENTER)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)


        for idx, (fio, data) in enumerate(sorted(student_theory.items())):
            p1 = data["period1"]
            p2 = data["period2"]
            change = p2 - p1

            if change > 0:
                trend = "↑ Рост"
                tag = "growth"
            elif change < 0:
                trend = "↓ Снижение"
                tag = "decline"
            else:
                trend = "→ Без изменений"
                tag = "stable"

            stripe = "oddrow" if idx % 2 == 0 else "evenrow"
            tree.insert(
                "", tk.END, values=(fio, p1, p2, f"{change:+d}", trend),
                tags=(tag, stripe),
            )

        tree.tag_configure("growth", foreground="#047857")
        tree.tag_configure("decline", foreground="#BE123C")
        tree.tag_configure("stable", foreground=ui_style.MUTED)
        tree.tag_configure("oddrow", background=ui_style.SURFACE)
        tree.tag_configure("evenrow", background=ui_style.SURFACE_ALT)


        total_p1 = sum(d["period1"] for d in student_theory.values())
        total_p2 = sum(d["period2"] for d in student_theory.values())
        growth_count = sum(
            1 for d in student_theory.values() if d["period2"] > d["period1"]
        )
        decline_count = sum(
            1 for d in student_theory.values() if d["period2"] < d["period1"]
        )

        summary_card = ui_style.card(self.results_container)
        summary_card.pack(fill=X, pady=(8, 0), before=table_card)

        summary = tk.Label(
            summary_card,
            text=(
                f"Итого: Период 1 — {total_p1} открытий, Период 2 — {total_p2} открытий | "
                f"Рост: {growth_count}, Снижение: {decline_count}, Без изменений: {len(student_theory) - growth_count - decline_count}"
            ),
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            bg=ui_style.SURFACE,
            fg=ui_style.TEXT,
            pady=12,
            wraplength=1200,
            justify=tk.LEFT,
            anchor="w",
        )
        summary.pack(fill=X, padx=14)


class TheoryGraphPanel:
    """Встраиваемая панель графика использования теории (сравнение 2 периодов)."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.graph_type_var = StringVar(value="smooth")
        self.show_sum_var = BooleanVar(value=True)
        self.class_vars = {}
        self.plot_container = None
        self._create_widgets()

    def _create_widgets(self):
        """Создание элементов управления (ctk стиль)."""

        ui_style.page_header(
            self.parent,
            ui_icons.chart_line,
            "График теории",
            "Использование подсказок по классам за два периода",
        )

        checkbox_frame = ui_style.card_ctk(self.parent)
        checkbox_frame.pack(fill="x", padx=12, pady=(0, 8))

        classes_list = self._get_classes_from_statistic()
        default_class = scope.pick_default_class(classes_list)

        ctk.CTkLabel(
            checkbox_frame,
            text="Выбери классы:",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=ui_style.TEXT,
        ).pack(side="left", padx=10)

        checkboxes_container_frame = ctk.CTkFrame(checkbox_frame, fg_color="transparent")
        checkboxes_container_frame.pack(side="left", fill="x", expand=True)

        for cls in classes_list[:10]:
            var = BooleanVar(value=(cls == default_class))
            cb = ctk.CTkCheckBox(
                checkboxes_container_frame,
                text=f"Класс {cls}",
                variable=var,
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=ui_style.TEXT_SECONDARY,
                fg_color=ui_style.PRIMARY,
                hover_color=ui_style.PRIMARY_HOVER,
                border_color=ui_style.BORDER,
            )
            cb.pack(side="left", padx=2)
            self.class_vars[cls] = var


        self._create_period_frames()


        self._create_control_frame()


        self.plot_container = ui_style.card_ctk(self.parent)
        self.plot_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _get_classes_from_statistic(self):
        """Получение списка классов из истории тестов."""
        db_path = os.path.join(self.filepath, "database.db")
        try:
            return test_history_repo.existing_classes(
                db_path,
                academic_year=_state.current_academic_year or None,
            )
        except Exception:
            return []

    def _create_period_frames(self):
        """Создание фреймов периодов (ctk стиль)."""
        periods_frame = ui_style.card_ctk(self.parent)
        periods_frame.pack(fill="x", padx=12, pady=(0, 8))

        (start1, end1), (start2, end2) = scope.split_admin_period()

        period1_frame = ctk.CTkFrame(periods_frame, fg_color="transparent")
        period1_frame.pack(side="left", padx=20)
        ctk.CTkLabel(
            period1_frame,
            text="Период 1:",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=ui_style.TEXT,
        ).pack(side="left", padx=5)

        self.start1_entry = DateEntry(
            period1_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start1_entry.set_date(start1)
        self.start1_entry.pack(side="left", padx=5)

        ctk.CTkLabel(
            period1_frame,
            text="по",
            font=ctk.CTkFont(size=12),
            text_color=ui_style.MUTED,
        ).pack(side="left", padx=5)
        self.end1_entry = DateEntry(
            period1_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end1_entry.set_date(end1)
        self.end1_entry.pack(side="left", padx=5)

        period2_frame = ctk.CTkFrame(periods_frame, fg_color="transparent")
        period2_frame.pack(side="left", padx=20)
        ctk.CTkLabel(
            period2_frame,
            text="Период 2:",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=ui_style.TEXT,
        ).pack(side="left", padx=5)

        self.start2_entry = DateEntry(
            period2_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start2_entry.set_date(start2)
        self.start2_entry.pack(side="left", padx=5)

        ctk.CTkLabel(
            period2_frame,
            text="по",
            font=ctk.CTkFont(size=12),
            text_color=ui_style.MUTED,
        ).pack(side="left", padx=5)
        self.end2_entry = DateEntry(
            period2_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end2_entry.set_date(end2)
        self.end2_entry.pack(side="left", padx=5)

    def _create_control_frame(self):
        """Фрейм с кнопками управления (ctk стиль)."""
        control_frame = ui_style.card_ctk(self.parent)
        control_frame.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkRadioButton(
            control_frame,
            text="Гладкие кривые",
            variable=self.graph_type_var,
            value="smooth",
            font=ctk.CTkFont(size=12),
            text_color=ui_style.TEXT_SECONDARY,
            fg_color=ui_style.PRIMARY,
            hover_color=ui_style.PRIMARY_HOVER,
            border_color=ui_style.BORDER,
        ).pack(side="left", padx=10)

        ctk.CTkRadioButton(
            control_frame,
            text="Гистограмма",
            variable=self.graph_type_var,
            value="bar",
            font=ctk.CTkFont(size=12),
            text_color=ui_style.TEXT_SECONDARY,
            fg_color=ui_style.PRIMARY,
            hover_color=ui_style.PRIMARY_HOVER,
            border_color=ui_style.BORDER,
        ).pack(side="left", padx=10)

        ctk.CTkCheckBox(
            control_frame,
            text="Сумма нажатий",
            variable=self.show_sum_var,
            font=ctk.CTkFont(size=12),
            text_color=ui_style.TEXT_SECONDARY,
            fg_color=ui_style.PRIMARY,
            hover_color=ui_style.PRIMARY_HOVER,
            border_color=ui_style.BORDER,
        ).pack(side="left", padx=10)

        ui_style.primary_button_ctk(
            control_frame,
            "Построить график",
            self.draw_graphs,
            width=180,
            height=35,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="left", padx=10)

    def draw_graphs(self):
        """Построение графиков."""
        for widget in self.plot_container.winfo_children():
            widget.destroy()

        try:
            selected_classes = [
                cls for cls, var in self.class_vars.items() if var.get()
            ]
            if not selected_classes:
                ctk.CTkLabel(
                    self.plot_container,
                    text="Выбери классы!",
                    font=ctk.CTkFont(size=20),
                    text_color=ui_style.MUTED,
                ).pack(expand=True)
                return

            start1 = datetime.strptime(self.start1_entry.get(), "%Y-%m-%d").date()
            end1 = datetime.strptime(self.end1_entry.get(), "%Y-%m-%d").date()
            start2 = datetime.strptime(self.start2_entry.get(), "%Y-%m-%d").date()
            end2 = datetime.strptime(self.end2_entry.get(), "%Y-%m-%d").date()
        except ValueError as e:
            ctk.CTkLabel(
                self.plot_container,
                text=f"Ошибка даты: {e}",
                font=ctk.CTkFont(size=16),
                text_color=ui_style.DANGER,
            ).pack(pady=50)
            return


        cols = len(selected_classes)
        fig, axes = plt.subplots(2, cols, figsize=(5 * cols, 4.6))
        fig.patch.set_facecolor(ui_style.SURFACE)
        if cols == 1:
            axes = axes.reshape(2, 1)

        for idx, selected_class in enumerate(selected_classes):
            for row, (start_date, end_date, title) in enumerate(
                [
                    (
                        start1,
                        end1,
                        f"Период 1: {start1.strftime('%d.%m')}-{end1.strftime('%d.%m')}",
                    ),
                    (
                        start2,
                        end2,
                        f"Период 2: {start2.strftime('%d.%m')}-{end2.strftime('%d.%m')}",
                    ),
                ]
            ):
                ax = axes[row, idx]
                ax.set_facecolor(ui_style.SURFACE)
                self._draw_class_data(ax, selected_class, start_date, end_date, title)

        plt.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=self.plot_container)
        canvas.draw()

        footer = ctk.CTkFrame(self.plot_container, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=16, pady=(6, 10))

        ctk.CTkLabel(
            footer,
            text=f"Классов: {len(selected_classes)} | Сумма {'вкл' if self.show_sum_var.get() else 'выкл'}",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=ui_style.TEXT,
        ).pack(side="left")

        ui_style.secondary_button_ctk(
            footer,
            "Сохранить PNG",
            lambda: fig.savefig(
                f"2периода_{len(selected_classes)}_классов.png",
                dpi=300,
                bbox_inches="tight",
            ),
            height=32,
        ).pack(side="right")

        canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=(10, 0))

    def _draw_class_data(self, ax, selected_class, start_date, end_date, title):
        """Отрисовка данных для класса."""
        from collections import defaultdict

        date_nohints = defaultdict(int)
        date_used_hints_count = defaultdict(int)
        date_used_hints_sum = defaultdict(int)

        db_path = os.path.join(self.filepath, "database.db")
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = [p.strip() for p in line.strip().split("|")]
            if len(parts) < 51:
                continue
            if parts[3] != selected_class:
                continue

            try:
                test_date = datetime.strptime(parts[2], "%Y-%m-%d").date()
                if not (start_date <= test_date <= end_date):
                    continue

                hints = int(parts[50]) if parts[50].isdigit() else 0

                if hints == 0:
                    date_nohints[test_date] += 1
                else:
                    date_used_hints_count[test_date] += 1
                    date_used_hints_sum[test_date] += hints
            except ValueError:
                continue

        dates = sorted(
            set(
                list(date_nohints)
                + list(date_used_hints_count)
                + list(date_used_hints_sum)
            )
        )
        if not dates:
            ax.text(
                0.5,
                0.5,
                "Нет данных",
                ha="center",
                va="center",
                transform=ax.transAxes,
                fontsize=14,
                fontweight="bold",
                color=ui_style.MUTED,
            )
            ax.set_title(f"{selected_class}\n{title}", fontsize=12, color=ui_style.TEXT)
            ui_style.style_axes(ax)
            return

        nohints_y = [date_nohints[d] for d in dates]
        hints_count_y = [date_used_hints_count[d] for d in dates]
        hints_sum_y = [date_used_hints_sum[d] for d in dates]

        date_labels = [d.strftime("%d.%m") for d in dates]
        ax.set_xticks(range(len(dates)))
        ax.set_xticklabels(date_labels, rotation=45, ha="right")

        total_nohints = sum(nohints_y)
        total_hints_count = sum(hints_count_y)
        total_hints_sum = sum(hints_sum_y)

        if self.graph_type_var.get() == "smooth":
            self._draw_smooth_lines(
                ax,
                dates,
                nohints_y,
                hints_count_y,
                hints_sum_y,
                total_nohints,
                total_hints_count,
                total_hints_sum,
            )
        else:
            self._draw_bars(
                ax,
                dates,
                nohints_y,
                hints_count_y,
                hints_sum_y,
                total_nohints,
                total_hints_count,
                total_hints_sum,
            )

        ax.set_title(f"{selected_class} • {title}", fontsize=12, color=ui_style.TEXT)

    def _draw_smooth_lines(
        self,
        ax,
        dates,
        nohints_y,
        hints_count_y,
        hints_sum_y,
        total_nohints,
        total_hints_count,
        total_hints_sum,
    ):
        """Гладкие линейные графики."""
        show_sum = self.show_sum_var.get()
        x_range = range(len(dates))

        if total_hints_count > 0:
            ax.plot(
                x_range,
                hints_count_y,
                "o-",
                color=ui_style.WARNING,
                linewidth=2.5,
                label=f"Нажали ({total_hints_count})",
                markersize=7,
            )
            if show_sum and total_hints_sum > 0:
                ax.plot(
                    x_range,
                    hints_sum_y,
                    "s-",
                    color=ui_style.DANGER,
                    linewidth=2.5,
                    label=f"Сумма ({total_hints_sum})",
                    markersize=6,
                )

        if total_nohints > 0:
            ax.plot(
                x_range,
                nohints_y,
                "D-",
                color=ui_style.SUCCESS,
                linewidth=2.5,
                label=f"Без ({total_nohints})",
                markersize=7,
            )

        ax.legend(fontsize=9, frameon=False)
        ax.set_ylabel("Кол-во учеников", fontsize=10, color=ui_style.TEXT_SECONDARY)
        ax.tick_params(colors=ui_style.TEXT_SECONDARY)
        ui_style.style_axes(ax)

    def _draw_bars(
        self,
        ax,
        dates,
        nohints_y,
        hints_count_y,
        hints_sum_y,
        total_nohints,
        total_hints_count,
        total_hints_sum,
    ):
        """Столбчатая диаграмма."""
        import numpy as np

        show_sum = self.show_sum_var.get()
        x = np.arange(len(dates))
        width = 0.25

        if total_hints_count > 0:
            ax.bar(
                x,
                hints_count_y,
                width,
                label=f"Нажали ({total_hints_count})",
                color=ui_style.WARNING,
                alpha=0.9,
            )
            if show_sum and total_hints_sum > 0:
                ax.bar(
                    x + width,
                    hints_sum_y,
                    width,
                    label=f"Сумма ({total_hints_sum})",
                    color=ui_style.DANGER,
                    alpha=0.9,
                )

        if total_nohints > 0:
            ax.bar(
                x + (width if show_sum and total_hints_sum > 0 else 0),
                nohints_y,
                width,
                label=f"Без ({total_nohints})",
                color=ui_style.SUCCESS,
                alpha=0.9,
            )

        ax.set_xticks(x + width / 2 if show_sum else x)
        ax.legend(fontsize=9, frameon=False)
        ax.tick_params(colors=ui_style.TEXT_SECONDARY)
        ui_style.style_axes(ax)

    def _safe_clear_container(self, container):
        """Безопасная очистка контейнера."""
        for widget in container.winfo_children():
            try:
                widget.destroy()
            except Exception:
                pass

