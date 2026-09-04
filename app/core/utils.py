"""Auto-split from start.py (classes: Utils)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
from app.core import log_repo


class Utils:
    """Класс утилитных функций для OfflineOGE."""

    def __init__(self, filepath):
        """Сохраняет путь к данным, с которым будет работать экземпляр."""
        self.filepath = filepath

    def filelog(self, messagelog):
        """Запись события в журнал (таблица ``app_log`` в database.db)."""
        computer_name = os.environ.get(
            "COMPUTERNAME", os.uname().nodename if hasattr(os, "uname") else "unknown"
        )
        hostname = socket.gethostname()
        try:
            ip_address = socket.gethostbyname(hostname)
        except socket.gaierror:
            ip_address = "Не удалось определить IP-адрес"
        try:
            username = getpass.getuser()
        except Exception:
            username = "unknown"
        log_repo.append_log(
            self.filepath,
            messagelog,
            computer_name=computer_name,
            hostname=hostname,
            ip_address=ip_address,
            username=username,
        )

    def oshibki(self, kartinka):
        """Регистрирует одну ошибку ученика (таблица ``task_mistakes``).

        Принимает строку формата ``"/N/img_name.ext\\n"`` (как раньше писалось
        в ``oshibki.txt``); ведущие/завершающие пробелы и переводы строк
        отбрасываются. Несколько токенов в одной строке тоже поддерживаются —
        записываются по одному.
        """
        if not kartinka:
            return
        for token in str(kartinka).split():
            log_repo.append_mistake(self.filepath, token)

    def open_image(self, image_path):
        """Открывает изображение с помощью стандартного приложения."""
        if os.path.isfile(image_path):
            webbrowser.open(image_path)
        else:
            print("Файл не найден")

    def load_sessions(self):
        """Загрузка сессий учеников."""
        session_file = self.filepath + "/active_sessions.json"
        if not os.path.exists(session_file):
            return {}
        try:
            with open(session_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save_sessions(self, data):
        """Сохранение сессий учеников."""
        session_file = self.filepath + "/active_sessions.json"
        with open(session_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    def delete_student_session(self, student_key):
        """Удаление сессии ученика."""
        sessions = self.load_sessions()
        if student_key in sessions:
            del sessions[student_key]
            self.save_sessions(sessions)

    def load_class_list(self, academic_year=None):
        """Загрузка списка классов из таблицы students в database.db.

        Если ``academic_year`` задан — только классы этого учебного года.
        """
        db_path = self.filepath + "/database.db"
        if not os.path.exists(db_path):
            return ["Нет данных"]
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            try:
                sql = (
                    "SELECT DISTINCT klass FROM students "
                    "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
                )
                params: list = []
                if academic_year:
                    sql += " AND academic_year = ?"
                    params.append(academic_year)
                sql += " ORDER BY klass"
                c.execute(sql, params)
            except sqlite3.OperationalError:
                # fallback — старый формат БД
                c.execute(
                    "SELECT DISTINCT klass FROM students "
                    "WHERE klass IS NOT NULL AND TRIM(klass) <> '' "
                    "ORDER BY klass"
                )
            classes = [row[0] for row in c.fetchall()]
            conn.close()
            return classes if classes else ["Нет данных"]
        except Exception as e:
            print(f"Ошибка при чтении классов из database.db: {e}")
            return ["Нет данных"]

    @staticmethod
    def calculate_grade(total_score):
        """Расчёт оценки по баллам."""
        if total_score >= 9:
            return 5
        elif total_score >= 6:
            return 4
        elif total_score >= 4:
            return 3
        else:
            return 2

    def load_student_data(self):
        """Загрузка данных об учениках из таблицы students в database.db."""
        db_path = self.filepath + "/database.db"
        students = read_students_from_db(db_path)
        return [
            [
                s["klass"],
                s["lname"],
                s["fname"],
                s["och"],
                f"{s['avg']:g}",
                str(s["level"]),
                str(s["id"]),
            ]
            for s in students
        ]

    def pere_stat(self):
        """Пересчёт среднего балла учеников по test_history и сохранение в students."""
        db_path = self.filepath + "/database.db"
        students = read_students_from_db(db_path)
        if not students:
            return

        student_index = {
            f"{s['klass']} {s['lname']} {s['fname']} {s['och']}": s
            for s in students
        }
        sums = {key: {"sum": 0.0, "count": 0} for key in student_index}

        statistic_data = test_history_repo.read_legacy_lines(db_path)

        for stat_line in statistic_data:
            fields = stat_line.strip().split("|")
            if len(fields) >= 49:
                student_key = (
                    f"{fields[3].strip()} {fields[4].strip()} "
                    f"{fields[5].strip()} {fields[6].strip()}"
                )
                try:
                    mark = float(fields[48])
                except ValueError:
                    continue
                if student_key in sums:
                    sums[student_key]["sum"] += mark
                    sums[student_key]["count"] += 1

        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            for key, totals in sums.items():
                avg_mark = (
                    round(totals["sum"] / totals["count"], 2)
                    if totals["count"] > 0
                    else 3.0
                )
                c.execute(
                    "UPDATE students SET avg = ? WHERE id = ?",
                    (avg_mark, student_index[key]["id"]),
                )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Ошибка при обновлении среднего балла в database.db: {e}")

    def update_uchenik_progress(self):
        """Обновление уровня учеников по среднему баллу в таблице students."""
        db_path = self.filepath + "/database.db"
        if not os.path.exists(db_path):
            return

        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute(
                "UPDATE students SET level = CASE "
                "WHEN COALESCE(avg, 0) <= 4 THEN 0 "
                "WHEN COALESCE(avg, 0) <= 4.5 THEN 1 "
                "ELSE 2 END"
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Ошибка при обновлении уровня учеников: {e}")

    def get_classes_from_statistic(self):
        """Получение списка классов из истории тестов."""
        db_path = self.filepath + "/database.db"
        try:
            return test_history_repo.existing_classes(db_path)
        except Exception:
            return []

    @staticmethod
    def create_scrollable_canvas(parent, vertical_only=True):
        """Создаёт Canvas с прокруткой для использования в разных местах."""
        canvas = tk.Canvas(parent, highlightthickness=0)
        if vertical_only:
            scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
            scrollbar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            canvas.configure(yscrollcommand=scrollbar.set)
        else:
            v_scroll = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
            h_scroll = ttk.Scrollbar(parent, orient="horizontal", command=canvas.xview)
            v_scroll.pack(side="right", fill="y")
            h_scroll.pack(side="bottom", fill="x")
            canvas.pack(side="left", fill="both", expand=True)
            canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        return canvas

    @staticmethod
    def setup_treeview_style(style=None):
        """Настраивает стиль Stats.Treeview (общий для всей программы)."""
        if style is None:
            style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Stats.Treeview",
            background="white",
            fieldbackground="white",
            foreground="black",
            rowheight=25,
            font=Theme.FONT_NORMAL,
        )
        style.configure(
            "Stats.Treeview.Heading",
            background=Theme.PRIMARY,
            foreground="white",
            font=Theme.FONT_NORMAL_BOLD,
        )
        style.map("Stats.Treeview", background=[("selected", Theme.PRIMARY_PRESSED)])
        return style

    @staticmethod
    def check_single_instance():
        """Проверка, что программа запущена в одном экземпляре."""
        if sys.platform == "win32":
            try:
                _state._mutex = ctypes.windll.kernel32.CreateMutexW(
                    None, False, "Global\\OGE_MATH_MUTEX"
                )
                last_error = ctypes.windll.kernel32.GetLastError()
                if last_error == 183:
                    messagebox.showwarning("Внимание", "Программа уже запущена.")
                    sys.exit(0)
            except Exception:
                pass

    @staticmethod
    def safe_grab_set(win):
        """Безопасный ``grab_set`` с поддержкой Linux.

        На Windows ``grab_set`` срабатывает сразу после создания Toplevel.
        На Linux (X11) окно должно быть уже отрисовано WM, иначе Tk бросает
        ``TclError: grab failed: window not viewable``. Сначала пробуем
        обработать отложенные операции через ``update_idletasks``; если этого
        недостаточно, откладываем установку grab через ``after`` до момента,
        когда окно действительно станет viewable.
        """
        try:
            win.update_idletasks()
            win.grab_set()
            return
        except tk.TclError:
            pass

        def _retry():
            try:
                if not win.winfo_exists():
                    return
                if win.winfo_viewable():
                    win.grab_set()
                else:
                    win.after(50, _retry)
            except tk.TclError:
                pass

        try:
            win.after(50, _retry)
        except tk.TclError:
            pass

    @staticmethod
    def maximize_window(win):
        """Кроссплатформенная максимизация окна tkinter/customtkinter.

        На Windows работает ``state('zoomed')``; на Linux — атрибут ``-zoomed``;
        если оба варианта недоступны, окно растягивается по размеру экрана.
        Тихо возвращает управление при любых ошибках Tk, чтобы не падать
        при недоступном WM (например, в headless-окружении).
        """
        try:
            win.state("zoomed")
            return
        except tk.TclError:
            pass
        try:
            win.attributes("-zoomed", True)
            return
        except tk.TclError:
            pass
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight()}+0+0"
            )
        except tk.TclError:
            pass

    @staticmethod
    def process_statistics(start_date_str, end_date_str):
        """Process statistics."""
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d")
        except ValueError as e:
            print(f"Ошибка: {e}. Проверьте, что введенные даты имеют формат 'ГГГГ-ММ-ДД'.")
            return

        tasks_results = {}

        db_path = os.path.join(_state.filepath, "database.db")
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")

            try:
                date_str = parts[2]
                date = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError as e:

                print(f"Ошибка в данных: {e}")
                continue

            if start_date <= date <= end_date:
                for i in range(7, 17):
                    task = parts[i]
                    response_index = i + 19
                    try:
                        response = int(float(parts[response_index]))
                    except (ValueError, TypeError):
                        response = 0


                    if task not in tasks_results:
                        tasks_results[task] = [0, 0]

                    if response in [0, 1]:
                        tasks_results[task][response] += 1
                    else:


                        pass

        tasks_summary = []
        for task, results in tasks_results.items():
            tasks_summary.append(f"{task}: 0 - {results[0]}, 1 - {results[1]}")

        return ";".join(tasks_summary) if tasks_summary else None

    @staticmethod
    def generate_variants_batch(
        counts, num_variants, progress_bar, progress_label, done_btn, dlg
    ):
        """Формирует пакет вариантов с прогрессом"""
        num_tasks = 10
        all_images = []
        current_date = datetime.now().strftime("%d.%m.%Y")


        progress_bar.set(0)
        progress_label.configure(text="Загрузка изображений...")
        dlg.update()

        for task_num in range(1, num_tasks + 1):
            need_per_variant = counts[task_num - 1]
            if need_per_variant == 0:
                continue

            task_dir = os.path.join(_state.filepath, str(task_num))
            if not os.path.isdir(task_dir):
                continue

            images = []
            for ext in ("*.png", "*.jpg", "*.jpeg"):
                images.extend(glob.glob(os.path.join(task_dir, ext)))

            if images:
                all_images.append((task_num, images))

        if not all_images:
            progress_label.configure(text="Не найдено изображений!")
            done_btn.pack(pady=10)
            done_btn.configure(command=dlg.destroy)
            return

        total_steps = num_variants * 2
        step = 0


        for variant_num in range(1, num_variants + 1):

            random_variant_id = random.randint(100000, 99999999)
            tasks_to_print = []


            for task_num, images_list in all_images:
                need = counts[task_num - 1]
                if need > 0:
                    random.shuffle(images_list)
                    chosen = images_list[:need]
                    for img_path in chosen:
                        tasks_to_print.append((task_num, img_path))


            total_tasks_in_variant = len(tasks_to_print)
            current_page = 1


            pdf_path = os.path.join(_state.filepath, f"variant_{variant_num:02d}.pdf")
            c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
            width, height = A4

            font_path = "C:\\Windows\\Fonts\\arial.ttf"
            if os.path.exists(font_path):
                pdfmetrics.registerFont(TTFont("Arial", font_path))
                c.setFont("Arial", 14)
            else:
                c.setFont("Helvetica", 14)

            y = height - 50

            def draw_header(page_num, total_pages):
                """Шапка каждой страницы"""
                c.setFont("Arial", 12) if os.path.exists(font_path) else c.setFont(
                    "Helvetica", 12
                )
                header_text = f"Вариант №{random_variant_id} от {current_date}. Страница {page_num} из {total_pages}"
                c.drawString(50, height - 30, header_text)

            draw_header(
                current_page, total_tasks_in_variant // 4 + 1
            )

            y -= 60

            for task_idx, (t_num, img_path) in enumerate(tasks_to_print):

                if y < 150 or (task_idx > 0 and task_idx % 4 == 0):
                    c.showPage()
                    current_page += 1
                    draw_header(current_page, total_tasks_in_variant // 4 + 1)
                    y = height - 100

                c.setFont("Arial", 12) if os.path.exists(font_path) else c.setFont(
                    "Helvetica", 12
                )
                c.drawString(50, y, f"Задание №{t_num}:")
                y -= 20

                try:
                    img = Image.open(img_path)
                    i_w, i_h = img.size
                    aspect = i_h / i_w
                    draw_w = 500
                    draw_h = draw_w * aspect
                    if y - draw_h < 50:
                        c.showPage()
                        current_page += 1
                        draw_header(current_page, total_tasks_in_variant // 4 + 1)
                        y = height - 100
                    c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                    y -= draw_h + 40
                except Exception:
                    c.drawString(50, y, f"[Ошибка: {os.path.basename(img_path)}]")
                    y -= 30

            c.save()

            step += 1
            progress = step / total_steps
            progress_bar.set(progress)
            progress_label.configure(
                text=f"Создано {variant_num}/{num_variants} вариантов..."
            )
            dlg.update()


        step += 1
        progress_bar.set(1.0)
        progress_label.configure(
            text=f"Готово! Созданы файлы variant_01.pdf - variant_{num_variants:02d}.pdf"
        )
        done_btn.pack(pady=10)
        done_btn.configure(command=dlg.destroy)

    @staticmethod
    def update_surname_list(*args):
        """Обновляет surname list."""
        selected_class = _state.class_var.get()
        surnames = sorted(
            set(student[1] for student in _state.students_data if student[0] == selected_class)
        )
        _state.surname_combobox["values"] = surnames if surnames else ["Нет данных"]
        _state.surname_var.set("")

    @staticmethod
    def update_name_patronymic_list(*args):
        """Обновляет name patronymic list."""
        selected_class = _state.class_var.get()
        selected_surname = _state.surname_var.get()


        names = sorted(
            set(
                student[2]
                for student in _state.students_data
                if student[0] == selected_class and student[1] == selected_surname
            )
        )
        patronymics = sorted(
            set(
                student[3]
                for student in _state.students_data
                if student[0] == selected_class and student[1] == selected_surname
            )
        )


        if len(names) == 1:
            _state.name_var.set(names[0])
        else:
            _state.name_combobox["values"] = names if names else ["Нет данных"]

        if len(patronymics) == 1:
            _state.patronymic_var.set(patronymics[0])
        else:
            _state.patronymic_combobox["values"] = patronymics if patronymics else ["Нет данных"]

    @staticmethod
    def update_student_skills_after_test(
        student_key, task_results, filepath, theory_used_tasks=None
    ):
        """
        Обновление микронавыков ученика после сдачи теста.

        Аргументы:
        - student_key: строка вида "class_surname_name_patronymic"
        - task_results: список кортежей [(task_num, filename, is_solved), ...]
        - filepath: путь к папке с данными
        - theory_used_tasks: множество номеров заданий (1-10), где использовалась теория

        Логика:
        - Если задание решено: повысить все навыки на 0.2 (но не больше 1.0)
        - Если задание не решено: понизить все навыки на 0.2 (но не меньше 0.0)
        - Если задание решено С теорией: повысить на 0.15 (вместо 0.2)
        """


        if _state.skills_updated_flag:
            print(f"⚠️ Пропуск обновления навыков (уже обновлены для этого теста)")
            return

        db_path = filepath + "/database.db"


        parts = student_key.split("_")
        if len(parts) < 4:
            return

        class_number = parts[0]
        surname = parts[1]
        name = parts[2]
        patronymic = parts[3] if len(parts) > 3 else ""


        student_id = None
        if os.path.exists(db_path):
            try:
                lookup_conn = sqlite3.connect(db_path)
                lookup_cur = lookup_conn.cursor()
                lookup_cur.execute(
                    "SELECT id FROM students "
                    "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                    "AND COALESCE(och, '') = ? LIMIT 1",
                    (class_number, surname, name, patronymic),
                )
                row = lookup_cur.fetchone()
                lookup_conn.close()
                if row:
                    student_id = int(row[0])
            except Exception as e:
                print(f"Ошибка поиска ID ученика {student_key}: {e}")

        if student_id is None:
            print(f"Не удалось найти ID ученика {student_key}")
            return


        if not os.path.exists(db_path):
            return

        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()


            c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
            row = c.fetchone()

            if row and row[0]:
                try:
                    student_skills = json.loads(row[0])
                except json.JSONDecodeError:
                    student_skills = {}
            else:
                student_skills = {}


            updated_skills_log = {}

            for task_num, filename, is_solved in task_results:

                task_id = f"{task_num}/{filename}"
                c.execute("SELECT skill_id FROM task_skills WHERE task_id = ?", (task_id,))
                skill_rows = c.fetchall()

                if not skill_rows:

                    print(f"Задание {task_num}/{filename} не имеет навыков в базе")
                    continue


                used_theory = theory_used_tasks and task_num in theory_used_tasks


                skills_in_this_task = (
                    set()
                )

                for (skill_id,) in skill_rows:
                    skill_key = str(skill_id)


                    if skill_key in skills_in_this_task:
                        continue
                    skills_in_this_task.add(skill_key)

                    current_value = student_skills.get(
                        skill_key, 0.0
                    )
                    old_value = current_value

                    if is_solved:
                        if used_theory:

                            new_value = min(1.0, current_value + 0.15)
                            delta = +0.15
                        else:

                            new_value = min(1.0, current_value + 0.2)
                            delta = +0.2
                    else:

                        new_value = current_value
                        delta = 0.0

                    student_skills[skill_key] = round(new_value, 2)


                    if skill_key not in updated_skills_log:
                        updated_skills_log[skill_key] = []
                    updated_skills_log[skill_key].append(
                        (task_num, filename, delta, old_value, new_value)
                    )


            skills_json = json.dumps(student_skills, ensure_ascii=False)
            c.execute(
                "UPDATE students SET skills = ? WHERE id = ?", (skills_json, student_id)
            )
            conn.commit()
            conn.close()


            _state.skills_updated_flag = True


            print(f"\n=== Обновление навыков ученика {student_key} ===")
            print(f"Результаты заданий: {task_results}")
            print(f"Теория использована в заданиях: {theory_used_tasks}")
            for skill_id, updates in updated_skills_log.items():
                for task_num, filename, delta, old_val, new_val in updates:
                    print(
                        f"  Навык {skill_id}: задание {task_num}/{filename} | {old_val:.2f} → {new_val:.2f} (Δ={delta:+.2f})"
                    )
            print(f"Итоговые навыки: {student_skills}\n")

        except Exception as ex:
            print(f"Ошибка обновления навыков ученика: {ex}")

    @staticmethod
    def collect_class_averages(db_path, academic_year=None):
        """Возвращает (class_names, class_averages) — средние баллы по классам.

        Источник данных — таблица ``students`` из ``database.db``. Аргумент
        ``db_path`` указывает либо на сам файл базы, либо на каталог,
        содержащий ``database.db``.
        """
        if os.path.isdir(db_path):
            db_path = os.path.join(db_path, "database.db")

        class_scores = defaultdict(list)
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            sql = (
                "SELECT COALESCE(klass, ''), COALESCE(avg, 0.0) FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
            )
            params: list = []
            if academic_year:
                sql += " AND academic_year = ?"
                params.append(academic_year)
            c.execute(sql, params)
            for class_name, avg in c.fetchall():
                class_scores[class_name].append(float(avg))
            conn.close()
        except Exception as e:
            print(f"Ошибка при чтении средних баллов из database.db: {e}")
            return [], []

        average_scores = {
            cls: round(sum(scores) / len(scores), 2)
            for cls, scores in class_scores.items()
        }
        keys = sorted(average_scores.keys())
        return keys, [average_scores[k] for k in keys]

    @staticmethod
    def get_draw_cursor() -> str:
        """Возвращает spec для курсора-карандаша (остриё вверху).

        Создаёт .cur файл в ``fle/`` при первом вызове. Карандаш нарисован
        остриём вверх — горячая точка на острие, чтобы рисование шло
        кончиком, а не ластиком.
        """
        attr = "_pencil_cursor_spec"
        cached = getattr(_state, attr, None)
        if cached is not None:
            return cached

        path = os.path.join(_state.filepath, "pencil_cursor.cur")
        try:
            from PIL import Image, ImageDraw
            import struct

            img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.polygon([13, 0, 19, 0, 16, 6],
                      fill=(80, 80, 80), outline=(40, 40, 40))
            d.polygon([9, 6, 23, 6, 26, 22, 6, 22],
                      fill=(255, 215, 80), outline=(200, 160, 40))
            d.rectangle([6, 22, 26, 24], fill=(180, 180, 180), outline=(140, 140, 140))
            d.rectangle([5, 24, 27, 32], fill=(240, 160, 180), outline=(180, 100, 120))

            w = h = 32
            pixels = bytearray()
            for y in range(h):
                for x in range(w):
                    r, g, b, a = img.getpixel((x, y))
                    pixels.extend([b, g, r, a])

            row_size = w * 4
            and_row_size = ((w + 31) // 32) * 4
            bih = struct.pack("<IiiHHIIiiII",
                              40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
            xor_mem = bytearray()
            for y in range(h - 1, -1, -1):
                xor_mem.extend(pixels[y * row_size:(y + 1) * row_size])
            and_mem = bytearray()
            for y in range(h - 1, -1, -1):
                row = bytearray(and_row_size)
                for x in range(w):
                    if pixels[(y * w + x) * 4 + 3] < 128:
                        row[x // 8] |= 1 << (7 - x % 8)
                and_mem.extend(row)

            data = bih + xor_mem + and_mem
            with open(path, "wb") as f:
                f.write(struct.pack("<HHH", 0, 2, 1))
                f.write(struct.pack("<BBBBHHII",
                                    w, h, 0, 0, 16, 0, len(data), 22))
                f.write(data)
        except Exception as exc:
            print(f"Не удалось создать курсор: {exc}")
            setattr(_state, attr, "pencil")
            return "pencil"

        spec = "@" + path.replace("\\", "/")
        setattr(_state, attr, spec)
        return spec

    @staticmethod
    def collect_class_test_counts(db_path, date_from=None, date_to=None, academic_year=None):
        """Собирает количество пройденных тестов по классам с учётом фильтрации по датам и только для учеников из БД."""
        class_counts = {}


        valid_student_ids = set()
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            sql = "SELECT id FROM students"
            params: list = []
            if academic_year:
                sql += " WHERE academic_year = ?"
                params.append(academic_year)
            cursor.execute(sql, params)
            valid_student_ids = {row[0] for row in cursor.fetchall()}
            conn.close()
        except Exception as e:
            print(f"Ошибка при чтении базы данных: {e}")
            return class_counts

        if not valid_student_ids:
            return class_counts


        student_id_map = {}
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            sql = (
                "SELECT id, COALESCE(klass, ''), lname, fname, COALESCE(och, '') "
                "FROM students"
            )
            params: list = []
            if academic_year:
                sql += " WHERE academic_year = ?"
                params.append(academic_year)
            cursor.execute(sql, params)
            for sid, class_name, lname, fname, och in cursor.fetchall():
                key = f"{class_name}|{lname}|{fname}|{och}"
                student_id_map[key] = int(sid)
            conn.close()
        except Exception as e:
            print(f"Ошибка при чтении students из database.db: {e}")
            return class_counts

        try:
            for line in test_history_repo.iter_legacy_lines(db_path):
                parts = line.strip().split("|")
                if len(parts) > 6:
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

                    class_name = parts[3].strip()
                    lname = parts[4].strip()
                    fname = parts[5].strip()
                    och = parts[6].strip()

                    key = f"{class_name}|{lname}|{fname}|{och}"
                    student_id = student_id_map.get(key)

                    if student_id and student_id in valid_student_ids:
                        if class_name:
                            class_counts[class_name] = class_counts.get(class_name, 0) + 1
        except Exception as e:
            print(f"Ошибка при чтении test_history: {e}")

        return class_counts
