"""Auto-split from start.py (classes: TrainingWindow)."""

from app._deps import *  # noqa: F401,F403
from app.ui.theme import Theme
from app import _state

from app.testing.oge_variant import OgeVariantWindow


class TrainingWindow:
    """Окно режима «Тестирование» — выбор класса/ученика, варианта и запуск :class:`OgeVariantWindow` для конкретного ученика."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""
        def generate_variant_number():
            """Generate variant number."""
            used_numbers = set()
            filename = _state.filepath + "/variant/statistic.txt"

            if os.path.exists(filename):
                with open(filename, "r", encoding="cp1251") as file:
                    for line in file:
                        parts = line.strip().split("|")
                        if len(parts) > 0:
                            try:
                                number = int(parts[0].strip())
                                used_numbers.add(number)
                            except ValueError:
                                pass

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
            selected_date = calendar.get_date()
            variant_number = generate_variant_number()

            ty(
                selected_class,
                selected_surname,
                selected_name,
                selected_patronymic,
                variant_number,
                selected_date,
            )

        def read_classes_from_file(file_path):
            """Read classes from file."""
            classes = {}
            if os.path.exists(file_path):
                with open(file_path, "r", encoding="cp1251") as file:
                    for line in file:
                        parts = line.strip().split("\t")
                        if len(parts) >= 6:
                            class_number, surname, name, patronymic = (
                                parts[0],
                                parts[1],
                                parts[2],
                                parts[3],
                            )
                            if class_number not in classes:
                                classes[class_number] = {}
                            if surname not in classes[class_number]:
                                classes[class_number][surname] = []
                            classes[class_number][surname].append((name, patronymic))
            return classes

        vibor = tk.Toplevel()
        vibor.title("Выбор класса, фамилии, имени и отчества")
        vibor.geometry("250x550")

        classes = read_classes_from_file(_state.filepath + "/ucheniki.txt")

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

            info_btn.config(state="disabled")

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

                    line1 = f"{s_class}, {s_fam}, {s_name}, {s_otch}, {saved['variant']}, {saved['date']}\n"
                    line2 = ",".join(saved["images"]) + ","

                    with open(
                        _state.filepath + "/test_uchenik.txt", "w", encoding="cp1251"
                    ) as file:
                        file.write(line1)
                        file.write(line2)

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
            def find_uch_level(uch_info, ucheniki_file_path):
                """Находит uch level."""
                if os.path.exists(ucheniki_file_path):
                    with open(ucheniki_file_path, "r", encoding="cp1251") as file:
                        for line in file:
                            parts = line.strip().split("\t")
                            if len(parts) == 7:
                                (
                                    class_number,
                                    last_name,
                                    first_name,
                                    middle_name,
                                    avg_grade,
                                    level,
                                    _id,
                                ) = parts
                                curr_uch_info = (
                                    class_number,
                                    last_name,
                                    first_name,
                                    middle_name,
                                )
                                if uch_info == curr_uch_info:
                                    return level
                return None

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

            def get_task_skills_for_file(filename, task_type, db_path):
                """Получить навыки для конкретного файла задания с приоритетами"""
                if not os.path.exists(db_path):
                    return {}
                try:
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    task_id = f"{task_type}/{filename}"

                    c.execute(
                        """
    					SELECT ts.skill_id, ts.weight, s.priority
    					FROM task_skills ts
    					JOIN skills s ON ts.skill_id = s.skill_id
    					WHERE ts.task_id = ?
    				""",
                        (task_id,),
                    )
                    rows = c.fetchall()
                    conn.close()

                    return rows
                except Exception as ex:
                    print(f"Ошибка получения навыков задания: {ex}")
                return {}


            PRIORITY_COEFFICIENTS = {
                "высокий": 1.5,
                "средний": 1.0,
                "низкий": 0.5,
            }

            def weighted_choice_with_skills(
                files_with_weights, student_skills, db_path, task_type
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

                    task_skills = get_task_skills_for_file(filename, task_type, db_path)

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
            ucheniki_file_path = _state.filepath + "/ucheniki.txt"
            otvety_file_path = _state.filepath + "/otvety/Otvet.txt"
            db_path = _state.filepath + "/database.db"

            uch_level = find_uch_level(uch_info, ucheniki_file_path)
            print(ucheniki_file_path, otvety_file_path, uch_level, sep="\n")


            student_id = None
            if os.path.exists(ucheniki_file_path):
                with open(ucheniki_file_path, "r", encoding="cp1251") as file:
                    for line in file:
                        parts = line.strip().split("\t")
                        if len(parts) == 7:
                            (
                                class_number,
                                last_name,
                                first_name,
                                middle_name,
                                avg_grade,
                                level,
                                _id,
                            ) = parts
                            curr_uch_info = (
                                class_number,
                                last_name,
                                first_name,
                                middle_name,
                            )
                            if uch_info == curr_uch_info:
                                student_id = int(_id)
                                break


            student_skills = {}
            if student_id is not None:
                student_skills = get_student_skills(student_id, db_path)
                print(f"Навыки ученика {student_id}: {student_skills}")

            if uch_level is not None:
                _state.utils.filelog("Читаем файл otvet.txt (в памяти) для формирования варианта")
                f_otv = _state.utils.load_encrypted(otvety_file_path, _state.key)

                level = uch_level
                f_zad = []
                p = []

                for i in f_otv:
                    t = i.split()
                    if len(t) >= 3 and t[2] == level:
                        f_zad.append(t[0])

                def list_files_in_directory(dir_path):
                    """List files in directory."""
                    if os.path.exists(dir_path):
                        return [
                            f
                            for f in os.listdir(dir_path)
                            if os.path.isfile(os.path.join(dir_path, f))
                        ]
                    return []

                for i in range(1, 11):
                    directory_path = os.path.join(_state.filepath, str(i))
                    files_list = list_files_in_directory(directory_path)
                    z1 = list(set(f_zad) & set(files_list))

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
                        files_with_weights, student_skills, db_path, i
                    )
                    if selected_file:
                        p.append(selected_file)

                temp_filename_compat = _state.filepath + "/test_uchenik.txt"

                with open(temp_filename_compat, "w", encoding="cp1251") as file:
                    file.write(f"{a}, {b}, {c}, {d}, {e}, {f}\n")
                    for item in p:
                        file.write(item + ",")
            else:
                print(f"Ученик {' '.join(uch_info[1:])} не найден.")

        class_label = tk.Label(vibor, text="Выберите класс:", font=(Theme.FONT_FAMILY_UI, 10))
        class_label.pack(pady=5)

        class_combobox = ttk.Combobox(
            vibor, values=list(classes.keys()), state="readonly", font=(Theme.FONT_FAMILY_UI, 10)
        )
        class_combobox.pack(pady=5)
        class_combobox.bind("<<ComboboxSelected>>", update_surname_list)

        surname_label = tk.Label(vibor, text="Фамилия:", font=(Theme.FONT_FAMILY_UI, 10))
        surname_label.pack(pady=5)

        surname_combobox = ttk.Combobox(vibor, state="readonly", font=(Theme.FONT_FAMILY_UI, 10))
        surname_combobox.pack(pady=5)
        surname_combobox.bind("<<ComboboxSelected>>", update_name_list)

        name_label = tk.Label(vibor, text="Имя:", font=(Theme.FONT_FAMILY_UI, 10))
        name_label.pack(pady=5)

        name_combobox = ttk.Combobox(vibor, state="readonly", font=(Theme.FONT_FAMILY_UI, 10))
        name_combobox.pack(pady=5)
        name_combobox.bind("<<ComboboxSelected>>", update_patronymic_list)

        patronymic_label = tk.Label(vibor, text="Отчество:", font=(Theme.FONT_FAMILY_UI, 10))
        patronymic_label.pack(pady=5)

        patronymic_combobox = ttk.Combobox(vibor, state="readonly", font=(Theme.FONT_FAMILY_UI, 10))
        patronymic_combobox.pack(pady=5)

        calendar_label = tk.Label(vibor, text="Дата теста:", font=(Theme.FONT_FAMILY_UI, 10))
        calendar_label.pack(pady=5)

        calendar = DateEntry(
            vibor, width=12, background="darkblue", foreground="white", borderwidth=2
        )
        calendar.pack(pady=5)

        info_btn = ttk.Button(vibor, text="Приступить к тесту", command=clos)
        info_btn.pack(pady=10)


