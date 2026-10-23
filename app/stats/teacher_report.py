"""Анимированная тепловая карта прогресса навыков класса понедельно."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.ui import icons as ui_icons
from app.stats import ui_style, scope
from app.core.utils import Utils
from app.core import test_history_repo
from app.skills.task_list import TaskListWindow


class ClassProgressPanel:
    """Понедельная анимация сформированности навыков класса (учителю)."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")

        self.fig = None
        self.ax = None
        self.canvas = None
        self.im = None
        self.cbar = None

        self._weekly_data = None
        self._current_week = 0
        self._playing = False
        self._anim_id = None
        self._speed = 250
        self._updating_slider = False

        self._create_widgets()

    def _create_widgets(self):
        ui_style.page_header(
            self.parent,
            ui_icons.report,
            "Прогресс класса",
            "Понедельная динамика сформированности навыков",
            badge_color=ui_style.SUCCESS_SOFT,
            icon_color=ui_style.SUCCESS,
        )

        filter_frame = ui_style.toolbar(self.parent)

        ui_style.field_label(filter_frame, "Класс:").pack(side="left", padx=(0, 5))
        self.cb_class = ttk.Combobox(
            filter_frame, values=_state.utils.load_class_list(academic_year=_state.current_academic_year or None), width=14,
            state="readonly", font=(Theme.FONT_FAMILY_UI, 11)
        )
        self.cb_class.pack(side="left", padx=(0, 10))
        classes = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        scope.set_default_class(self.cb_class, classes)

        self.btn_build = ui_style.primary_button(
            filter_frame, "Построить", self._build_data, compact=True
        )
        self.btn_build.pack(side="left", padx=(0, 12))

        self.info_var = tk.StringVar(value="")
        tk.Label(
            filter_frame,
            textvariable=self.info_var,
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
        ).pack(side="left", padx=10)

        bottom_frame = ui_style.card(self.parent)
        bottom_frame.pack(side="bottom", fill=tk.X, padx=12, pady=(0, 12))

        ctrl_frame = tk.Frame(bottom_frame, bg=ui_style.SURFACE)
        ctrl_frame.pack(fill=tk.X, padx=12, pady=9)

        self.btn_play = ui_style.secondary_button(
            ctrl_frame, "▶ Воспроизвести", self._toggle_play, compact=True
        )
        self.btn_play.configure(state="disabled")
        self.btn_play.pack(side="left", padx=(0, 5))

        self.btn_reset = ui_style.secondary_button(
            ctrl_frame, "◀ К началу", self._go_to_start, compact=True
        )
        self.btn_reset.configure(state="disabled")
        self.btn_reset.pack(side="left", padx=5)

        ui_style.field_label(ctrl_frame, "Неделя:", bold=False).pack(
            side="left", padx=(20, 5)
        )
        self.week_var = tk.StringVar(value="—")
        tk.Label(
            ctrl_frame,
            textvariable=self.week_var,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            width=24,
            bg=ui_style.SURFACE,
            fg=ui_style.TEXT,
        ).pack(side="left", padx=5)

        ui_style.field_label(ctrl_frame, "Скорость:", bold=False).pack(
            side="left", padx=(20, 5)
        )
        self.speed_var = tk.StringVar(value="0.25 сек")
        self.speed_combo = ttk.Combobox(
            ctrl_frame, textvariable=self.speed_var,
            values=["0.25 сек", "0.5 сек", "1 сек", "2 сек"], state="readonly", width=10
        )
        self.speed_combo.pack(side="left", padx=5)
        self.speed_combo.bind("<<ComboboxSelected>>", self._on_speed_change)

        self.week_slider = ttk.Scale(
            ctrl_frame, from_=0, to=0, orient="horizontal",
            command=self._on_slider, state="disabled"
        )
        self.week_slider.pack(side="left", fill="x", expand=True, padx=(20, 5))

        self.stats_var = tk.StringVar(value="")
        tk.Label(
            ctrl_frame,
            textvariable=self.stats_var,
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
        ).pack(side="left", padx=5)

        self.detail_var = tk.StringVar(value="")
        detail_frame = tk.Frame(bottom_frame, bg=ui_style.SURFACE)
        detail_frame.pack(fill=tk.X, padx=12, pady=(0, 8))
        tk.Label(
            detail_frame,
            textvariable=self.detail_var,
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=ui_style.SURFACE,
            fg=ui_style.PRIMARY,
        ).pack(side="left", padx=5)

        chart_card = ui_style.card(self.parent)
        chart_card.pack(fill=BOTH, expand=True, padx=12, pady=(0, 8))

        self.chart_frame = tk.Frame(chart_card, bg=ui_style.SURFACE)
        self.chart_frame.pack(fill=BOTH, expand=True, padx=8, pady=8)

    @staticmethod
    def _admin_date_range():
        """Вернуть период из «Администратор → Настройки → Даты»."""
        return scope.admin_period_iso()

    def _load_weekly_data(self, selected_class):
        """Загрузить test_history и восстановить понедельную динамику навыков."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute("SELECT COUNT(*) FROM skills")
            if cursor.fetchone()[0] == 0:
                conn.close()
                return None, "Нет навыков в базе"

            cursor.execute("SELECT skill_id, skill_name, priority FROM skills")
            all_skills_rows = [
                (str(r[0]), r[1], r[2]) for r in cursor.fetchall()
            ]
            prio_order = {"высокий": 0, "высок": 0, "средний": 1, "сред": 1, "низкий": 2, "низк": 2}
            all_skills_rows.sort(key=lambda x: (prio_order.get(x[2].strip().lower(), 99), x[0]))
            all_skills = {row[0]: row[1] for row in all_skills_rows}

            cursor.execute("SELECT task_id, skill_id FROM task_skills")
            task_skills_map = {}
            for task_id, skill_id in cursor.fetchall():
                task_skills_map.setdefault(task_id, []).append(str(skill_id))
            conn.close()

            date_from, date_to = self._admin_date_range()
            records = list(test_history_repo.iter_records(
                self.db_path,
                klass=selected_class,
                date_from=date_from,
                date_to=date_to,
            ))
            if not records:
                return None, "Нет записей тестов для этого класса за выбранный период"

            student_progression = {}

            for rec in records:
                fio = f"{rec['lname']} {rec['fname']}"
                date_str = rec['test_date']
                try:
                    dt = datetime.strptime(date_str, "%Y-%m-%d")
                except (ValueError, TypeError):
                    continue
                iso = dt.isocalendar()
                week_key = (iso[0], iso[1])

                tasks = rec.get('tasks', {})
                if not isinstance(tasks, dict):
                    continue

                if fio not in student_progression:
                    student_progression[fio] = {
                        'skills': {},
                        'timeline': []
                    }

                sp = student_progression[fio]
                for tn_str in [str(i) for i in range(1, 11)]:
                    td = tasks.get(tn_str)
                    if not isinstance(td, dict):
                        continue
                    if td.get('is_solved', 0) != 1:
                        continue
                    image = td.get('image', '')
                    theory_used = td.get('theory_used', 0)
                    task_id = f"{tn_str}/{image}"
                    delta = 0.15 if theory_used else 0.2
                    for sk_id in task_skills_map.get(task_id, []):
                        curr = float(sp['skills'].get(sk_id, 0.0))
                        sp['skills'][sk_id] = round(min(1.0, curr + delta), 2)

                sp['timeline'].append((week_key, dict(sp['skills'])))

            if not student_progression:
                return None, "Нет данных о навыках учеников"

            all_weeks_set = set()
            for sp in student_progression.values():
                for w, _ in sp['timeline']:
                    all_weeks_set.add(w)
            all_weeks = sorted(all_weeks_set)
            if not all_weeks:
                return None, "Нет временных меток"

            students_sorted = sorted(student_progression.keys())
            skill_ids_sorted = list(all_skills.keys())

            weekly_matrices = []
            for _ in all_weeks:
                matrix = np.full((len(students_sorted), len(skill_ids_sorted)), np.nan)
                weekly_matrices.append(matrix)

            for week_idx, week in enumerate(all_weeks):
                for i, fio in enumerate(students_sorted):
                    sp = student_progression[fio]
                    latest = {}
                    for w, state in sp['timeline']:
                        if w <= week:
                            latest = state
                        else:
                            break
                    for j, sk_id in enumerate(skill_ids_sorted):
                        if sk_id in latest:
                            weekly_matrices[week_idx][i, j] = latest[sk_id]

            skill_ids_filtered = []
            skill_names_filtered = []
            for col_idx, sk_id in enumerate(skill_ids_sorted):
                col_all = weekly_matrices[0][:, col_idx].copy()
                for m in weekly_matrices[1:]:
                    col_all = np.column_stack((col_all, m[:, col_idx]))
                col_all_2d = col_all.reshape(len(students_sorted), -1)
                flat = col_all_2d.ravel()
                flat = flat[~np.isnan(flat)]
                if len(flat) == 0:
                    continue
                if flat.max() - flat.min() < 0.001:
                    continue
                if np.all(flat < 0.001):
                    continue
                skill_ids_filtered.append(sk_id)
                skill_names_filtered.append(all_skills[sk_id])

            if not skill_ids_filtered:
                return None, "Нет изменяющихся навыков"

            filtered_matrices = []
            for m in weekly_matrices:
                orig_cols = {sid: idx for idx, sid in enumerate(skill_ids_sorted)}
                new_cols = [orig_cols[sid] for sid in skill_ids_filtered]
                filtered_matrices.append(m[:, new_cols])

            students_per_week = []
            improved_counts = []
            for week_idx, week in enumerate(all_weeks):
                m = filtered_matrices[week_idx]
                n_with = np.sum(np.any(~np.isnan(m), axis=1))
                students_per_week.append(int(n_with))
                if week_idx > 0:
                    prev = np.nan_to_num(filtered_matrices[week_idx - 1], 0)
                    cur = np.nan_to_num(m, 0)
                    imp = int(np.sum((cur - prev) > 0.001))
                else:
                    imp = 0
                improved_counts.append(imp)

            week_labels = []
            for year, week_num in all_weeks:
                monday = datetime.fromisocalendar(year, week_num, 1)
                sunday = datetime.fromisocalendar(year, week_num, 7)
                week_labels.append(
                    f"{monday.strftime('%d.%m')}–{sunday.strftime('%d.%m')}"
                )

            return {
                'matrices': filtered_matrices,
                'students': students_sorted,
                'skill_count': len(skill_ids_filtered),
                'skill_ids': skill_ids_filtered,
                'skill_names': skill_names_filtered,
                'week_labels': week_labels,
                'students_per_week': students_per_week,
                'improved_counts': improved_counts,
            }, None

        except sqlite3.Error as e:
            return None, f"Ошибка БД: {e}"
        except Exception as e:
            return None, f"Ошибка: {e}"

    def _build_data(self):
        sel_class = self.cb_class.get().strip()
        if not sel_class:
            return

        self._stop_anim()
        for w in self.chart_frame.winfo_children():
            w.destroy()

        data, err = self._load_weekly_data(sel_class)
        if err:
            self.info_var.set(err)
            tk.Label(self.chart_frame, text=err,
                     font=(Theme.FONT_FAMILY_UI, 14), fg=ui_style.MUTED,
                     bg=ui_style.SURFACE
                     ).pack(pady=50)
            self._disable_controls()
            return

        self._weekly_data = data
        self._current_week = 0
        matrices = data['matrices']
        n_weeks = len(matrices)

        self.info_var.set(
            f"Недель: {n_weeks}, учеников: {len(data['students'])}, "
            f"навыков: {data['skill_count']}"
        )

        n_students = len(data['students'])
        fig_h = max(4, n_students * 0.4)

        self.fig = Figure(figsize=(12, fig_h), dpi=100)
        self.fig.patch.set_facecolor(ui_style.SURFACE)
        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor(ui_style.SURFACE)

        cmap = plt.cm.RdYlGn.copy()
        cmap.set_bad(ui_style.SURFACE_ALT)

        first = matrices[0]
        self.im = self.ax.imshow(
            first, aspect="auto", cmap=cmap,
            vmin=0, vmax=1, interpolation="nearest"
        )

        self._avg_labels = []
        avg_x = data['skill_count'] + 0.3
        for i in range(n_students):
            ann = self.ax.text(
                avg_x, i, "",
                ha="left", va="center",
                fontsize=8, fontweight="bold",
                color=ui_style.TEXT
            )
            self._avg_labels.append(ann)
        self.ax.set_xlim(-0.5, data['skill_count'] + 1.5)

        self.ax.set_yticks(range(n_students))
        self.ax.set_yticklabels(data['students'], fontsize=9)
        self.ax.tick_params(colors=ui_style.TEXT_SECONDARY)
        for spine in self.ax.spines.values():
            spine.set_color(ui_style.BORDER)

        title_ax = (
            f"Прогресс класса {sel_class}\n"
            f"Неделя 1/{n_weeks}: {data['week_labels'][0]}"
        )
        self.ax.set_title(title_ax, fontsize=13, fontweight="bold", pad=12,
                          color=ui_style.TEXT)

        self.cbar = self.fig.colorbar(self.im, ax=self.ax, shrink=0.7, pad=0.02)
        self.cbar.set_label("Сформированность навыка", fontsize=9,
                            color=ui_style.TEXT_SECONDARY)
        self.cbar.ax.tick_params(colors=ui_style.TEXT_SECONDARY)
        self.cbar.outline.set_edgecolor(ui_style.BORDER)

        self.fig.tight_layout()

        self.canvas = FigureCanvasTkAgg(self.fig, master=self.chart_frame)
        self.canvas.draw()
        self.canvas.mpl_connect("button_press_event", self._on_heatmap_click)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.get_tk_widget().bind(
            "<Double-Button-1>", self._on_heatmap_dblclick
        )

        self._enable_controls()
        self.week_slider.configure(to=n_weeks - 1)
        self._updating_slider = True
        self.week_slider.set(0)
        self._updating_slider = False
        self._update_week_display(0)

    def _update_week_display(self, week_idx):
        d = self._weekly_data
        n = len(d['matrices'])
        idx = max(0, min(week_idx, n - 1))

        self.week_var.set(
            f"{idx + 1}/{n}  ({d['week_labels'][idx]})"
        )
        self.stats_var.set(
            f"Учеников: {d['students_per_week'][idx]} | "
            f"Улучшений: {d['improved_counts'][idx]}"
        )

        self.im.set_array(d['matrices'][idx])
        mat = d['matrices'][idx]
        for i, ann in enumerate(self._avg_labels):
            row = mat[i]
            avg = np.nanmean(row)
            ann.set_text(f"{avg * 100:.0f}%" if not np.isnan(avg) else "—")

        title_text = (
            f"Прогресс класса {self.cb_class.get().strip()}\n"
            f"Неделя {idx + 1}/{n}: {d['week_labels'][idx]}"
        )
        self.ax.set_title(title_text, fontsize=13, fontweight="bold", pad=12,
                          color=ui_style.TEXT)

        self.canvas.draw_idle()
        self._current_week = idx

        if int(self.week_slider.get()) != idx:
            self._updating_slider = True
            self.week_slider.set(idx)
            self._updating_slider = False

    def _animate_step(self):
        if not self._playing:
            return
        n = len(self._weekly_data['matrices'])
        nxt = self._current_week + 1
        if nxt >= n:
            self._playing = False
            self.btn_play.configure(text="▶ Воспроизвести")
            self.btn_play.configure(state="normal")
            return
        self._update_week_display(nxt)
        self._anim_id = self.canvas.get_tk_widget().after(self._speed, self._animate_step)

    def _toggle_play(self):
        if self._weekly_data is None:
            return
        if self._playing:
            self._stop_anim()
            self.btn_play.configure(text="▶ Воспроизвести")
        else:
            self._playing = True
            self.btn_play.configure(text="⏸ Пауза")
            n = len(self._weekly_data['matrices'])
            if self._current_week >= n - 1:
                self._update_week_display(0)
            self._animate_step()

    def _stop_anim(self):
        self._playing = False
        if self._anim_id:
            try:
                self.canvas.get_tk_widget().after_cancel(self._anim_id)
            except Exception:
                pass
            self._anim_id = None

    def _go_to_start(self):
        self._stop_anim()
        if self._weekly_data:
            self._update_week_display(0)
        self.btn_play.configure(text="▶ Воспроизвести")

    def _on_slider(self, val):
        if self._weekly_data is None or self._updating_slider:
            return
        self._stop_anim()
        self.btn_play.configure(text="▶ Воспроизвести")
        idx = int(round(float(val)))
        self._update_week_display(idx)

    def _on_speed_change(self, event=None):
        val = self.speed_var.get()
        mapping = {"0.25 сек": 250, "0.5 сек": 500, "1 сек": 1000, "2 сек": 2000}
        self._speed = mapping.get(val, 1000)

    def _on_heatmap_click(self, event):
        """Показать название навыка в нижней панели при клике на ячейку."""
        if event.inaxes != self.ax or self._weekly_data is None:
            return
        col = int(round(event.xdata))
        row = int(round(event.ydata))
        skill_names = self._weekly_data.get("skill_names", [])
        students = self._weekly_data.get("students", [])
        if 0 <= row < len(students) and 0 <= col < len(skill_names):
            self.detail_var.set(
                f"Ученик: {students[row]}  |  Навык: {skill_names[col]}"
            )

    def _on_heatmap_dblclick(self, event):
        """Открыть окно с заданиями навыка по двойному клику."""
        w = self.canvas.get_tk_widget()
        x = event.x / w.winfo_width()
        y = 1 - event.y / w.winfo_height()
        data_coords = self.ax.transData.inverted().transform(
            self.fig.transFigure.transform((x, y))
        )
        col = int(round(data_coords[0]))
        row = int(round(data_coords[1]))
        skill_ids = self._weekly_data.get("skill_ids", [])
        skill_names = self._weekly_data.get("skill_names", [])
        students = self._weekly_data.get("students", [])
        if 0 <= row < len(students) and 0 <= col < len(skill_ids):
            try:
                skill_id = int(skill_ids[col])
            except (ValueError, TypeError):
                return
            TaskListWindow(
                self.parent,
                skill_id=skill_id,
                task_type="",
                skill_name=skill_names[col],
            )

    def _enable_controls(self):
        self.btn_play.configure(state="normal")
        self.btn_reset.configure(state="normal")
        self.week_slider.configure(state="normal")

    def _disable_controls(self):
        self.btn_play.configure(state="disabled")
        self.btn_reset.configure(state="disabled")
        self.week_slider.configure(state="disabled")
        self.week_var.set("—")
        self.stats_var.set("")
