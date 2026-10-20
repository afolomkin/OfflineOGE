"""Auto-split from start.py (classes: MainPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.core.tasks_repository import count_tasks
from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager, read_students_from_db
from app.core import test_history_repo


class MainPanel:
    """Графики статистики в правой части главного окна. Строит подграфы matplotlib (средний балл по ученикам, средний балл по классам, распределение оценок и т. п.) внутри `nachalo`."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""

        bg_color = Theme.BG_PANEL
        banner_color = Theme.PRIMARY_LIGHT


        right_frame = ctk.CTkFrame(
            master=_state.nachalo,
            fg_color=bg_color,
            border_width=0,
            width=int(800),
            height=int(600),
        )
        right_frame.grid(row=0, column=1, sticky="nsew")

        for widget in right_frame.winfo_children():
            widget.destroy()


        text_label = ctk.CTkLabel(master=right_frame, text="", fg_color=bg_color, height=5)
        text_label.pack(side="top", fill="x")


        fig, ((ax1, ax2, ax3), (ax4, ax5, ax6)) = plt.subplots(2, 3, figsize=(15, 10))
        fig.patch.set_facecolor(bg_color)

        fig.subplots_adjust(left=0.06, right=0.97, top=0.95, bottom=0.06, hspace=0.35, wspace=0.3)

        filter_start = None
        filter_end = None

        if _state.GRAPH_START_DATE:
            try:
                filter_start = datetime.strptime(_state.GRAPH_START_DATE, "%Y-%m-%d").date()
            except Exception:
                pass

        if _state.GRAPH_END_DATE:
            try:
                filter_end = datetime.strptime(_state.GRAPH_END_DATE, "%Y-%m-%d").date()
            except Exception:
                pass

        today = datetime.now().date()
        if filter_start and filter_end:
            mid = filter_start + (filter_end - filter_start) / 2
            period_60_days_ago = filter_start
            period_30_days_ago = mid
        else:
            period_30_days_ago = today - timedelta(days=30)
            period_60_days_ago = today - timedelta(days=60)

        def gather_solutions_statistics(db_path, date_from=None, date_to=None):
            """Gather solutions statistics."""
            solved_count = [0] * 10
            total_count = [0] * 10
            try:
                for line in test_history_repo.iter_legacy_lines(db_path, academic_year=_state.current_academic_year or None):
                    parts = line.strip().split("|")
                    if len(parts) > 37:
                        if parts[0].startswith("#"):
                            continue

                        if date_from or date_to:
                            try:
                                record_date = datetime.strptime(
                                    parts[2].strip(), "%Y-%m-%d"
                                ).date()
                                if date_from and record_date < date_from:
                                    continue
                                if date_to and record_date > date_to:
                                    continue
                            except Exception:
                                continue

                        answers = parts[27:37]
                        for i, answer in enumerate(answers):
                            if answer.strip():
                                total_count[i] += 1
                            if answer == "1":
                                solved_count[i] += 1
            except Exception:
                pass
            percentages = []
            for i in range(10):
                if total_count[i] > 0:
                    percentages.append(round((solved_count[i] / total_count[i]) * 100, 1))
                else:
                    percentages.append(0)
            return list(range(1, 11)), percentages

        _stats_db_path = os.path.join(_state.filepath, "database.db")
        task_numbers_left, solved_count_left = gather_solutions_statistics(
            _stats_db_path, period_60_days_ago, period_30_days_ago
        )
        task_numbers_right, solved_count_right = gather_solutions_statistics(
            _stats_db_path, period_30_days_ago, today
        )

        pos1 = ax1.get_position()
        ax1_single = fig.add_axes([pos1.x0, pos1.y0, pos1.width, pos1.height])

        bar_width = 0.35
        x = np.arange(len(task_numbers_left))

        label_left = f"{period_60_days_ago.strftime('%d.%m')} - {period_30_days_ago.strftime('%d.%m')}"
        label_right = f"{period_30_days_ago.strftime('%d.%m')} - {today.strftime('%d.%m')}"

        bars1 = ax1_single.bar(x - bar_width/2, solved_count_left, bar_width, label=label_left, color='#FF7043', edgecolor='white', linewidth=0.5)
        bars2 = ax1_single.bar(x + bar_width/2, solved_count_right, bar_width, label=label_right, color='#42A5F5', edgecolor='white', linewidth=0.5)

        ax1_single.set_xlabel("Номер задания", fontsize=Theme.scale_font_size(10))
        ax1_single.set_ylabel("Решаемость (%)", fontsize=Theme.scale_font_size(10))
        ax1_single.set_title("Решаемость за последние 60 дней", fontsize=Theme.scale_font_size(12), pad=5)
        ax1_single.set_xticks(x)
        ax1_single.set_xticklabels(task_numbers_left)
        ax1_single.tick_params(axis='both', labelsize=Theme.scale_font_size(9))
        ax1_single.set_ylim(0, 100)
        ax1_single.legend(loc='upper right', fontsize=Theme.scale_font_size(9), framealpha=0.9)
        ax1_single.grid(True, alpha=0.3, axis='y')
        ax1_single.set_facecolor(bg_color)

        ax1.axis('off')

        test_counts = Counter()
        test_counts_all = Counter()
        try:
            for line in test_history_repo.iter_legacy_lines(_stats_db_path, academic_year=_state.current_academic_year or None):
                parts = line.strip().split("|")
                if len(parts) > 6:
                    if parts[0].startswith("#"):
                        continue

                    full_name_key = (
                        f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"
                    )
                    test_counts_all[full_name_key] += 1

                    if filter_start or filter_end:
                        try:
                            record_date = datetime.strptime(
                                parts[2].strip(), "%Y-%m-%d"
                            ).date()
                            if filter_start and record_date < filter_start:
                                continue
                            if filter_end and record_date > filter_end:
                                continue
                        except Exception:
                            continue

                    test_counts[full_name_key] += 1
        except Exception:
            pass

        active_names = set()
        try:
            for line in test_history_repo.iter_legacy_lines(_stats_db_path, academic_year=_state.current_academic_year or None):
                parts = line.strip().split("|")
                if len(parts) > 6 and not parts[0].startswith("#"):
                    if filter_start or filter_end:
                        try:
                            d = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                            if filter_start and d < filter_start: continue
                            if filter_end and d > filter_end: continue
                        except: continue
                    name = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}".strip()
                    if name:
                        active_names.add(name)
        except: pass

        active_ids = set()
        if active_names:
            try:
                for s in read_students_from_db(os.path.join(_state.filepath, "database.db"), academic_year=_state.current_academic_year or None):
                    full = f"{s['lname']} {s['fname']} {s['och']}".strip()
                    if full in active_names:
                        active_ids.add(int(s["id"]))
            except: pass

        students = []
        try:
            for s in read_students_from_db(os.path.join(_state.filepath, "database.db"), academic_year=_state.current_academic_year or None):
                sid = int(s["id"])
                if (filter_start or filter_end) and sid not in active_ids:
                    continue
                full_name_key = f"{s['lname']} {s['fname']} {s['och']}".strip()
                short_name = f"{s['lname']} {s['fname']}".strip()
                cnt = test_counts.get(full_name_key, 0)
                students.append(
                    {
                        "name": short_name,
                        "class": s["klass"],
                        "avg": float(s["avg"]),
                        "count": cnt,
                        "level": int(s["level"]),
                    }
                )
        except Exception:
            pass


        max_level = max((s.get("level", 0) for s in students), default=2)
        max_count = max((s["count"] for s in students), default=1)
        max_avg = max((s["avg"] for s in students), default=5.0)

        for s in students:
            level_norm = s.get("level", 0) / max_level if max_level > 0 else 0
            count_norm = s["count"] / max_count if max_count > 0 else 0
            avg_norm = s["avg"] / max_avg if max_avg > 0 else 0
            s["score"] = level_norm * 0.5 + count_norm * 0.25 + avg_norm * 0.25

        students.sort(key=lambda x: x["score"], reverse=True)
        top_students = students[:5]

        uch_labels = [f"{i + 1} место" for i in range(len(top_students))]
        scores = [s["score"] for s in top_students]
        names = [s["name"] for s in top_students]
        classes = [s.get("class", "") for s in top_students]
        counts = [s["count"] for s in top_students]
        levels = [s.get("level", 0) for s in top_students]

        bar_colors_2 = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]
        bars2 = ax2.bar(uch_labels, scores, color=bar_colors_2[: len(scores)])

        for bar, score, name, class_name, count, level in zip(bars2, scores, names, classes, counts, levels):

            display_text = f"{name} ({class_name})"
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() / 2,
                display_text,
                ha="center",
                va="center",
                rotation="vertical",
                color="black",
                fontsize=Theme.scale_font_size(12),
            )

            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.01,
                f"Ур.{level}\n({count} шт.)",
                ha="center",
                va="bottom",
                color="black",
                fontsize=Theme.scale_font_size(8),
            )

        ax2.set_xlabel("Лидеры обучения", fontsize=Theme.scale_font_size(10))
        ax2.set_ylabel("Комплексный рейтинг", fontsize=Theme.scale_font_size(10))
        ax2.set_title("Топ учеников", fontsize=Theme.scale_font_size(12))
        ax2.set_ylim(0, 1.1)
        ax2.tick_params(axis='both', labelsize=Theme.scale_font_size(9))
        ax2.set_facecolor(bg_color)

        students_by_avg = sorted(students, key=lambda x: x["avg"], reverse=True)
        top_students_avg = students_by_avg[:5]

        avg_labels = [f"{i + 1} место" for i in range(len(top_students_avg))]
        avg_grades = [s["avg"] for s in top_students_avg]
        avg_names = [s["name"] for s in top_students_avg]
        avg_classes = [s.get("class", "") for s in top_students_avg]
        avg_counts = [s["count"] for s in top_students_avg]

        bar_colors_5 = ["#a8c5e6", "#a3dcc1", "#ffb3b3", "#ffe89d", "#c9c4f0"]
        bars5 = ax5.bar(avg_labels, avg_grades, color=bar_colors_5[: len(avg_grades)])

        for bar, grade, name, class_name, count in zip(bars5, avg_grades, avg_names, avg_classes, avg_counts):

            display_text = f"{name} ({class_name})"
            ax5.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() / 2,
                display_text,
                ha="center",
                va="center",
                rotation="vertical",
                color="black",
                fontsize=Theme.scale_font_size(12),
            )

            ax5.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.05,
                f"{grade}\n({count} шт.)",
                ha="center",
                va="bottom",
                color="black",
                fontsize=Theme.scale_font_size(8),
            )

        ax5.set_xlabel("Лидеры по среднему баллу", fontsize=Theme.scale_font_size(10))
        ax5.set_ylabel("Средний балл", fontsize=Theme.scale_font_size(10))
        ax5.set_title("Топ учеников (Средний балл)", fontsize=Theme.scale_font_size(12))
        ax5.set_ylim(0, 5.5)
        ax5.tick_params(axis='both', labelsize=Theme.scale_font_size(9))
        ax5.set_facecolor(bg_color)

        class_names, class_averages = [], []
        try:
            from collections import defaultdict
            class_scores = defaultdict(list)
            conn = sqlite3.connect(os.path.join(_state.filepath, "database.db"))
            cur = conn.cursor()
            _ay = _state.current_academic_year or None
            _sql = "SELECT id, COALESCE(klass, ''), COALESCE(avg, 0.0) FROM students WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
            _params: list = []
            if _ay:
                _sql += " AND academic_year = ?"
                _params.append(_ay)
            cur.execute(_sql, _params)
            for sid, klass, avg in cur.fetchall():
                if (filter_start or filter_end) and int(sid) not in active_ids:
                    continue
                class_scores[klass].append(float(avg))
            conn.close()
            if class_scores:
                avgs = {cls: round(sum(s)/len(s), 2) for cls, s in class_scores.items()}
                keys = sorted(avgs.keys())
                class_names = keys
                class_averages = [avgs[k] for k in keys]
        except: pass


        pos3 = ax3.get_position()

        ax3.clear()
        ax3.axis('off')


        ax3_top = fig.add_axes([pos3.x0, pos3.y0 + pos3.height * 0.52, pos3.width, pos3.height * 0.46])
        ax3_top.plot(class_names, class_averages, marker="o", color=Theme.PRIMARY, linewidth=2)
        ax3_top.set_title("Средний балл по классам", fontsize=Theme.scale_font_size(12), pad=3)
        ax3_top.set_ylabel("Средний балл", fontsize=Theme.scale_font_size(10))
        ax3_top.tick_params(axis='both', labelsize=Theme.scale_font_size(9))
        ax3_top.tick_params(axis='x', labelbottom=False)
        ax3_top.grid(True, alpha=0.3)
        ax3_top.set_facecolor(bg_color)


        for i, avg in enumerate(class_averages):
            ax3_top.text(i, avg + 0.04, f"{avg:.2f}", ha='center', va='bottom', fontsize=Theme.scale_font_size(9), color='black')


        db_path = os.path.join(_state.filepath, "database.db")
        class_test_counts = Utils.collect_class_test_counts(db_path, filter_start, filter_end, academic_year=_state.current_academic_year or None)
        if class_test_counts:
            sorted_classes = sorted(class_test_counts.items(), key=lambda x: x[0])
            class_names_tests = [x[0] for x in sorted_classes]
            test_counts_by_class = [x[1] for x in sorted_classes]

            ax3_bottom = fig.add_axes([pos3.x0, pos3.y0, pos3.width, pos3.height * 0.46])
            ax3_bottom.plot(class_names_tests, test_counts_by_class, marker="o", color='#28A745', linewidth=2)
            ax3_bottom.set_xlabel("Класс", fontsize=Theme.scale_font_size(10))
            ax3_bottom.set_ylabel("Количество тестов", fontsize=Theme.scale_font_size(10))
            ax3_bottom.set_title("Пройдено тестов по классам", fontsize=Theme.scale_font_size(12), pad=3)
            ax3_bottom.tick_params(axis='both', labelsize=Theme.scale_font_size(9))
            ax3_bottom.grid(True, alpha=0.3)
            ax3_bottom.set_facecolor(bg_color)


            ax3_bottom.set_yticks([100, 200, 300, 400, 500])
            ax3_bottom.set_ylim(0, 500)


            for i, count in enumerate(test_counts_by_class):
                ax3_bottom.text(i, count + 8, str(count), ha='center', va='bottom', fontsize=Theme.scale_font_size(9), color='black')
        else:
            ax3_bottom = fig.add_axes([pos3.x0, pos3.y0, pos3.width, pos3.height * 0.46])
            ax3_bottom.text(0.5, 0.5, 'Нет данных о тестах',
                           ha='center', va='center', transform=ax3_bottom.transAxes, fontsize=Theme.scale_font_size(10))
            ax3_bottom.set_facecolor(bg_color)
            ax3_bottom.axis('off')

        def collect_class_skills_data():
            """Собирает данные о навыках по классам."""
            class_skills = {}
            try:
                db_path = os.path.join(_state.filepath, "database.db")

                all_students = {}
                for s in read_students_from_db(db_path, academic_year=_state.current_academic_year or None):
                    sid = int(s["id"])
                    if (filter_start or filter_end) and sid not in active_ids:
                        continue
                    class_name = s["klass"]
                    if not class_name:
                        continue
                    all_students.setdefault(class_name, []).append(sid)

                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()

                for class_name, student_ids in all_students.items():
                    total_percent = 0
                    count = 0

                    for student_id in student_ids:
                        cursor.execute(
                            "SELECT skills FROM students WHERE id = ?", (student_id,)
                        )
                        result = cursor.fetchone()

                        if result and result[0]:
                            try:
                                skills_data = json.loads(result[0])
                                active_skills = {
                                    skill_id: progress
                                    for skill_id, progress in skills_data.items()
                                    if progress > 0
                                }
                                if active_skills:
                                    avg_percent = sum(active_skills.values()) / len(active_skills) * 100
                                    total_percent += avg_percent
                                    count += 1
                            except (json.JSONDecodeError, TypeError):
                                pass

                    if count > 0:
                        class_skills[class_name] = total_percent / count

                conn.close()
            except Exception as e:
                print(f"Ошибка сбора данных о навыках: {e}")

            return class_skills

        class_skills = collect_class_skills_data()
        if class_skills:
            sorted_classes = sorted(class_skills.items(), key=lambda x: x[0])
            class_names_skills = [x[0] for x in sorted_classes]
            class_percents = [x[1] for x in sorted_classes]

            bars4 = ax4.bar(class_names_skills, class_percents, color='#6366f1', alpha=0.8)
            ax4.set_xlabel("Класс", fontsize=Theme.scale_font_size(10))
            ax4.set_ylabel("Средний процент прогресса (%)", fontsize=Theme.scale_font_size(10))
            ax4.set_title("Навыки по классам", fontsize=Theme.scale_font_size(12))
            ax4.set_ylim(0, 100)
            ax4.tick_params(axis='both', labelsize=Theme.scale_font_size(9))
            ax4.set_facecolor(bg_color)


            for bar in bars4:
                height = bar.get_height()
                ax4.text(
                    bar.get_x() + bar.get_width() / 2,
                    height,
                    f'{height:.1f}%',
                    ha='center',
                    va='bottom',
                    fontsize=Theme.scale_font_size(8)
                )
        else:
            ax4.text(0.5, 0.5, 'Нет данных о навыках',
                    ha='center', va='center', transform=ax4.transAxes, fontsize=Theme.scale_font_size(10))
            ax4.set_facecolor(bg_color)

        def collect_testing_and_theory_by_class():
            """Собирает данные о динамике тестирования и использования теории по классам на текущую дату."""
            daily_tests = {}
            class_theory = {}
            try:

                today = datetime.now().date()
                if filter_start and filter_end:
                    dyn_start = filter_start
                    dyn_end = filter_end
                else:
                    dyn_start = today - timedelta(days=29)
                    dyn_end = today

                for line in test_history_repo.iter_legacy_lines(_stats_db_path, academic_year=_state.current_academic_year or None):
                    parts = line.strip().split("|")
                    if len(parts) > 50 and not parts[0].startswith("#"):
                        try:
                            test_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                            class_name = parts[3].strip()


                            if dyn_start <= test_date <= dyn_end:
                                date_str = test_date.strftime("%d.%m")
                                daily_tests[date_str] = daily_tests.get(date_str, 0) + 1


                            if dyn_start <= test_date <= dyn_end:
                                try:
                                    theory_count = int(parts[50].strip()) if parts[50].strip().isdigit() else 0
                                    if class_name not in class_theory:
                                        class_theory[class_name] = 0
                                    class_theory[class_name] += theory_count
                                except Exception:
                                    pass
                        except Exception:
                            pass


                all_dates = []
                total_days = (dyn_end - dyn_start).days + 1
                step = max(1, total_days // 10)
                for i in range(0, total_days, step):
                    date = dyn_start + timedelta(days=i)
                    date_str = date.strftime("%d.%m")
                    all_dates.append((date_str, daily_tests.get(date_str, 0)))

                if all_dates or class_theory:

                    pos = ax6.get_position()

                    ax6.clear()
                    ax6.axis('off')


                    if all_dates:
                        dates = [x[0] for x in all_dates]
                        test_counts = [x[1] for x in all_dates]

                        ax6_top = fig.add_axes([pos.x0, pos.y0 + pos.height * 0.58, pos.width, pos.height * 0.40])
                        ax6_top.plot(dates, test_counts, marker='o', linewidth=1.5, markersize=4, color='#10b981')
                        ax6_top.fill_between(range(len(dates)), test_counts, alpha=0.3, color='#10b981')
                        ax6_top.set_ylabel("Тесты", fontsize=Theme.scale_font_size(10))
                        ax6_top.set_title("Динамика тестирования", fontsize=Theme.scale_font_size(12), pad=3)
                        ax6_top.grid(True, alpha=0.3)
                        ax6_top.set_facecolor(bg_color)
                        ax6_top.tick_params(axis='x', labelbottom=False, labelsize=Theme.scale_font_size(9))
                        ax6_top.tick_params(axis='y', labelsize=Theme.scale_font_size(9))


                        for i, count in enumerate(test_counts):
                            if count > 0:
                                ax6_top.text(i, count, str(count), ha='center', va='bottom', fontsize=Theme.scale_font_size(9))


                    if class_theory:
                        sorted_classes = sorted(class_theory.items(), key=lambda x: x[0])
                        class_names = [x[0] for x in sorted_classes]
                        theory_counts = [x[1] for x in sorted_classes]

                        ax6_bottom = fig.add_axes([pos.x0, pos.y0, pos.width, pos.height * 0.52])
                        ax6_bottom.plot(range(len(class_names)), theory_counts, marker='s', linewidth=1.5, markersize=4, color='#3b82f6')
                        ax6_bottom.fill_between(range(len(class_names)), theory_counts, alpha=0.3, color='#93c5fd')
                        ax6_bottom.set_xlabel("Класс", fontsize=Theme.scale_font_size(10))
                        ax6_bottom.set_ylabel("Теория", fontsize=Theme.scale_font_size(10))
                        ax6_bottom.set_title(f"Использование теории (текущий месяц)", fontsize=Theme.scale_font_size(12), pad=3)
                        ax6_bottom.grid(True, alpha=0.3)
                        ax6_bottom.set_facecolor(bg_color)
                        ax6_bottom.set_xticks(range(len(class_names)))
                        ax6_bottom.set_xticklabels(class_names, fontsize=Theme.scale_font_size(10))
                        ax6_bottom.tick_params(axis='y', labelsize=Theme.scale_font_size(9))


                        if theory_counts:
                            max_count = max(theory_counts)
                            ax6_bottom.set_ylim(bottom=0, top=max_count * 1.15)


                        for i, count in enumerate(theory_counts):
                            if count > 0:
                                ax6_bottom.text(i, count * 0.95, str(count), ha='center', va='top', fontsize=Theme.scale_font_size(9))
                    else:
                        ax6_bottom = fig.add_axes([pos.x0, pos.y0, pos.width, pos.height * 0.52])
                        ax6_bottom.text(0.5, 0.5, 'Нет данных о теории на сегодня',
                                       ha='center', va='center', transform=ax6_bottom.transAxes, fontsize=Theme.scale_font_size(11))
                        ax6_bottom.set_facecolor(bg_color)
                        ax6_bottom.axis('off')
                else:
                    ax6.text(0.5, 0.5, 'Нет данных',
                            ha='center', va='center', transform=ax6.transAxes, fontsize=Theme.scale_font_size(10))
                    ax6.set_facecolor(bg_color)
            except Exception as e:
                print(f"Ошибка сбора динамики: {e}")
                ax6.text(0.5, 0.5, 'Ошибка загрузки данных',
                        ha='center', va='center', transform=ax6.transAxes, fontsize=Theme.scale_font_size(10))
                ax6.set_facecolor(bg_color)

        collect_testing_and_theory_by_class()

        student_name_stat = "Нет данных"
        test_count_stat = 0
        try:
            filtered_counts = {k: v for k, v in test_counts.items() if k.strip()}
            if filtered_counts:
                most_common = max(filtered_counts.items(), key=lambda x: x[1])
                parts = most_common[0].split()
                student_name_stat = f"{parts[0]} {parts[1]}" if len(parts) >= 2 else most_common[0]
                test_count_stat = most_common[1]
        except Exception as e:
            print(f"DEBUG error: {e}")
            pass

        count_f = 0
        try:
            count_f = count_tasks(_state.filepath)
        except Exception:
            count_f = 1


        count_z_total = 0
        count_z = 0
        try:
            for line in test_history_repo.iter_legacy_lines(_stats_db_path):
                stripped = line.strip()
                if not stripped:
                    continue
                if not stripped.startswith("#"):
                    count_z_total += 1
                if filter_start or filter_end:
                    try:
                        parts = line.split("|")
                        if parts[0].startswith("#"):
                            continue
                        if len(parts) > 2:
                            record_date = datetime.strptime(
                                parts[2].strip(), "%Y-%m-%d"
                            ).date()
                            if filter_start and record_date < filter_start:
                                continue
                            if filter_end and record_date > filter_end:
                                continue
                    except Exception:
                        continue
                count_z += 1
        except Exception:
            pass

        _state.utils.filelog("Статистика на главном экране обновлена")


        period_info = ""
        if filter_start or filter_end:
            period_parts = []
            if filter_start:
                period_parts.append(f"с {filter_start.strftime('%d.%m.%Y')}")
            if filter_end:
                period_parts.append(f"по {filter_end.strftime('%d.%m.%Y')}")
            period_info = f" (Период: {' '.join(period_parts)})"

        info_text = f"Заданий в тренажёре: {count_f - 1}. Самый трудолюбивый: {student_name_stat} ({test_count_stat} шт). Тестов пройдено: {count_z_total}{period_info}. {_state.vers}"

        info_label = tk.Label(
            right_frame, text=info_text, bg=banner_color, font=(Theme.FONT_FAMILY_UI, Theme.scale_font_size(12))
        )
        info_label.pack(side="top", pady=5, fill="x", ipady=5)


        canvas = FigureCanvasTkAgg(fig, master=right_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)
