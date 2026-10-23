"""Группировка учеников по схожим паттернам ошибок (кластеризация навыков)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.ui import icons as ui_icons
from app.stats import ui_style, scope
from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from PIL import ImageTk, Image as PILImage

from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import pdist


class ErrorClusterPanel:
    """Выделяет группы учеников со схожими проблемными навыками."""

    _CLUSTER_COLORS = [
        "#2563EB", "#0EA5E9", "#10B981", "#F59E0B",
        "#8B5CF6", "#F97316", "#E11D48", "#64748B",
    ]

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self._create_widgets()

    def _create_widgets(self):
        ui_style.page_header(
            self.parent,
            ui_icons.warning_icon,
            "Анализ ошибок",
            "Группировка учеников по схожим проблемным навыкам",
            badge_color=ui_style.WARNING_SOFT,
            icon_color=ui_style.WARNING,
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

        self.btn_analyze = ui_style.primary_button(
            filter_frame, "Анализировать", self._run_analysis, compact=True
        )
        self.btn_analyze.pack(side="left", padx=(0, 12))

        self.info_var = tk.StringVar(value="")
        tk.Label(
            filter_frame,
            textvariable=self.info_var,
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
        ).pack(side="left", padx=10)

        canvas_outer = tk.Canvas(self.parent, bg=ui_style.PAGE_BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.parent, orient="vertical", command=canvas_outer.yview)
        self.scroll_inner = tk.Frame(canvas_outer, bg=ui_style.PAGE_BG)

        self.scroll_inner.bind(
            "<Configure>",
            lambda e: canvas_outer.configure(scrollregion=canvas_outer.bbox("all"))
        )

        canvas_outer.create_window((0, 0), window=self.scroll_inner, anchor="nw")
        canvas_outer.configure(yscrollcommand=scrollbar.set)

        canvas_outer.pack(side="left", fill="both", expand=True, padx=10, pady=5)
        scrollbar.pack(side="right", fill="y")

        def _stretch_inner(event):
            canvas_outer.itemconfig(1, width=event.width)
        canvas_outer.bind("<Configure>", _stretch_inner)

        def _on_mousewheel(event):
            canvas_outer.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas_outer.bind("<MouseWheel>", _on_mousewheel)
        self.scroll_inner.bind("<MouseWheel>", _on_mousewheel)

        self._canvas_outer = canvas_outer

    def _load_error_data(self, selected_class):
        """Построить матрицу ошибок ученик×навык."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute("SELECT COUNT(*) FROM skills")
            if cursor.fetchone()[0] == 0:
                conn.close()
                return None, "Нет навыков в базе"

            cursor.execute("SELECT skill_id, skill_name FROM skills ORDER BY skill_id")
            all_skills = {str(row[0]): row[1] for row in cursor.fetchall()}

            cursor.execute("SELECT task_id, skill_id, weight FROM task_skills")
            task_skills_map = {}
            for task_id, sk_id, _ in cursor.fetchall():
                task_skills_map.setdefault(task_id, []).append(str(sk_id))
            conn.close()

            date_from, date_to = scope.admin_period_iso()
            records = list(test_history_repo.iter_records(
                self.db_path,
                klass=selected_class,
                date_from=date_from,
                date_to=date_to,
            ))
            if not records:
                return None, "Нет записей тестов для этого класса"

            student_attempts = {}
            student_errors = {}

            for rec in records:
                fio = f"{rec['lname']} {rec['fname']}"
                tasks = rec.get('tasks', {})
                if not isinstance(tasks, dict):
                    continue

                if fio not in student_attempts:
                    student_attempts[fio] = {}
                    student_errors[fio] = {}

                for tn_str in [str(i) for i in range(1, 11)]:
                    td = tasks.get(tn_str)
                    if not isinstance(td, dict):
                        continue
                    image = td.get('image', '')
                    is_solved = td.get('is_solved', 0)
                    task_id = f"{tn_str}/{image}"

                    for sk_id in task_skills_map.get(task_id, []):
                        student_attempts[fio][sk_id] = student_attempts[fio].get(sk_id, 0) + 1
                        if is_solved != 1:
                            student_errors[fio][sk_id] = student_errors[fio].get(sk_id, 0) + 1

            if not student_attempts:
                return None, "Нет данных о навыках"

            students_sorted = sorted(student_attempts.keys())
            skill_ids_sorted = sorted(all_skills.keys(), key=int)

            matrix = np.full((len(students_sorted), len(skill_ids_sorted)), np.nan)
            for i, fio in enumerate(students_sorted):
                for j, sk_id in enumerate(skill_ids_sorted):
                    attempts = student_attempts[fio].get(sk_id, 0)
                    if attempts >= 3:
                        errors = student_errors[fio].get(sk_id, 0)
                        matrix[i, j] = errors / attempts

            kept_cols = []
            kept_skill_ids = []
            kept_skill_names = []
            for j, sk_id in enumerate(skill_ids_sorted):
                col = matrix[:, j]
                valid = col[~np.isnan(col)]
                if len(valid) < 2:
                    continue
                if np.var(valid) < 0.005:
                    continue
                kept_cols.append(j)
                kept_skill_ids.append(sk_id)
                kept_skill_names.append(all_skills[sk_id])

            if not kept_cols:
                return None, "Недостаточно вариативности в данных для кластеризации"

            filtered = matrix[:, kept_cols]
            nan_mask = np.isnan(filtered)
            col_means = np.nanmean(filtered, axis=0)
            for i in range(filtered.shape[0]):
                for j in range(filtered.shape[1]):
                    if nan_mask[i, j]:
                        filtered[i, j] = col_means[j]

            return {
                'matrix': filtered,
                'students': students_sorted,
                'skill_ids': kept_skill_ids,
                'skill_names': kept_skill_names,
                'raw_matrix': matrix,
                'raw_skill_ids': skill_ids_sorted,
            }, None

        except sqlite3.Error as e:
            return None, f"Ошибка БД: {e}"
        except Exception as e:
            return None, f"Ошибка: {e}"

    def _cluster_students(self, data):
        """Кластеризация учеников по иерархическому методу Уорда."""
        matrix = data['matrix']
        n = matrix.shape[0]

        if n <= 2:
            return [0] * n

        try:
            dist = pdist(matrix, metric='euclidean')
            Z = linkage(dist, method='ward')
            max_clusters = min(6, n // 2 + 1)
            if max_clusters < 2:
                return [0] * n
            last = Z[-max_clusters + 1, 2] if max_clusters > 1 else Z[-1, 2]
            threshold = last + 0.001
            labels = fcluster(Z, t=threshold, criterion='distance')
            unique = len(set(labels))
            if unique < 2:
                labels = fcluster(Z, t=max_clusters, criterion='maxclust')
            return [int(x) - 1 for x in labels]
        except Exception:
            return [0] * n

    def _describe_clusters(self, data, labels, skill_ids):
        """Сформировать описание каждого кластера."""
        matrix = data['matrix']
        students = data['students']
        skill_names = data['skill_names']
        n_clusters = max(labels) + 1

        clusters = []
        for cid in range(n_clusters):
            indices = [i for i, l in enumerate(labels) if l == cid]
            if not indices:
                continue
            member_names = [students[i] for i in indices]
            sub = matrix[indices, :]
            avg_errors = np.mean(sub, axis=0)

            skill_rates = sorted(
                [(skill_names[j], avg_errors[j], skill_ids[j]) for j in range(len(skill_names))],
                key=lambda x: -x[1]
            )
            problem_skills = [(name, rate, sid) for name, rate, sid in skill_rates if rate > 0.2]

            clusters.append({
                'id': cid,
                'students': member_names,
                'count': len(member_names),
                'avg_error': float(np.mean(avg_errors)),
                'problem_skills': problem_skills[:5],
                'top_skill': problem_skills[0] if problem_skills else ("—", 0, ""),
            })

        clusters.sort(key=lambda c: -c['avg_error'])
        for i, c in enumerate(clusters):
            c['id'] = i
        return clusters

    def _open_variant_for_group(self, cluster, sel_class):
        """Открыть окно просмотра варианта для группы."""
        problem_sids = [sid for _, _, sid in cluster['problem_skills']]
        if not problem_sids:
            messagebox.showwarning("Нет навыков", "У группы нет проблемных навыков")
            return

        images = self._build_group_variant(problem_sids)
        if not images:
            messagebox.showerror("Ошибка", "Не удалось собрать вариант")
            return

        group_label = f"Группа {cluster['id'] + 1}"
        self._show_variant_viewer(images, sel_class, group_label)

    def _build_group_variant(self, problem_sids):
        """Собрать 10 задач, нацеленных на проблемные навыки."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            placeholders = ",".join("?" for _ in problem_sids)
            cursor.execute(
                f"SELECT DISTINCT task_id FROM task_skills WHERE skill_id IN ({placeholders})",
                problem_sids
            )
            candidate_rows = cursor.fetchall()
            conn.close()
        except sqlite3.Error:
            return []

        variants_by_pos = {str(i): [] for i in range(1, 11)}
        for (task_id,) in candidate_rows:
            pos = task_id.split("/")[0]
            if pos in variants_by_pos:
                variants_by_pos[pos].append(task_id)

        images = []
        for pos in range(1, 11):
            pos_str = str(pos)
            candidates = variants_by_pos.get(pos_str, [])
            if candidates:
                chosen = random.choice(candidates)
                full = os.path.join(self.filepath, chosen)
                if os.path.exists(full):
                    images.append(full)
                    continue
            images.append(self._pick_random_task(pos))

        while len(images) < 10:
            pos = len(images) + 1
            images.append(self._pick_random_task(pos))

        return images[:10]

    def _pick_random_task(self, pos):
        """Выбрать случайный файл задачи из папки позиции."""
        task_dir = os.path.join(self.filepath, str(pos))
        if not os.path.isdir(task_dir):
            return os.path.join(self.filepath, str(pos), "")
        try:
            files = [f for f in os.listdir(task_dir)
                     if f.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.bmp'))]
            if files:
                return os.path.join(task_dir, random.choice(files))
        except OSError:
            pass
        return os.path.join(self.filepath, str(pos), "")

    def _show_variant_viewer(self, images, sel_class, group_label):
        """Окно просмотра заданий варианта с черновиком и на весь экран."""

        answer_map = {}
        try:
            from app.core.tasks_repository import get_answer_map
            answer_map = get_answer_map(self.filepath)
        except Exception:
            pass

        window = tk.Toplevel(self.parent)
        window.title(f"Вариант для {group_label} — {sel_class} класс")
        window.configure(bg="white")
        window.resizable(True, True)
        window.transient(self.parent)

        try:
            window.state("zoomed")
        except Exception:
            window.geometry("1400x900")

        current = {"idx": 0, "drawing": False}

        header_frame = tk.Frame(window, bg=Theme.PRIMARY, height=50)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text=f"Просмотр варианта — {group_label}  •  {sel_class} класс",
            font=(Theme.FONT_FAMILY_UI, 14, "bold"),
            bg=Theme.PRIMARY, fg="white"
        ).pack(side="left", padx=20, pady=10)

        draft_btn = tk.Button(
            header_frame, text="🖊 Черновик",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            bg=Theme.BG_HOVER, fg=Theme.TEXT_PRIMARY, relief="flat",
            cursor="hand2", padx=15,
            command=lambda: _toggle_draft()
        )
        draft_btn.pack(side="right", padx=5, pady=8)

        tk.Button(
            header_frame, text="✕ Закрыть",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=Theme.DANGER, fg="white", relief="flat", cursor="hand2",
            command=window.destroy,
        ).pack(side="right", padx=15, pady=8)

        nav_frame = tk.Frame(window, bg="white", height=45)
        nav_frame.pack(fill="x")
        nav_frame.pack_propagate(False)

        task_label = tk.Label(
            nav_frame, text="",
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
            bg="white", fg=Theme.TEXT_PRIMARY
        )
        task_label.pack(side="left", padx=20, pady=8)

        answer_label = tk.Label(
            nav_frame, text="",
            font=(Theme.FONT_FAMILY_UI, 12),
            bg="white", fg=Theme.SUCCESS
        )
        answer_label.pack(side="left", padx=20, pady=8)

        def _prev():
            if current["idx"] > 0:
                current["idx"] -= 1
                _show_task()

        def _next():
            if current["idx"] < len(images) - 1:
                current["idx"] += 1
                _show_task()

        btn_prev = tk.Button(
            nav_frame, text="◀ Назад",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=Theme.BORDER, relief="flat", cursor="hand2", padx=15,
            command=_prev
        )
        btn_prev.pack(side="right", padx=5, pady=6)

        btn_next = tk.Button(
            nav_frame, text="Вперёд ▶",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=Theme.PRIMARY, fg="white", relief="flat", cursor="hand2", padx=15,
            command=_next
        )
        btn_next.pack(side="right", padx=5, pady=6)

        image_frame = tk.Frame(window, bg="white")
        image_frame.pack(fill="both", expand=True, padx=20, pady=10)

        canvas_draw = tk.Canvas(image_frame, bg="white", highlightthickness=0)
        canvas_draw.pack(fill="both", expand=True)

        img_on_canvas = canvas_draw.create_image(0, 0, anchor="nw", image="")

        _tk_img_ref = {"img": None}
        _draw_data = {"lines": [], "current_line": None, "active": False}

        def _toggle_draft():
            current["drawing"] = not current["drawing"]
            if current["drawing"]:
                draft_btn.configure(bg=Theme.SUCCESS, fg="white", text="🖊 Рисование")
                canvas_draw.configure(cursor="crosshair")
            else:
                draft_btn.configure(bg=Theme.BG_HOVER, fg=Theme.TEXT_PRIMARY, text="🖊 Черновик")
                canvas_draw.configure(cursor="arrow")

        def _draw_start(e):
            if not current["drawing"]:
                return
            _draw_data["current_line"] = canvas_draw.create_line(
                e.x, e.y, e.x + 1, e.y + 1,
                fill="#E74C3C", width=3, capstyle="round", smooth=True
            )
            _draw_data["active"] = True

        def _draw_move(e):
            if not current["drawing"] or not _draw_data["active"]:
                return
            line = _draw_data["current_line"]
            coords = canvas_draw.coords(line)
            coords.extend([e.x, e.y])
            canvas_draw.coords(line, *coords)

        def _draw_stop(e):
            _draw_data["active"] = False
            _draw_data["current_line"] = None

        def _draw_erase(e):
            if not current["drawing"]:
                return
            items = canvas_draw.find_overlapping(e.x - 5, e.y - 5, e.x + 5, e.y + 5)
            for item in items:
                if item != img_on_canvas:
                    canvas_draw.delete(item)

        canvas_draw.bind("<Button-1>", _draw_start)
        canvas_draw.bind("<B1-Motion>", _draw_move)
        canvas_draw.bind("<ButtonRelease-1>", _draw_stop)
        canvas_draw.bind("<Button-3>", _draw_erase)
        canvas_draw.bind("<B3-Motion>", _draw_erase)

        def _show_task():
            idx = current["idx"]
            path = images[idx]
            task_label.configure(text=f"Задание {idx + 1} из {len(images)}")

            fname = os.path.basename(path)
            correct = answer_map.get(fname) or answer_map.get(path) or ""
            if correct:
                answer_label.configure(text=f"Ответ: {correct}", fg=Theme.SUCCESS)
            else:
                answer_label.configure(text="Ответ: —", fg=Theme.TEXT_TERTIARY)

            canvas_draw.delete("all")
            img_on_canvas = canvas_draw.create_image(0, 0, anchor="nw", image="")
            _draw_data["lines"] = []

            try:
                pil = PILImage.open(path)
                w = canvas_draw.winfo_width() or 1300
                h = canvas_draw.winfo_height() or 750
                aspect = pil.width / pil.height
                new_w = w - 10
                new_h = int(new_w / aspect)
                if new_h > h - 10:
                    new_h = h - 10
                    new_w = int(new_h * aspect)
                pil = pil.resize((new_w, new_h), PILImage.LANCZOS)
                tk_img = ImageTk.PhotoImage(pil)
                _tk_img_ref["img"] = tk_img
                canvas_draw.itemconfig(img_on_canvas, image=tk_img)
                canvas_draw.configure(scrollregion=canvas_draw.bbox("all"))
            except Exception as e:
                canvas_draw.create_text(
                    w // 2, h // 2, text=f"Не удалось загрузить:\n{path}",
                    font=(Theme.FONT_FAMILY_UI, 12), fill="#999"
                )

        def _on_resize(_=None):
            _show_task()

        canvas_draw.bind("<Configure>", _on_resize)
        window.bind("<Left>", lambda e: _prev())
        window.bind("<Right>", lambda e: _next())
        window.bind("<Escape>", lambda e: window.destroy())

        _show_task()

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

        data, err = self._load_error_data(sel_class)
        if err:
            self.info_var.set(err)
            tk.Label(self.scroll_inner, text=err,
                     font=(Theme.FONT_FAMILY_UI, 14), fg=ui_style.MUTED,
                     bg=ui_style.PAGE_BG
                     ).pack(pady=50)
            self.btn_analyze.configure(state="normal")
            return

        labels = self._cluster_students(data)
        clusters = self._describe_clusters(data, labels, data['skill_ids'])

        self.info_var.set(
            f"Учеников: {len(data['students'])}, навыков: {len(data['skill_names'])}, "
            f"групп: {len(clusters)}"
        )

        header = tk.Label(
            self.scroll_inner,
            text=f"Группы учеников по паттернам ошибок — {sel_class} класс",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg=ui_style.PAGE_BG, fg=ui_style.TEXT, anchor="w"
        )
        header.pack(fill="x", padx=10, pady=(10, 5))

        desc = tk.Label(
            self.scroll_inner,
            text=("Ученики объединены в группы по схожим проблемным навыкам. "
                  "Каждой группе рекомендуется свой набор заданий."),
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=ui_style.PAGE_BG, fg=ui_style.MUTED, anchor="w", wraplength=800
        )
        desc.pack(fill="x", padx=10, pady=(0, 15))

        for idx, cl in enumerate(clusters):
            color = self._CLUSTER_COLORS[idx % len(self._CLUSTER_COLORS)]
            card = ui_style.card(self.scroll_inner)
            card.pack(fill="x", padx=10, pady=8)

            header_bar = tk.Frame(card, bg=color, height=40)
            header_bar.pack(fill="x")
            header_bar.pack_propagate(False)

            tk.Label(
                header_bar,
                text=f"Группа {idx + 1}  •  {cl['count']} "
                     f"{self._plural(cl['count'], 'ученик', 'ученика', 'учеников')}  "
                     f"•  {cl['top_skill'][0]} {'и другие' if len(cl['problem_skills']) > 1 else ''}",
                font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                bg=color, fg="white"
            ).pack(side="left", padx=15, pady=5)

            body = tk.Frame(card, bg=ui_style.SURFACE)
            body.pack(fill="x", padx=15, pady=10)

            students_col = tk.Frame(body, bg=ui_style.SURFACE)
            students_col.pack(side="left", fill="y", padx=(0, 20))

            tk.Label(
                students_col,
                text="Ученики:",
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                bg=ui_style.SURFACE, fg=ui_style.TEXT_SECONDARY
            ).pack(anchor="w")

            for sname in cl['students']:
                tk.Label(
                    students_col,
                    text=f"• {sname}",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    bg=ui_style.SURFACE, fg=ui_style.TEXT
                ).pack(anchor="w", padx=(10, 0))

            skills_col = tk.Frame(body, bg=ui_style.SURFACE)
            skills_col.pack(side="left", fill="both", expand=True)

            tk.Label(
                skills_col,
                text="Проблемные навыки:",
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                bg=ui_style.SURFACE, fg=ui_style.TEXT_SECONDARY
            ).pack(anchor="w")

            for sname, rate, _ in cl['problem_skills']:
                bar_frame = tk.Frame(skills_col, bg=ui_style.SURFACE)
                bar_frame.pack(fill="x", pady=2)

                bar_pct = rate * 100
                bar_color = self._error_color(rate)

                tk.Label(
                    bar_frame,
                    text=sname,
                    font=(Theme.FONT_FAMILY_UI, 10),
                    bg=ui_style.SURFACE, fg=ui_style.TEXT,
                    width=35, anchor="w"
                ).pack(side="left")

                bar_outer = tk.Frame(bar_frame, bg=ui_style.BORDER, height=16, width=150)
                bar_outer.pack(side="left", padx=(5, 5))
                bar_outer.pack_propagate(False)

                bar_inner = tk.Frame(bar_outer, bg=bar_color, height=16,
                                    width=max(1, int(150 * rate)))
                bar_inner.pack(side="left", fill="y")
                bar_inner.pack_propagate(False)

                tk.Label(
                    bar_frame,
                    text=f"{bar_pct:.0f}%",
                    font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                    bg=ui_style.SURFACE, fg=bar_color
                ).pack(side="left")

            btn_frame = tk.Frame(card, bg=ui_style.SURFACE)
            btn_frame.pack(fill="x", padx=15, pady=(0, 10))

            btn = ui_style.primary_button(
                btn_frame,
                "Сформировать вариант",
                lambda c=cl: self._open_variant_for_group(c, sel_class),
                compact=True,
            )
            btn.pack(side="right")

        self.btn_analyze.configure(state="normal")

    def _error_color(self, rate):
        if rate >= 0.7:
            return ui_style.DANGER
        if rate >= 0.4:
            return ui_style.WARNING
        return ui_style.SUCCESS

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
