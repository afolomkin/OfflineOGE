"""Auto-split from start.py (classes: Utils)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme


class Utils:
    """Класс утилитных функций для OfflineOGE."""

    def __init__(self, filepath):
        """Сохраняет путь к данным, с которым будет работать экземпляр."""
        self.filepath = filepath

    def filelog(self, messagelog):
        """Запись события в лог-файл."""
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
        current_time = datetime.now()
        log_message = (
            f"{current_time}: Действие — {messagelog}, "
            f"Имя компьютера — {computer_name}, Сетевое имя — {hostname}, "
            f"IP-адрес — {ip_address}, Учетная запись — {username}\n"
        )
        with open(self.filepath + "/log.txt", "a", encoding="utf-8") as log_file:
            log_file.write(log_message)

    def oshibki(self, kartinka):
        """Запись ошибки в лог-файл."""
        with open(self.filepath + "/oshibki.txt", "a") as log_file:
            log_file.write(kartinka)

    def load_encrypted(self, filename, k_key):
        """Читает файл, расшифровывает в памяти и возвращает список строк."""
        try:
            f = Fernet(k_key)
            with open(filename, "rb") as file:
                encrypted_data = file.read()
            decrypted_text = f.decrypt(encrypted_data).decode("cp1251")
            return decrypted_text.splitlines(keepends=True)
        except Exception as e:
            print(f"Ошибка чтения файла {filename}: {e}")
            return []

    def save_encrypted(self, filename, k_key, lines):
        """Шифрует список строк и сохраняет в файл."""
        try:
            f = Fernet(k_key)
            text_data = "".join(lines)
            encrypted_data = f.encrypt(text_data.encode("cp1251"))
            with open(filename, "wb") as file:
                file.write(encrypted_data)
        except Exception as e:
            print(f"Ошибка записи файла {filename}: {e}")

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

    def load_class_list(self):
        """Загрузка списка классов из файла учеников."""
        try:
            with open(self.filepath + "/ucheniki.txt", "r", encoding="cp1251") as file:
                lines = file.readlines()
                classes = set()
                for line in lines:
                    parts = line.strip().split()
                    if len(parts) > 0:
                        classes.add(parts[0])
                return sorted(list(classes))
        except FileNotFoundError:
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
        """Загрузка данных об учениках."""
        try:
            with open(self.filepath + "/ucheniki.txt", "r", encoding="cp1251") as file:
                return [line.strip().split() for line in file if line.strip()]
        except FileNotFoundError:
            return []

    def pere_stat(self):
        """Пересчёт среднего балла учеников."""

        def read_file(filename):
            """Read file."""
            with open(filename, "r", encoding="cp1251") as file:
                return file.readlines()

        def write_to_file(filename, data):
            """Write to file."""
            with open(filename, "w", encoding="cp1251") as file:
                for line in data:
                    file.write(line)

        ucheniki_data = read_file(self.filepath + "/ucheniki.txt")
        ucheniki_dict = {}
        for line in ucheniki_data:
            fields = line.strip().split("\t")
            if len(fields) >= 5:
                key = f"{fields[0].strip()} {fields[1].strip()} {fields[2].strip()} {fields[3].strip()}"
                ucheniki_dict[key] = {"line": line, "sum": 0, "count": 0}

        statistic_data = read_file(self.filepath + "/variant/statistic.txt")
        for stat_line in statistic_data:
            fields = stat_line.strip().split("|")
            if len(fields) >= 49:
                student_key = f"{fields[3].strip()} {fields[4].strip()} {fields[5].strip()} {fields[6].strip()}"
                try:
                    mark = float(fields[48])
                    if student_key in ucheniki_dict:
                        ucheniki_dict[student_key]["sum"] += mark
                        ucheniki_dict[student_key]["count"] += 1
                except ValueError:
                    pass

        updated_lines = []
        for key, value in ucheniki_dict.items():
            original_line = value["line"].strip().split("\t")
            avg_mark = (
                round(value["sum"] / value["count"], 2) if value["count"] > 0 else 3.0
            )
            original_line[4] = str(avg_mark)
            updated_lines.append("\t".join(original_line) + "\n")

        write_to_file(self.filepath + "/ucheniki.txt", updated_lines)

    def update_uchenik_progress(self):
        """Обновление прогресса учеников (уровень)."""
        filename = self.filepath + "/ucheniki.txt"
        lock_filename = self.filepath + "/ucheniki.lock"
        backup_filename = filename + ".bak"

        if os.path.exists(lock_filename):
            print("Файл занят другим процессом!")
            return

        try:
            with open(lock_filename, "w") as lock:
                lock.write("LOCKED")
        except OSError:
            return

        try:
            if os.path.exists(filename) and os.path.getsize(filename) == 0:
                if (
                    os.path.exists(backup_filename)
                    and os.path.getsize(backup_filename) > 0
                ):
                    shutil.copy(backup_filename, filename)
                else:
                    return

            updated_lines = []
            if os.path.exists(filename):
                with open(filename, "r", encoding="cp1251") as file:
                    for line in file:
                        line_clean = line.strip()
                        if not line_clean:
                            continue
                        parts = line_clean.split("\t")
                        if len(parts) < 6:
                            updated_lines.append(line_clean)
                            continue
                        try:
                            average_score = float(parts[4])
                            level = (
                                0
                                if average_score <= 4
                                else (1 if average_score <= 4.5 else 2)
                            )
                            parts[5] = str(level)
                            updated_lines.append("\t".join(parts))
                        except ValueError:
                            updated_lines.append(line_clean)

            if updated_lines:
                if os.path.exists(filename):
                    shutil.copy(filename, backup_filename)
                with open(filename, "w", encoding="cp1251") as file:
                    for line in updated_lines:
                        file.write(line + "\n")
        except Exception as e:
            print(f"Ошибка при обновлении: {e}")
        finally:
            if os.path.exists(lock_filename):
                os.remove(lock_filename)

    def get_classes_from_statistic(self):
        """Получение списка классов из файла статистики."""
        classes = set()
        filename = self.filepath + "/variant/statistic.txt"
        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    if line.strip().startswith("#"):
                        continue
                    parts = [p.strip() for p in line.strip().split("|")]
                    if len(parts) >= 4:
                        classes.add(parts[3])
            return sorted(list(classes))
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

        with open(_state.filepath + "/variant/statistic.txt", "r", encoding="cp1251") as file:
            for line in file:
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
                            response = int(parts[response_index])
                        except ValueError as e:

                            print(f"Ошибка в данных ответа: {e}")
                            continue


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
        ucheniki_path = filepath + "/ucheniki.txt"
        if os.path.exists(ucheniki_path):
            with open(ucheniki_path, "r", encoding="cp1251") as f:
                for line in f:
                    line_parts = line.strip().split("\t")
                    if len(line_parts) >= 7:
                        if (
                            line_parts[0] == class_number
                            and line_parts[1] == surname
                            and line_parts[2] == name
                            and line_parts[3] == patronymic
                        ):
                            try:
                                student_id = int(line_parts[6])
                                break
                            except ValueError:
                                continue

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
    def collect_class_averages(filename):
        """Возвращает (class_names, class_averages) — средние баллы по классам."""
        class_scores = defaultdict(list)
        with open(filename, "r", encoding="cp1251") as file:
            for line in file:
                parts = line.strip().split("\t")
                if len(parts) < 5:
                    continue
                class_name = parts[0].strip()
                try:
                    score = float(parts[4].replace(",", "."))
                except ValueError:
                    print(
                        f"Ошибка в данных: строка '{line.strip()}' содержит неверный средний балл."
                    )
                    continue
                class_scores[class_name].append(score)

        average_scores = {
            cls: round(sum(scores) / len(scores), 2)
            for cls, scores in class_scores.items()
        }
        return list(average_scores.keys()), list(average_scores.values())

    @staticmethod
    def collect_class_test_counts(stat_filepath, db_path, date_from=None, date_to=None):
        """Собирает количество пройденных тестов по классам с учётом фильтрации по датам и только для учеников из БД."""
        class_counts = {}


        valid_student_ids = set()
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM students")
            valid_student_ids = {row[0] for row in cursor.fetchall()}
            conn.close()
        except Exception as e:
            print(f"Ошибка при чтении базы данных: {e}")
            return class_counts

        if not valid_student_ids:
            return class_counts


        student_id_map = {}
        ucheniki_path = os.path.join(os.path.dirname(stat_filepath), "..", "ucheniki.txt")
        try:
            with open(ucheniki_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        try:
                            class_name = parts[0].strip()
                            lname = parts[1].strip()
                            fname = parts[2].strip()
                            och = parts[3].strip()
                            student_id = int(parts[6].strip())
                            key = f"{class_name}|{lname}|{fname}|{och}"
                            student_id_map[key] = student_id
                        except (ValueError, IndexError):
                            continue
        except Exception as e:
            print(f"Ошибка при чтении ucheniki.txt: {e}")
            return class_counts

        if os.path.exists(stat_filepath):
            try:
                with open(stat_filepath, "r", encoding="cp1251", errors="ignore") as file:
                    for line in file:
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
                print(f"Ошибка при чтении statistic.txt: {e}")

        return class_counts

