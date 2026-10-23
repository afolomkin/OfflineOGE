"""Auto-split from start.py (classes: TrainingWindow)."""

from app._deps import *  # noqa: F401,F403
from app.ui.theme import Theme
from app import _state

from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
from app.testing.adaptive_variant import build_adaptive_variant
from app.testing.oge_variant import OgeVariantWindow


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
            ay = _state.current_academic_year or None
            classes = {}
            for s in read_students_from_db(db_path, academic_year=ay):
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
                selected_images = build_adaptive_variant(
                    base_path=_state.filepath,
                    level=uch_level,
                    student_skills=student_skills,
                    db_path=db_path,
                )
                _state.pending_test_data = {
                    "student": [str(a), str(b), str(c), str(d), str(e), str(f)],
                    "images": selected_images,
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

