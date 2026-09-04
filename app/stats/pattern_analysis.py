"""Анализ повторяющихся ошибок и аномалий времени по заданиям с графикой."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core import test_history_repo

from datetime import datetime, timedelta


class PatternAnalysisPanel:
    """Выявляет у учеников повторяющиеся ошибки в одних и тех же заданиях,
    а также аномалии времени (слишком быстро — угадывание, слишком медленно —
    затруднения). Результат — сводный график и карточки."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self._results = None
        self._sel_class = ""
        self._create_widgets()

    def _create_widgets(self):
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(fill=tk.X, padx=10, pady=10)

        ttk.Label(filter_frame, text="Класс:").pack(side="left", padx=(0, 5))
        self.cb_class = ttk.Combobox(
            filter_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None), width=14,
            state="readonly", font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.cb_class.pack(side="left", padx=5)
        classes = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        if classes:
            self.cb_class.set(classes[0])

        self.btn_analyze = ttk.Button(
            filter_frame, text="Анализировать", command=self._run_analysis
        )
        self.btn_analyze.pack(side="left", padx=10)

        self.info_var = tk.StringVar(value="")
        ttk.Label(
            filter_frame, textvariable=self.info_var,
            font=(Theme.FONT_FAMILY_UI, 10)
        ).pack(side="left", padx=10)

        outer = ttk.Frame(self.parent)
        outer.pack(fill=BOTH, expand=True, padx=10, pady=5)

        self.chart_summary_frame = ttk.Frame(outer)
        self.chart_summary_frame.pack(fill=tk.X, pady=(0, 5))

        canvas_outer = tk.Canvas(outer, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical",
                                  command=canvas_outer.yview)
        self.scroll_inner = tk.Frame(canvas_outer, bg="white")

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

    def _load_pattern_data(self, sel_class):
        try:
            records = list(test_history_repo.iter_records(
                self.db_path, klass=sel_class
            ))
            if not records:
                return None, "Нет записей тестов для этого класса"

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
        window.title(f"{titles[chart_key]} — {sel_class} класс")
        window.configure(bg="white")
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
        fig.patch.set_facecolor("white")
        ax = fig.add_subplot(111)

        y_pos = range(len(names))
        bars = ax.barh(y_pos, values, color=colors_map[chart_key], alpha=0.8,
                       edgecolor='white', height=0.6)

        ax.set_yticks(y_pos)
        ax.set_yticklabels(names, fontsize=10)
        ax.invert_yaxis()
        ax.set_xlabel(xlabels[chart_key], fontsize=12, fontweight="bold")
        ax.set_title(f"{titles[chart_key]}\n{sel_class} класс",
                     fontsize=16, fontweight="bold", pad=12)

        if values:
            ax.set_xlim(0, max(max(values), 0.5) + 1)

        for bar, v in zip(bars, values):
            if v > 0:
                ax.text(v + 0.1, bar.get_y() + bar.get_height() / 2,
                        str(v), va='center', fontsize=10, fontweight='bold',
                        color=Theme.TEXT_PRIMARY)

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
        fig.patch.set_facecolor("white")
        ax = fig.add_subplot(111)

        y_pos = range(len(names))
        bars = ax.barh(y_pos, values, color=color, alpha=0.8,
                       edgecolor='white', height=0.6)

        ax.set_yticks(y_pos)
        ax.set_yticklabels(short_names, fontsize=6)
        ax.invert_yaxis()
        ax.tick_params(axis='x', labelsize=7)

        if values:
            ax.set_xlim(0, max(max(values), 0.5) + 1)

        for bar, v in zip(bars, values):
            if v > 0:
                ax.text(v + 0.1, bar.get_y() + bar.get_height() / 2,
                        str(v), va='center', fontsize=7, fontweight='bold')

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
            ('recurring_error', "Повторяющиеся\nошибки", Theme.DANGER),
            ('too_slow', "Слишком\nдолго", Theme.PRIMARY),
            ('too_fast', "Слишком\nбыстро", Theme.WARNING),
        ]

        top_label = ttk.Label(
            self.chart_summary_frame,
            text="📊 Нажмите на график для детального просмотра",
            font=(Theme.FONT_FAMILY_UI, 10),
            background="white", foreground=Theme.TEXT_TERTIARY
        )
        top_label.pack(pady=(0, 4))

        row = ttk.Frame(self.chart_summary_frame)
        row.pack(fill=tk.X)

        for chart_key, title, color in charts_def:
            col = ttk.Frame(row)
            col.pack(side="left", fill="both", expand=True, padx=3)

            lbl = ttk.Label(col, text=title, font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                            background="white", foreground=color, anchor="center")
            lbl.pack(pady=(0, 2))

            self._make_mini_chart(col, chart_key, color, results, sel_class)

    def _draw_student_chart(self, parent, error_rates, issues):
        fig = Figure(figsize=(10, 1.8), dpi=100)
        fig.patch.set_facecolor("white")

        ax = fig.add_subplot(111)

        pos_labels = [str(i) for i in range(1, 11)]
        rates = [error_rates.get(p, 0) * 100 for p in pos_labels]

        colors_bar = []
        for p in pos_labels:
            has_recurring = any(i['pos'] == p and i['type'] == 'recurring_error'
                                for i in issues)
            has_time = any(i['pos'] == p and i['type'] in ('too_fast', 'too_slow')
                           for i in issues)
            if has_recurring:
                colors_bar.append(Theme.DANGER)
            elif has_time:
                colors_bar.append(Theme.WARNING)
            elif error_rates.get(p, 0) >= 0.5:
                colors_bar.append("#e67e22")
            else:
                colors_bar.append("#bdc3c7")

        ax.bar(pos_labels, rates, color=colors_bar, alpha=0.85, edgecolor='white',
               linewidth=0.5)
        ax.axhline(y=60, color=Theme.DANGER, linestyle='--', linewidth=0.8, alpha=0.6)
        ax.set_ylabel("% ошибок", fontsize=8)
        ax.set_xlabel("Номер задания", fontsize=8)
        ax.tick_params(axis='both', labelsize=8)
        ax.set_ylim(0, 105)
        ax.set_title("Ошибки по заданиям", fontsize=10, fontweight="bold", pad=4)

        fig.tight_layout(pad=1.5)
        canvas = FigureCanvasTkAgg(fig, master=parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=5, pady=(0, 4))

    def _run_analysis(self):
        sel_class = self.cb_class.get().strip()
        if not sel_class:
            return

        self.info_var.set("Анализирую...")
        self.btn_analyze.configure(state="disabled")

        for w in self.scroll_inner.winfo_children():
            w.destroy()

        self._canvas_outer.yview_moveto(0)
        self.parent.update_idletasks()

        data, err = self._load_pattern_data(sel_class)
        if err:
            self.info_var.set(err)
            tk.Label(self.scroll_inner, text=err,
                     font=(Theme.FONT_FAMILY_UI, 14), fg="#666", bg="white"
                     ).pack(pady=50)
            self.btn_analyze.configure(state="normal")
            return

        self._results = data['results']
        self._sel_class = sel_class
        results = self._results
        students_with_issues = [r for r in results if r['issues']]
        clean_count = data['total_students'] - len(students_with_issues)

        self.info_var.set(
            f"Учеников: {data['total_students']}, "
            f"с паттернами: {len(students_with_issues)}, "
            f"без: {clean_count}"
        )

        self._draw_summary_chart(results, sel_class)

        header = tk.Label(
            self.scroll_inner,
            text=f"Подробно по ученикам — {sel_class} класс",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg="white", fg=Theme.TEXT_PRIMARY, anchor="w"
        )
        header.pack(fill="x", padx=10, pady=(10, 5))

        if not students_with_issues:
            tk.Label(
                self.scroll_inner,
                text="✓ Паттернов не выявлено. Все ученики решают стабильно.",
                font=(Theme.FONT_FAMILY_UI, 14),
                bg="white", fg=Theme.SUCCESS, pady=30
            ).pack()
            self.btn_analyze.configure(state="normal")
            return

        for res in students_with_issues:
            severity = res['severity']
            if severity >= 5:
                color = Theme.DANGER
                level = "Высокий риск"
            elif severity >= 3:
                color = Theme.WARNING
                level = "Средний риск"
            else:
                color = Theme.PRIMARY
                level = "Низкий риск"

            card = tk.Frame(self.scroll_inner, bg="white", bd=1, relief="solid",
                            highlightbackground=Theme.BORDER, highlightthickness=1)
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

            chart_area = tk.Frame(card, bg="white")
            chart_area.pack(fill="x", padx=10, pady=(8, 4))

            self._draw_student_chart(chart_area, res['error_rates'], res['issues'])

            text_area = tk.Frame(card, bg="white")
            text_area.pack(fill="x", padx=15, pady=(0, 8))

            for iss in res['issues']:
                issue_color = {
                    'recurring_error': Theme.DANGER,
                    'too_fast': Theme.WARNING,
                    'too_slow': Theme.PRIMARY,
                }.get(iss['type'], Theme.TEXT_SECONDARY)

                if iss['type'] == 'recurring_error':
                    icon = "🔄 "
                elif iss['type'] == 'too_fast':
                    icon = "⚡ "
                else:
                    icon = "🐢 "

                row = tk.Frame(text_area, bg="white")
                row.pack(fill="x", pady=1)

                tk.Label(
                    row,
                    text=icon + iss['detail'],
                    font=(Theme.FONT_FAMILY_UI, 10),
                    bg="white", fg=issue_color, anchor="w", wraplength=900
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
