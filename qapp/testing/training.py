"""Auto-split from start.py (classes: TrainingWindow)."""

from app._deps import *  # noqa: F401,F403
from app.ui.theme import Theme
from app import _state

from app.core.tasks_repository import get_task_filenames_by_level_and_task_number
from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
from qapp.testing.oge_variant import OgeVariantWindow


_custom_combobox_style_configured = False


def _configure_custom_combobox_style():
    """Настраивает стиль 'Custom.TCombobox'.

    Стиль регистрируется лениво при первом открытии окна, чтобы не вынуждать
    Tk создавать корневой root на этапе импорта модуля (когда главного окна
    ещё нет). Иначе ``ttk.Style()`` через ``_get_default_root()`` создаёт
    лишний фантомный ``Tk()``-root, в который потом утекают изображения,
    создаваемые через ``ImageTk.PhotoImage`` без явного master.
    """
    global _custom_combobox_style_configured
    if _custom_combobox_style_configured:
        return
    style = ttk.Style()
    style.configure(
        "Custom.TCombobox",
        fieldbackground="white",
        background="white",
        foreground="black",
        selectbackground="#1E5AA8",
        selectforeground="white",
    )
    style.map(
        "Custom.TCombobox",
        fieldbackground=[("readonly", "white")],
        background=[("readonly", "white")],
        foreground=[("readonly", "black")],
    )
    _custom_combobox_style_configured = True


class TrainingWindow:
    """Окно режима «Тестирование» — выбор класса/ученика, варианта и запуск :class:`OgeVariantWindow` для конкретного ученика."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""
        _configure_custom_combobox_style()
        def generate_variant_number():
            """Generate variant number."""
            db_path = os.path.join(_state.filepath, "database.db")
            used_numbers = test_history_repo.used_variant_ids(db_path)

            while True:
                new_number = random.randint(1000000, 9999999)
                if new_number not in used_numbers:
                    break
            return new_number

        def show_selected_info():
            """Показывает selected info."""
            selected_class = class_combobox.get()
            selected_surname = surname_combobox.get()
            selected_name = name_combobox.get()
            selected_patronymic = patronymic_combobox.get()
            selected_date = datetime.strptime(calendar.get(), "%Y-%m-%d").date()
            variant_number = generate_variant_number()

            ty(
                selected_class,
                selected_surname,
                selected_name,
                selected_patronymic,
                variant_number,
                selected_date,
            )

        def read_classes_from_db(db_path):
            """Читает учеников из таблицы students и группирует их по классам и фамилиям."""
            classes = {}
            ay = _state.current_academic_year or None
            students = read_students_from_db(db_path, academic_year=ay)
            if not students and ay:
                students = read_students_from_db(db_path)
            for s in students:
                kl = s["klass"]
                if not kl:
                    continue
                classes.setdefault(kl, {}).setdefault(s["lname"], []).append(
                    (s["fname"], s["och"])
                )
            return classes

        vibor = ctk.CTkToplevel()
        vibor.title("Выбор класса, фамилии, имени и отчества")
        vibor.geometry("250x550")

        main_frame = ctk.CTkFrame(vibor, fg_color="#FFFFFF", corner_radius=0)
        main_frame.pack(fill="both", expand=True)

        classes = read_classes_from_db(_state.filepath + "/database.db")

        def update_surname_list(event):
            """Обновляет surname list."""
            selected_class = class_combobox.get()
            if selected_class in classes:
                surnames = sorted(set(classes[selected_class].keys()))
                surname_combobox["values"] = surnames
            else:
                surname_combobox["values"] = []
            surname_combobox.set("")
            name_combobox.set("")
            patronymic_combobox.set("")

            if len(surname_combobox["values"]) == 1:
                surname_combobox.set(surname_combobox["values"][0])
                update_student_info(surname_combobox["values"][0])

        def update_name_list(event):
            """Обновляет name list."""
            selected_class = class_combobox.get()
            selected_surname = surname_combobox.get()
            if selected_class in classes and selected_surname in classes[selected_class]:
                names = sorted(
                    set(name for name, _ in classes[selected_class][selected_surname])
                )
                name_combobox["values"] = names
                name_combobox.set("")

                if len(names) == 1 and len(classes[selected_class][selected_surname]) == 1:
                    update_student_info(selected_surname)
            else:
                name_combobox.set("")
                patronymic_combobox.set("")

        def update_patronymic_list(event):
            """Обновляет patronymic list."""
            selected_class = class_combobox.get()
            selected_surname = surname_combobox.get()
            selected_name = name_combobox.get()
            if (
                selected_class in classes
                and selected_surname in classes[selected_class]
                and selected_name
            ):
                patronymics = sorted(
                    patronymic
                    for name, patronymic in classes[selected_class][selected_surname]
                    if name == selected_name
                )
                patronymic_combobox["values"] = patronymics
                patronymic_combobox.set("")
            else:
                patronymic_combobox.set("")

        def update_student_info(surname):
            """Обновляет student info."""
            selected_class = class_combobox.get()
            if selected_class in classes and surname in classes[selected_class]:
                students = classes[selected_class][surname]
                if len(students) == 1:
                    name, patronymic = students[0]
                    name_combobox.set(name)
                    patronymic_combobox.set(patronymic)
                    name_combobox["values"] = [name]
                    patronymic_combobox["values"] = [patronymic]

        def clos():
            """Clos."""
            info_btn.configure(state="disabled")

            s_class = class_combobox.get()
            s_fam = surname_combobox.get()
            s_name = name_combobox.get()
            s_otch = patronymic_combobox.get()

            student_key = f"{s_class}_{s_fam}_{s_name}_{s_otch}"

            sessions = _state.utils.load_sessions()

            if student_key in sessions:
                if messagebox.askyesno(
                    "Найден черновик",
                    f"У ученика {s_fam} есть незавершенный тест.\nПродолжить его выполнение?",
                ):
                    saved = sessions[student_key]

                    _state.pending_test_data = {
                        "student": [
                            s_class,
                            s_fam,
                            s_name,
                            s_otch,
                            str(saved["variant"]),
                            str(saved["date"]),
                        ],
                        "images": list(saved["images"]),
                    }

                    _state.utils.filelog(f"Возобновление теста для {student_key}")
                    vibor.withdraw()
                    OgeVariantWindow()
                    return
                else:
                    _state.utils.delete_student_session(student_key)

            show_selected_info()
            vibor.withdraw()
            OgeVariantWindow()

        def ty(a, b, c, d, e, f):
            """Ty."""
            def find_uch_record(uch_info, db_path):
                """Ищет ученика в таблице students и возвращает (level, id)."""
                if not os.path.exists(db_path):
                    return None, None
                try:
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    c.execute(
                        "SELECT level, id FROM students "
                        "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                        "AND COALESCE(och, '') = ? LIMIT 1",
                        uch_info,
                    )
                    row = c.fetchone()
                    conn.close()
                except Exception as ex:
                    print(f"Ошибка поиска ученика: {ex}")
                    return None, None
                if not row:
                    return None, None
                return row[0], int(row[1])

            def get_student_skills(student_id, db_path):
                """Получить навыки ученика из БД в формате {skill_id: value}"""
                if not os.path.exists(db_path):
                    return {}
                try:
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
                    row = c.fetchone()
                    conn.close()
                    if row and row[0]:
                        return json.loads(row[0])
                except Exception as ex:
                    print(f"Ошибка получения навыков ученика: {ex}")
                return {}

            def batch_get_task_skills(filenames, task_type, db_path):
                """Получить навыки для списка файлов заданий за один запрос"""
                if not os.path.exists(db_path):
                    return {}
                if not filenames:
                    return {}
                try:
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    task_ids = [f"{task_type}/{fn}" for fn in filenames]
                    placeholders = ",".join(["?"] * len(task_ids))

                    c.execute(
                        f"""
                        SELECT ts.task_id, ts.skill_id, ts.weight, s.priority
                        FROM task_skills ts
                        JOIN skills s ON ts.skill_id = s.skill_id
                        WHERE ts.task_id IN ({placeholders})
                    """,
                        task_ids,
                    )
                    rows = c.fetchall()
                    conn.close()

                    result = {}
                    for task_id, skill_id, weight, priority in rows:
                        result.setdefault(task_id, []).append((skill_id, weight, priority))
                    return result
                except Exception as ex:
                    print(f"Ошибка получения навыков заданий: {ex}")
                return {}

            def get_task_skills_for_file(filename, task_type, preloaded_skills, db_path):
                """Получить навыки для конкретного файла из предзагруженных данных"""
                task_id = f"{task_type}/{filename}"
                return preloaded_skills.get(task_id, [])


            PRIORITY_COEFFICIENTS = {
                "высокий": 1.5,
                "средний": 1.0,
                "низкий": 0.5,
            }

            def weighted_choice_with_skills(
                files_with_weights, student_skills, db_path, task_type, preloaded_skills
            ):
                """
                Взвешенный выбор файла задания с учётом микронавыков ученика и приоритета.
                Чем меньше прокачан навык + выше приоритет → тем выше шанс попадания задания.
                """
                if not files_with_weights:
                    return None


                if not os.path.exists(db_path):
                    return random.choice(files_with_weights)

                file_scores = []
                for filepath_item, filename in files_with_weights:

                    task_skills = get_task_skills_for_file(filename, task_type, preloaded_skills, db_path)

                    if not task_skills:

                        file_scores.append((filepath_item, 1.0))
                        continue


                    total_priority = 0.0
                    for skill_id, skill_weight, skill_priority in task_skills:
                        student_skill_value = student_skills.get(str(skill_id), 0.0)


                        priority_coeff = PRIORITY_COEFFICIENTS.get(skill_priority, 1.0)


                        priority = (
                            (1.0 - student_skill_value) * skill_weight * priority_coeff
                        )
                        total_priority += priority


                    final_weight = (
                        max(0.1, total_priority / len(task_skills)) if task_skills else 1.0
                    )
                    file_scores.append((filepath_item, final_weight))


                total_weight = sum(w for _, w in file_scores)
                if total_weight == 0:
                    return random.choice([f for f, _ in file_scores])

                r = random.uniform(0, total_weight)
                cumulative = 0
                for filepath_item, weight in file_scores:
                    cumulative += weight
                    if r <= cumulative:
                        return filepath_item

                return file_scores[-1][0]

            uch_info = (a, b, c, d)
            db_path = _state.filepath + "/database.db"

            uch_level, student_id = find_uch_record(uch_info, db_path)
            print(db_path, uch_level, sep="\n")


            student_skills = {}
            if student_id is not None:
                student_skills = get_student_skills(student_id, db_path)
                print(f"Навыки ученика {student_id}: {student_skills}")

            if uch_level is not None:
                _state.utils.filelog("Читаем tasks из database.db для формирования варианта")
                level = uch_level
                p = []

                def list_files_in_directory(dir_path):
                    """List files in directory."""
                    if os.path.exists(dir_path):
                        return [
                            f
                            for f in os.listdir(dir_path)
                            if os.path.isfile(os.path.join(dir_path, f))
                        ]
                    return []

                all_files_by_task = {}
                for i in range(1, 11):
                    directory_path = os.path.join(_state.filepath, str(i))
                    files_list = list_files_in_directory(directory_path)
                    f_zad = get_task_filenames_by_level_and_task_number(
                        _state.filepath, level, i
                    )
                    z1 = list(set(f_zad) & set(files_list))
                    all_files_by_task[i] = (directory_path, z1, files_list)

                all_filenames = []
                for i, (_, z1, _) in all_files_by_task.items():
                    all_filenames.extend(z1)

                preloaded_skills = batch_get_task_skills(all_filenames, level, db_path)

                for i in range(1, 11):
                    directory_path, z1, files_list = all_files_by_task[i]

                    if not z1:
                        if files_list:

                            p.append(
                                os.path.join(directory_path, random.choice(files_list))
                            )
                        continue


                    files_with_weights = []
                    for filename in z1:
                        filepath_item = os.path.join(directory_path, filename)
                        files_with_weights.append((filepath_item, filename))


                    selected_file = weighted_choice_with_skills(
                        files_with_weights, student_skills, db_path, i, preloaded_skills
                    )
                    if selected_file:
                        p.append(selected_file)

                _state.pending_test_data = {
                    "student": [str(a), str(b), str(c), str(d), str(e), str(f)],
                    "images": list(p),
                }
            else:
                print(f"Ученик {' '.join(uch_info[1:])} не найден.")

        Theme.ensure_ctk_fonts()

        class_label = ctk.CTkLabel(main_frame, text="Выберите класс:", font=Theme.CTK_NORMAL)
        class_label.pack(pady=5)

        class_combobox = ttk.Combobox(main_frame, values=list(classes.keys()), state="readonly", style="Custom.TCombobox")
        class_combobox.pack(pady=5)
        class_combobox.bind("<<ComboboxSelected>>", update_surname_list)

        surname_label = ctk.CTkLabel(main_frame, text="Фамилия:", font=Theme.CTK_NORMAL)
        surname_label.pack(pady=5)

        surname_combobox = ttk.Combobox(main_frame, state="readonly", style="Custom.TCombobox")
        surname_combobox.pack(pady=5)
        surname_combobox.bind("<<ComboboxSelected>>", update_name_list)

        name_label = ctk.CTkLabel(main_frame, text="Имя:", font=Theme.CTK_NORMAL)
        name_label.pack(pady=5)

        name_combobox = ttk.Combobox(main_frame, state="readonly", style="Custom.TCombobox")
        name_combobox.pack(pady=5)
        name_combobox.bind("<<ComboboxSelected>>", update_patronymic_list)

        patronymic_label = ctk.CTkLabel(main_frame, text="Отчество:", font=Theme.CTK_NORMAL)
        patronymic_label.pack(pady=5)

        patronymic_combobox = ttk.Combobox(main_frame, state="readonly", style="Custom.TCombobox")
        patronymic_combobox.pack(pady=5)

        calendar_label = ctk.CTkLabel(main_frame, text="Дата теста:", font=Theme.CTK_NORMAL)
        calendar_label.pack(pady=5)

        calendar = ctk.CTkEntry(main_frame, placeholder_text="Выберите дату")
        calendar.insert(0, datetime.now().strftime("%Y-%m-%d"))
        calendar.pack(pady=5)

        info_btn = Theme.primary_button(main_frame, text="Приступить к тесту", command=clos)
        info_btn.pack(pady=10)

