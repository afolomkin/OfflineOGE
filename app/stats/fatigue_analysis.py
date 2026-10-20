"""Анализ утомляемости: динамика времени выполнения и ошибок за период."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core import test_history_repo
from app.core.data_manager import read_students_from_db

from datetime import datetime, timedelta


class FatigueAnalysisPanel:
    """Показывает график изменения времени выполнения теста и количества
    ошибок по каждому ученику класса за выбранный период."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self._student_vars = {}
        self._all_students = []
        self._create_widgets()

    def _create_widgets(self):
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(fill=tk.X, padx=10, pady=(10, 0))

        ttk.Label(filter_frame, text="Класс:").pack(side="left", padx=(0, 5))
        self.cb_class = ttk.Combobox(
            filter_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None), width=14,
            state="readonly", font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.cb_class.pack(side="left", padx=5)
        classes = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        if classes:
            self.cb_class.set(classes[0])

        ttk.Label(filter_frame, text="От:").pack(side="left", padx=(10, 2))
        today = datetime.now()
        default_from = (today - timedelta(days=30))
        self.date_from = DateEntry(
            filter_frame, width=12,
            background="#4a90e2", foreground="white",
            borderwidth=2, date_pattern="yyyy-mm-dd"
        )
        self.date_from.set_date(default_from.date())
        self.date_from.pack(side="left", padx=2)

        ttk.Label(filter_frame, text="До:").pack(side="left", padx=(5, 2))
        self.date_to = DateEntry(
            filter_frame, width=12,
            background="#4a90e2", foreground="white",
            borderwidth=2, date_pattern="yyyy-mm-dd"
        )
        self.date_to.set_date(today.date())
        self.date_to.pack(side="left", padx=2)

        self.btn_build = ttk.Button(
            filter_frame, text="Построить", command=self._build_chart
        )
        self.btn_build.pack(side="left", padx=10)

        self.info_var = tk.StringVar(value="")
        ttk.Label(
            filter_frame, textvariable=self.info_var,
            font=(Theme.FONT_FAMILY_UI, 10)
        ).pack(side="left", padx=10)

        student_frame = ttk.LabelFrame(self.parent, text="Ученики", padding=4)
        student_frame.pack(fill=tk.X, padx=10, pady=(5, 0))

        btn_row = ttk.Frame(student_frame)
        btn_row.pack(fill=tk.X, pady=(0, 4))

        self.btn_select_all = ttk.Button(
            btn_row, text="Выбрать всех",
            command=self._select_all_students
        )
        self.btn_select_all.pack(side="left", padx=2)

        self.btn_clear_all = ttk.Button(
            btn_row, text="Сбросить",
            command=self._clear_all_students
        )
        self.btn_clear_all.pack(side="left", padx=2)

        canvas = tk.Canvas(student_frame, bg="white", highlightthickness=0, height=80)
        scrollbar = ttk.Scrollbar(student_frame, orient="horizontal", command=canvas.xview)
        self.student_check_frame = tk.Frame(canvas, bg="white")

        self.student_check_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=self.student_check_frame, anchor="nw")
        canvas.configure(xscrollcommand=scrollbar.set)

        canvas.pack(side="top", fill="x", expand=True)
        scrollbar.pack(side="bottom", fill="x")

        def _on_mousewheel(event):
            canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind("<MouseWheel>", _on_mousewheel)
        self.student_check_frame.bind("<MouseWheel>", _on_mousewheel)

        self._student_canvas = canvas
        self._student_scroll = scrollbar

        self.cb_class.bind("<<ComboboxSelected>>", self._on_class_change)

        self.chart_frame = ttk.Frame(self.parent)
        self.chart_frame.pack(fill=BOTH, expand=True, padx=10, pady=5)

        self._load_students_for_class()

    def _load_students_for_class(self):
        sel_class = self.cb_class.get().strip()
        for w in self.student_check_frame.winfo_children():
            w.destroy()
        self._student_vars.clear()
        self._all_students = []

        if not sel_class:
            return

        students = read_students_from_db(
            self.db_path,
            academic_year=_state.current_academic_year or None,
        )
        class_students = [s for s in students if s["klass"] == sel_class]
        class_students.sort(key=lambda s: (s["lname"], s["fname"]))

        for s in class_students:
            fio = f"{s['lname']} {s['fname']}"
            if fio in self._student_vars:
                continue
            self._all_students.append(fio)
            var = tk.BooleanVar(value=True)
            self._student_vars[fio] = var
            cb = ttk.Checkbutton(
                self.student_check_frame, text=fio, variable=var
            )
            cb.pack(side="left", padx=4, pady=2)

    def _on_class_change(self, event=None):
        self._load_students_for_class()

    def _select_all_students(self):
        for var in self._student_vars.values():
            var.set(True)

    def _clear_all_students(self):
        for var in self._student_vars.values():
            var.set(False)

    def _get_selected_students(self):
        return [fio for fio, var in self._student_vars.items() if var.get()]

    def _load_data(self, sel_class, date_from, date_to, selected_students):
        try:
            records = list(test_history_repo.iter_records(
                self.db_path, klass=sel_class,
                date_from=date_from, date_to=date_to
            ))
            if not records:
                return None, "Нет записей за выбранный период"

            student_records = {}
            for rec in records:
                fio = f"{rec['lname']} {rec['fname']}"
                if fio not in selected_students:
                    continue
                date_str = rec['test_date']
                try:
                    dt = datetime.strptime(date_str, "%Y-%m-%d")
                except (ValueError, TypeError):
                    continue

                duration_str = rec.get('duration', '')
                dur_minutes = self._parse_duration(duration_str)
                total_score = int(rec.get('total_score', 0))
                errors = 10 - total_score

                student_records.setdefault(fio, []).append({
                    'date': dt,
                    'duration': dur_minutes,
                    'errors': errors,
                    'grade': int(rec.get('grade', 0)),
                })

            if not student_records:
                return None, "Нет данных после фильтрации"

            for fio in list(student_records.keys()):
                student_records[fio].sort(key=lambda r: r['date'])
                if len(student_records[fio]) < 2:
                    del student_records[fio]

            if not student_records:
                return None, ("У каждого ученика меньше 2 тестов — "
                              "недостаточно данных для анализа динамики")

            return student_records, None

        except sqlite3.Error as e:
            return None, f"Ошибка БД: {e}"
        except Exception as e:
            return None, f"Ошибка: {e}"

    def _parse_duration(self, duration_str):
        if not duration_str:
            return None
        parts = duration_str.split(":")
        try:
            if len(parts) == 2:
                return int(parts[0]) + int(parts[1]) / 60
        except (ValueError, TypeError):
            pass
        return None

    def _build_chart(self):
        sel_class = self.cb_class.get().strip()
        if not sel_class:
            return
        date_from = self.date_from.get_date().strftime("%Y-%m-%d")
        date_to = self.date_to.get_date().strftime("%Y-%m-%d")
        selected = self._get_selected_students()
        if not selected:
            self.info_var.set("Не выбрано ни одного ученика")
            return

        for w in self.chart_frame.winfo_children():
            w.destroy()

        data, err = self._load_data(sel_class, date_from, date_to, selected)
        if err:
            self.info_var.set(err)
            tk.Label(self.chart_frame, text=err,
                     font=(Theme.FONT_FAMILY_UI, 14), fg="#666", bg="white"
                     ).pack(pady=50)
            return

        n_students = len(data)
        self.info_var.set(
            f"Учеников: {n_students} | "
            f"Период: {date_from} — {date_to}"
        )

        fig = Figure(figsize=(14, 8), dpi=100)
        fig.patch.set_facecolor("white")

        ax1 = fig.add_subplot(111)
        ax2 = ax1.twinx()

        colors = plt.cm.tab20(np.linspace(0, 1, max(n_students, 1)))
        for idx, (fio, recs) in enumerate(sorted(data.items())):
            dates = [r['date'] for r in recs]
            durations = [r['duration'] for r in recs]
            errors = [r['errors'] for r in recs]
            color = colors[idx % len(colors)]

            valid_dur = [(d, v) for d, v in zip(dates, durations) if v is not None]
            if valid_dur:
                d_dur, v_dur = zip(*valid_dur)
                ax1.plot(d_dur, v_dur, 'o-', color=color,
                         markersize=5, linewidth=1.5, alpha=0.8)
                ax1.annotate(
                    fio, xy=(d_dur[-1], v_dur[-1]),
                    xytext=(5, 0), textcoords="offset points",
                    fontsize=7, fontweight="bold", color=color,
                    va="center"
                )

            ax2.plot(dates, errors, 's--', color=color,
                     markersize=4, linewidth=1, alpha=0.5)

        ax1.set_xlabel("Дата", fontsize=12, fontweight="bold")
        ax1.set_ylabel("Время выполнения (мин)", fontsize=12,
                       fontweight="bold", color=Theme.PRIMARY)
        ax2.set_ylabel("Количество ошибок", fontsize=12,
                       fontweight="bold", color="#E74C3C")

        ax1.tick_params(axis='y', labelcolor=Theme.PRIMARY)
        ax2.tick_params(axis='y', labelcolor="#E74C3C")

        ax1.set_title(
            f"Анализ утомляемости — {sel_class} класс\n"
            f"{date_from} — {date_to}",
            fontsize=14, fontweight="bold", pad=12
        )

        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)
