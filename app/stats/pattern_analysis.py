"""Анализ повторяющихся ошибок и аномалий времени по заданиям с графикой.

Отчёт фильтруется по учебному году и диапазону дат, чтобы не смешивать
учеников разных учебных периодов.
"""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.ui import icons as ui_icons
from app.stats import ui_style, scope
from app.core import settings_repo, test_history_repo

from datetime import datetime


class PatternAnalysisPanel:
    """Выявляет у учеников повторяющиеся ошибки в одних и тех же заданиях,
    а также аномалии времени (слишком быстро — угадывание, слишком медленно —
    затруднения). Результат — сводный график и карточки."""

    ALL_YEARS = "Все годы"

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self._results = None
        self._sel_class = ""
        self._period_label = ""
        self._years = []
        self._create_widgets()

    def _create_widgets(self):
        ui_style.page_header(
            self.parent,
            ui_icons.warning_icon,
            "Повторяющиеся ошибки",
            "Паттерны ошибок и аномалии времени по заданиям",
            badge_color=ui_style.WARNING_SOFT,
            icon_color=ui_style.WARNING,
        )

        filter_frame = ui_style.toolbar(self.parent)

        controls = tk.Frame(filter_frame, bg=ui_style.SURFACE)
        controls.pack(fill=tk.X)

        self._years = self._get_available_years()
        current_year = self._current_academic_year()
        if current_year not in self._years:
            current_year = self._years[0] if self._years else self.ALL_YEARS

        ui_style.field_label(controls, "Уч. год:").pack(side="left", padx=(0, 5))
        self.cb_year = ttk.Combobox(
            controls,
            values=[self.ALL_YEARS] + self._years,
            width=12,
            state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.cb_year.set(current_year)
        self.cb_year.pack(side="left", padx=5)
        self.cb_year.bind("<<ComboboxSelected>>", self._on_year_changed)

        ui_style.field_label(controls, "Класс:").pack(side="left", padx=(8, 5))
        classes = self._classes_for_year(current_year)
        self.cb_class = ttk.Combobox(
            controls, values=classes, width=14,
            state="readonly", font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.cb_class.pack(side="left", padx=5)
        scope.set_default_class(self.cb_class, classes)

        ui_style.field_label(controls, "С:").pack(side="left", padx=(8, 2))
        self.date_from = DateEntry(
            controls,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.date_from.pack(side="left", padx=2)

        ui_style.field_label(controls, "По:").pack(side="left", padx=(5, 2))
        self.date_to = DateEntry(
            controls,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.date_to.pack(side="left", padx=2)
        self._set_admin_period()

        self.btn_analyze = ui_style.primary_button(
            controls, "Анализировать", self._run_analysis, compact=True
        )
        self.btn_analyze.pack(side="left", padx=10)

        self.info_var = tk.StringVar(value="")
        tk.Label(
            filter_frame,
            textvariable=self.info_var,
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
        ).pack(anchor="w", pady=(4, 0))

        outer = tk.Frame(self.parent, bg=ui_style.PAGE_BG)
        outer.pack(fill=BOTH, expand=True, padx=12, pady=(0, 12))

        self.chart_summary_frame = ui_style.card(outer)
        self.chart_summary_frame.pack(fill=tk.X, pady=(0, 8))

        canvas_outer = tk.Canvas(outer, bg=ui_style.PAGE_BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical",
                                  command=canvas_outer.yview)
        self.scroll_inner = tk.Frame(canvas_outer, bg=ui_style.PAGE_BG)

        self.scroll_inner.bind(
            "<Configure>",
            lambda e: canvas_outer.configure(
                scrollregion=canvas_outer.bbox("all")
            )
        )

        canvas_outer.create_window((0, 0), window=self.scroll_inner, anchor="nw")
        canvas_outer.configure(yscrollcommand=scrollbar.set)

        canvas_outer.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def _stretch_inner(event):
            canvas_outer.itemconfig(1, width=event.width)
        canvas_outer.bind("<Configure>", _stretch_inner)

        def _on_mousewheel(event):
            canvas_outer.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas_outer.bind("<MouseWheel>", _on_mousewheel)
        self.scroll_inner.bind("<MouseWheel>", _on_mousewheel)

        self._canvas_outer = canvas_outer

    # ------------------------------------------------------------------
    # Фильтры периода
    # ------------------------------------------------------------------

    def _current_academic_year(self):
        """Текущий учебный год из настроек активной базы."""
        try:
            year = settings_repo.get_current_academic_year(self.filepath)
        except Exception:
            year = ""
        year = str(year or "").strip()
        if year:
            return year
        return str(getattr(_state, "current_academic_year", "") or "").strip()

    def _get_available_years(self):
        """Учебные годы, которые есть в активной базе."""
        years: set[str] = set()
        if os.path.exists(self.db_path):
            try:
                conn = sqlite3.connect(self.db_path)
                try:
                    for table in ("students", "test_history"):
                        try:
                            rows = conn.execute(
                                f"SELECT DISTINCT academic_year FROM {table} "
                                "WHERE COALESCE(TRIM(academic_year), '') <> ''"
                            ).fetchall()
                        except sqlite3.Error:
                            continue
                        for (value,) in rows:
                            value = str(value or "").strip()
                            if value:
                                years.add(value)
                finally:
                    conn.close()
            except sqlite3.Error:
                pass

        current = self._current_academic_year()
        if current:
            years.add(current)
        return sorted(years, reverse=True)

    def _classes_for_year(self, year):
        """Список классов, по которым есть тесты за выбранный год."""
        utils = getattr(_state, "utils", None)
        academic_year = None if year == self.ALL_YEARS else (year or None)

        classes = []
        try:
            classes = test_history_repo.existing_classes(
                self.db_path, academic_year=academic_year
            )
        except Exception:
            classes = []

        if not classes and utils is not None:
            try:
                classes = utils.load_class_list(academic_year=academic_year)
            except Exception:
                classes = []

        return [c for c in classes if c and c != "Нет данных"]

    def _configured_period(self):
        """Период из настроек активной базы (запасной вариант)."""
        return scope.admin_period()

    def _set_admin_period(self):
        """Подставить в поля период из «Администратор → Настройки»."""
        start, end = scope.admin_period()
        try:
            self.date_from.set_date(start)
            self.date_to.set_date(end)
        except Exception:
            pass

    def _all_years_period(self):
        """Диапазон дат, покрывающий всю историю тестов."""
        if os.path.exists(self.db_path):
            try:
                conn = sqlite3.connect(self.db_path)
                try:
                    row = conn.execute(
                        "SELECT MIN(test_date), MAX(test_date) FROM test_history "
                        "WHERE COALESCE(TRIM(test_date), '') <> ''"
                    ).fetchone()
                finally:
                    conn.close()
            except sqlite3.Error:
                row = None
            if row and row[0] and row[1]:
                try:
                    return (
                        datetime.strptime(str(row[0]), "%Y-%m-%d").date(),
                        datetime.strptime(str(row[1]), "%Y-%m-%d").date(),
                    )
                except (TypeError, ValueError):
                    pass
        return self._configured_period()

    def _apply_year_dates(self, year=None):
        """Подставляет даты выбранного учебного года в поля периода."""
        year = (year if year is not None else self.cb_year.get()).strip()
        if year and year != self.ALL_YEARS:
            try:
                start_s, end_s = settings_repo.academic_year_to_date_range(year)
                start = datetime.strptime(start_s, "%Y-%m-%d").date()
                end = datetime.strptime(end_s, "%Y-%m-%d").date()
            except (TypeError, ValueError):
                start, end = self._configured_period()
        else:
            start, end = self._all_years_period()

        try:
            self.date_from.set_date(start)
            self.date_to.set_date(end)
        except Exception:
            pass

    def _on_year_changed(self, _event=None):
        """Обновляет классы и даты при смене учебного года."""
        year = self.cb_year.get().strip()
        classes = self._classes_for_year(year)
        self.cb_class.configure(values=classes)
        if classes:
            scope.set_default_class(self.cb_class, classes)
        else:
            self.cb_class.set("")
        self._apply_year_dates(year)

    def _parse_period(self):
        """Читает и проверяет даты периода."""
        try:
            d_from = datetime.strptime(
                self.date_from.get().strip(), "%Y-%m-%d"
            ).date()
            d_to = datetime.strptime(
                self.date_to.get().strip(), "%Y-%m-%d"
            ).date()
        except (ValueError, AttributeError):
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return None
        if d_from > d_to:
            messagebox.showerror(
                "Ошибка", "Дата начала больше даты окончания"
            )
            return None
        return d_from, d_to

    def _format_period_label(self, year, d_from, d_to):
        """Подпись периода для заголовков отчёта."""
        parts = []
        if year and year != self.ALL_YEARS:
            parts.append(year)
        if d_from and d_to:
            parts.append(
                f"{d_from.strftime('%d.%m.%Y')}–{d_to.strftime('%d.%m.%Y')}"
            )
        return " • ".join(parts)

    def _load_pattern_data(
        self,
        sel_class,
        academic_year=None,
        date_from=None,
        date_to=None,
    ):
        try:
            records = list(test_history_repo.iter_records(
                self.db_path,
                klass=sel_class,
                academic_year=academic_year,
                date_from=date_from,
                date_to=date_to,
            ))
            if not records:
                return None, "Нет записей за выбранный период"

            student_data = {}
            task_time_pool = {}

            for rec in records:
                fio = f"{rec['lname']} {rec['fname']}"
                tasks = rec.get('tasks', {})
                if not isinstance(tasks, dict):
                    continue

                if fio not in student_data:
                    student_data[fio] = {
                        'task_attempts': {},
                        'task_times': {},
                    }

                for pos in [str(i) for i in range(1, 11)]:
                    td = tasks.get(pos)
                    if not isinstance(td, dict):
                        continue
                    is_solved = td.get('is_solved', 0)
                    time_str = td.get('time', '')
                    time_val = self._parse_task_time(time_str)

                    student_data[fio]['task_attempts'].setdefault(pos, []).append(
                        1 if is_solved == 1 else 0
                    )
                    if time_val is not None:
                        student_data[fio]['task_times'].setdefault(pos, []).append(
                            time_val
                        )
                        task_time_pool.setdefault(pos, []).append(time_val)

            class_avg_time = {}
            class_std_time = {}
            for pos, times in task_time_pool.items():
                arr = np.array(times)
                class_avg_time[pos] = float(np.mean(arr))
                class_std_time[pos] = float(np.std(arr)) if len(arr) > 1 else 0

            results = []
            for fio, sd in sorted(student_data.items()):
                issues = []

                pos_error_rates = {}
                for pos in [str(i) for i in range(1, 11)]:
                    attempts = sd['task_attempts'].get(pos, [])
                    times = sd['task_times'].get(pos, [])
                    pos_error_rates[pos] = 1 - (sum(attempts) / len(attempts)) if attempts else 0

                    if len(attempts) >= 2:
                        solved_count = sum(attempts)
                        total_count = len(attempts)
                        error_rate = 1 - solved_count / total_count
                        if error_rate >= 0.6 and solved_count <= 1:
                            issues.append({
                                'type': 'recurring_error',
                                'pos': pos,
                                'error_rate': error_rate,
                                'attempts': total_count,
                                'solved': solved_count,
                                'detail': (f"Задание {pos}: ошибка в "
                                           f"{error_rate * 100:.0f}% попыток "
                                           f"({solved_count}/{total_count} решено)")
                            })

                    if len(times) >= 2 and pos in class_avg_time:
                        avg_t = class_avg_time[pos]
                        std_t = class_std_time[pos]
                        for t in times:
                            if t <= 0.1:
                                issues.append({
                                    'type': 'too_fast',
                                    'pos': pos,
                                    'time': t,
                                    'detail': (f"Задание {pos}: подозрительно "
                                               f"быстро ({t:.1f} мин)")
                                })
                                break
                            if std_t > 0.3 and t > avg_t + 2 * std_t:
                                issues.append({
                                    'type': 'too_slow',
                                    'pos': pos,
                                    'time': t,
                                    'avg_time': avg_t,
                                    'detail': (f"Задание {pos}: слишком долго "
                                               f"({t:.1f} мин при среднем "
                                               f"{avg_t:.1f}±{std_t:.1f})")
                                })
                                break
                            if std_t > 0.3 and t < avg_t - 1.5 * std_t and t > 0.1:
                                issues.append({
                                    'type': 'too_fast',
                                    'pos': pos,
                                    'time': t,
                                    'avg_time': avg_t,
                                    'detail': (f"Задание {pos}: аномально быстро "
                                               f"({t:.1f} мин при среднем "
                                               f"{avg_t:.1f}±{std_t:.1f})")
                                })
                                break

                results.append({
                    'fio': fio,
                    'issues': issues,
                    'severity': self._calc_severity(issues),
                    'error_rates': pos_error_rates,
                })

            results.sort(key=lambda r: -r['severity'])

            return {
                'results': results,
                'total_students': len(student_data),
            }, None

        except sqlite3.Error as e:
            return None, f"Ошибка БД: {e}"
        except Exception as e:
            return None, f"Ошибка: {e}"

    def _parse_task_time(self, time_str):
        if not time_str:
            return None
        try:
            val = float(time_str.replace(",", "."))
            if val > 0:
                return val
        except (ValueError, TypeError):
            pass
        return None

    def _calc_severity(self, issues):
        score = 0
        for iss in issues:
            if iss['type'] == 'recurring_error':
                score += 3
            elif iss['type'] == 'too_fast':
                score += 1
            elif iss['type'] == 'too_slow':
                score += 2
        return score

    def _open_detailed_chart(self, chart_key, results, sel_class):
        titles = {
            'recurring_error': "Повторяющиеся ошибки по заданиям",
            'too_slow': "Аномально долгое решение",
            'too_fast': "Подозрительно быстрое решение",
        }
        colors_map = {
            'recurring_error': Theme.DANGER,
            'too_slow': Theme.PRIMARY,
            'too_fast': Theme.WARNING,
        }
        xlabels = {
            'recurring_error': "Количество заданий с повторяющимися ошибками",
            'too_slow': "Количество случаев (слишком долго)",
            'too_fast': "Количество случаев (слишком быстро)",
        }

        window = tk.Toplevel(self.parent)
        title = f"{titles[chart_key]} — {sel_class} класс"
        if self._period_label:
            title += f" • {self._period_label}"
        window.title(title)
        window.configure(bg=ui_style.PAGE_BG)
        window.transient(self.parent)
        window.grab_set()
        try:
            window.state("zoomed")
        except Exception:
            window.geometry("1200x700")

        with_issues = [r for r in results if r['issues']]
        names = [r['fio'] for r in with_issues]
        values = [sum(1 for i in r['issues'] if i['type'] == chart_key)
                  for r in with_issues]

        fig = Figure(figsize=(14, 9), dpi=120)
        fig.patch.set_facecolor(ui_style.SURFACE)
        ax = fig.add_subplot(111)
        ax.set_facecolor(ui_style.SURFACE)

        y_pos = range(len(names))
        bars = ax.barh(y_pos, values, color=colors_map[chart_key], alpha=0.9,
                       edgecolor='white', height=0.6)

        ax.set_yticks(y_pos)
        ax.set_yticklabels(names, fontsize=10)
        ax.invert_yaxis()
        ax.set_xlabel(xlabels[chart_key], fontsize=12, fontweight="bold",
                      color=ui_style.TEXT_SECONDARY)
        chart_title = f"{titles[chart_key]}\n{sel_class} класс"
        if self._period_label:
            chart_title += f"\n{self._period_label}"
        ax.set_title(chart_title, fontsize=16, fontweight="bold", pad=12,
                     color=ui_style.TEXT)

        if values:
            ax.set_xlim(0, max(max(values), 0.5) + 1)

        for bar, v in zip(bars, values):
            if v > 0:
                ax.text(v + 0.1, bar.get_y() + bar.get_height() / 2,
                        str(v), va='center', fontsize=10, fontweight='bold',
                        color=ui_style.TEXT)

        ax.tick_params(colors=ui_style.TEXT_SECONDARY)
        ax.grid(True, axis="x", color=ui_style.BORDER, linestyle="--", alpha=0.7)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(ui_style.BORDER)
        ax.spines["bottom"].set_color(ui_style.BORDER)

        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=window)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=10)

    def _make_mini_chart(self, parent_frame, chart_key, color, results, sel_class):
        with_issues = [r for r in results if r['issues']]
        names = [r['fio'] for r in with_issues]
        short_names = [n if len(n) <= 18 else n[:15] + "..." for n in names]
        values = [sum(1 for i in r['issues'] if i['type'] == chart_key)
                  for r in with_issues]

        fig = Figure(figsize=(4.2, 3), dpi=100)
        fig.patch.set_facecolor(ui_style.SURFACE)
        ax = fig.add_subplot(111)
        ax.set_facecolor(ui_style.SURFACE)

        y_pos = range(len(names))
        bars = ax.barh(y_pos, values, color=color, alpha=0.9,
                       edgecolor='white', height=0.6)

        ax.set_yticks(y_pos)
        ax.set_yticklabels(short_names, fontsize=6)
        ax.invert_yaxis()
        ax.tick_params(axis='x', labelsize=7, colors=ui_style.TEXT_SECONDARY)
        ax.tick_params(axis='y', colors=ui_style.TEXT_SECONDARY)

        if values:
            ax.set_xlim(0, max(max(values), 0.5) + 1)

        for bar, v in zip(bars, values):
            if v > 0:
                ax.text(v + 0.1, bar.get_y() + bar.get_height() / 2,
                        str(v), va='center', fontsize=7, fontweight='bold',
                        color=ui_style.TEXT)

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(ui_style.BORDER)
        ax.spines["bottom"].set_color(ui_style.BORDER)

        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=parent_frame)
        canvas.draw()

        canvas.mpl_connect(
            "button_press_event",
            lambda event, ck=chart_key, r=results, sc=sel_class:
                self._open_detailed_chart(ck, r, sc)
        )

        canvas.get_tk_widget().pack(fill="both", expand=True)
        return canvas

    def _draw_summary_chart(self, results, sel_class):
        for w in self.chart_summary_frame.winfo_children():
            w.destroy()

        with_issues = [r for r in results if r['issues']]
        if not with_issues:
            return

        charts_def = [
            ('recurring_error', "Повторяющиеся\nошибки", ui_style.DANGER),
            ('too_slow', "Слишком\nдолго", ui_style.PRIMARY),
            ('too_fast', "Слишком\nбыстро", ui_style.WARNING),
        ]

        top_text = "📊 Нажмите на график для детального просмотра"
        if self._period_label:
            top_text += f" • {self._period_label}"
        top_label = tk.Label(
            self.chart_summary_frame,
            text=top_text,
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=ui_style.SURFACE, fg=ui_style.MUTED
        )
        top_label.pack(pady=(8, 4))

        row = tk.Frame(self.chart_summary_frame, bg=ui_style.SURFACE)
        row.pack(fill=tk.X, padx=8, pady=(0, 8))

        for chart_key, title, color in charts_def:
            col = ui_style.card(row)
            col.pack(side="left", fill="both", expand=True, padx=3)

            lbl = tk.Label(col, text=title, font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                            bg=ui_style.SURFACE, fg=color, anchor="center")
            lbl.pack(pady=(6, 2))

            self._make_mini_chart(col, chart_key, color, results, sel_class)

    def _draw_student_chart(self, parent, error_rates, issues):
        fig = Figure(figsize=(10, 1.8), dpi=100)
        fig.patch.set_facecolor(ui_style.SURFACE)

        ax = fig.add_subplot(111)
        ax.set_facecolor(ui_style.SURFACE)

        pos_labels = [str(i) for i in range(1, 11)]
        rates = [error_rates.get(p, 0) * 100 for p in pos_labels]

        colors_bar = []
        for p in pos_labels:
            has_recurring = any(i['pos'] == p and i['type'] == 'recurring_error'
                                for i in issues)
            has_time = any(i['pos'] == p and i['type'] in ('too_fast', 'too_slow')
                           for i in issues)
            if has_recurring:
                colors_bar.append(ui_style.DANGER)
            elif has_time:
                colors_bar.append(ui_style.WARNING)
            elif error_rates.get(p, 0) >= 0.5:
                colors_bar.append(ui_style.WARNING)
            else:
                colors_bar.append(ui_style.BORDER)

        ax.bar(pos_labels, rates, color=colors_bar, alpha=0.9, edgecolor='white',
               linewidth=0.5)
        ax.axhline(y=60, color=ui_style.DANGER, linestyle='--', linewidth=0.8, alpha=0.6)
        ax.set_ylabel("% ошибок", fontsize=8, color=ui_style.TEXT_SECONDARY)
        ax.set_xlabel("Номер задания", fontsize=8, color=ui_style.TEXT_SECONDARY)
        ax.tick_params(axis='both', labelsize=8, colors=ui_style.TEXT_SECONDARY)
        ax.set_ylim(0, 105)
        ax.set_title("Ошибки по заданиям", fontsize=10, fontweight="bold",
                     pad=4, color=ui_style.TEXT)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(ui_style.BORDER)
        ax.spines["bottom"].set_color(ui_style.BORDER)

        fig.tight_layout(pad=1.5)
        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=5, pady=(0, 4))

    def _run_analysis(self):
        sel_class = self.cb_class.get().strip()
        if not sel_class:
            self.info_var.set("Нет классов для выбранного учебного года")
            return

        year = self.cb_year.get().strip()
        period = self._parse_period()
        if period is None:
            return
        d_from, d_to = period
        self._period_label = self._format_period_label(year, d_from, d_to)

        self.info_var.set("Анализирую...")
        self.btn_analyze.configure(state="disabled")

        for w in self.scroll_inner.winfo_children():
            w.destroy()
        for w in self.chart_summary_frame.winfo_children():
            w.destroy()

        self._canvas_outer.yview_moveto(0)
        self.parent.update_idletasks()

        data, err = self._load_pattern_data(
            sel_class,
            academic_year=None if year == self.ALL_YEARS else (year or None),
            date_from=d_from.isoformat(),
            date_to=d_to.isoformat(),
        )
        if err:
            self.info_var.set(err)
            tk.Label(self.scroll_inner, text=err,
                     font=(Theme.FONT_FAMILY_UI, 14), fg=ui_style.MUTED,
                     bg=ui_style.PAGE_BG
                     ).pack(pady=50)
            self.btn_analyze.configure(state="normal")
            return

        self._results = data['results']
        self._sel_class = sel_class
        results = self._results
        students_with_issues = [r for r in results if r['issues']]
        clean_count = data['total_students'] - len(students_with_issues)

        info = (
            f"Учеников: {data['total_students']}, "
            f"с паттернами: {len(students_with_issues)}, "
            f"без: {clean_count}"
        )
        if self._period_label:
            info += f" • {self._period_label}"
        self.info_var.set(info)

        self._draw_summary_chart(results, sel_class)

        header_text = f"Подробно по ученикам — {sel_class} класс"
        if self._period_label:
            header_text += f" • {self._period_label}"
        header = tk.Label(
            self.scroll_inner,
            text=header_text,
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg=ui_style.PAGE_BG, fg=ui_style.TEXT, anchor="w"
        )
        header.pack(fill="x", padx=10, pady=(10, 5))

        if not students_with_issues:
            tk.Label(
                self.scroll_inner,
                text="✓ Паттернов не выявлено. Все ученики решают стабильно.",
                font=(Theme.FONT_FAMILY_UI, 14),
                bg=ui_style.PAGE_BG, fg=ui_style.SUCCESS, pady=30
            ).pack()
            self.btn_analyze.configure(state="normal")
            return

        for res in students_with_issues:
            severity = res['severity']
            if severity >= 5:
                color = ui_style.DANGER
                level = "Высокий риск"
            elif severity >= 3:
                color = ui_style.WARNING
                level = "Средний риск"
            else:
                color = ui_style.PRIMARY
                level = "Низкий риск"

            card = ui_style.card(self.scroll_inner)
            card.pack(fill="x", padx=10, pady=6)

            header_bar = tk.Frame(card, bg=color, height=36)
            header_bar.pack(fill="x")
            header_bar.pack_propagate(False)

            tk.Label(
                header_bar,
                text=f"{res['fio']}  •  {level}  "
                     f"•  {len(res['issues'])} {self._plural(len(res['issues']), 'сигнал', 'сигнала', 'сигналов')}",
                font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                bg=color, fg="white"
            ).pack(side="left", padx=15, pady=5)

            chart_area = tk.Frame(card, bg=ui_style.SURFACE)
            chart_area.pack(fill="x", padx=10, pady=(8, 4))

            self._draw_student_chart(chart_area, res['error_rates'], res['issues'])

            text_area = tk.Frame(card, bg=ui_style.SURFACE)
            text_area.pack(fill="x", padx=15, pady=(0, 8))

            for iss in res['issues']:
                issue_color = {
                    'recurring_error': ui_style.DANGER,
                    'too_fast': ui_style.WARNING,
                    'too_slow': ui_style.PRIMARY,
                }.get(iss['type'], ui_style.TEXT_SECONDARY)

                if iss['type'] == 'recurring_error':
                    icon = "🔄 "
                elif iss['type'] == 'too_fast':
                    icon = "⚡ "
                else:
                    icon = "🐢 "

                row = tk.Frame(text_area, bg=ui_style.SURFACE)
                row.pack(fill="x", pady=1)

                tk.Label(
                    row,
                    text=icon + iss['detail'],
                    font=(Theme.FONT_FAMILY_UI, 10),
                    bg=ui_style.SURFACE, fg=issue_color, anchor="w", wraplength=900
                ).pack(side="left")

        self.btn_analyze.configure(state="normal")

    @staticmethod
    def _plural(n, one, few, many):
        n = abs(n) % 100
        n1 = n % 10
        if 10 < n < 20:
            return many
        if n1 == 1:
            return one
        if 2 <= n1 <= 4:
            return few
        return many
