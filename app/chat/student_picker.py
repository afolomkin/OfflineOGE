"""Auto-split from start.py (classes: StudentPickerWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.toplevel_mixin import SafeCTkToplevelMixin
from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.messaging import MessageManager


class StudentPickerWindow(SafeCTkToplevelMixin):
    """Окно для выбора ученика для начала переписки."""

    def __init__(self, parent, callback):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.callback = callback
        self.filepath = _state.filepath
        self.students_data = []

        self.window = ctk.CTkToplevel(parent)
        self.window.title("Выбор ученика")
        self.window.geometry("800x600")

        self._init_safe_window()

        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        self._load_students()
        self._create_widgets()

    def _load_students(self):
        """Загрузка списка учеников из ucheniki.txt"""
        try:
            ucheniki_path = os.path.join(self.filepath, "ucheniki.txt")
            with open(ucheniki_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        try:
                            student_id = int(parts[6])
                            self.students_data.append({
                                'id': student_id,
                                'class': parts[0].strip(),
                                'lname': parts[1].strip(),
                                'fname': parts[2].strip(),
                                'och': parts[3].strip(),
                                'avg_score': parts[4].strip()
                            })
                        except (ValueError, IndexError):
                            continue
        except Exception as e:
            print(f"Ошибка загрузки учеников: {e}")

    def _create_widgets(self):
        """Создание виджетов окна"""

        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=60, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text="Выберите ученика для переписки",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=15)

        close_btn = ctk.CTkButton(
            header_frame,
            text="✕",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=20),
            command=self.window.destroy
        )
        close_btn.pack(side="right", padx=10, pady=10)


        filter_frame = ctk.CTkFrame(self.window, fg_color="#F5F5F5", height=80)
        filter_frame.pack(fill="x", padx=10, pady=10)
        filter_frame.pack_propagate(False)


        ctk.CTkLabel(
            filter_frame,
            text="Класс:",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#333333"
        ).pack(side="left", padx=(10, 5), pady=20)

        self.class_filter_var = ctk.StringVar(value="Все классы")
        classes = ["Все классы"] + sorted(list(set([s['class'] for s in self.students_data])))
        self.class_filter = ctk.CTkComboBox(
            filter_frame,
            variable=self.class_filter_var,
            values=classes,
            command=lambda _: self._filter_students(),
            width=150,
            height=35,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.class_filter.pack(side="left", padx=5, pady=20)


        ctk.CTkLabel(
            filter_frame,
            text="Поиск:",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#333333"
        ).pack(side="left", padx=(20, 5), pady=20)

        self.search_entry = ctk.CTkEntry(
            filter_frame,
            placeholder_text="Введите ФИО...",
            width=300,
            height=35,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.search_entry.pack(side="left", padx=5, pady=20)
        self.search_entry.bind("<KeyRelease>", lambda e: self._filter_students())


        self.students_frame = ctk.CTkScrollableFrame(
            self.window,
            fg_color="white"
        )
        self.students_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))


        self._filter_students()

    def _filter_students(self):
        """Фильтрация списка учеников"""
        for widget in self.students_frame.winfo_children():
            widget.destroy()

        search_text = self.search_entry.get().lower()
        class_filter = self.class_filter_var.get()


        filtered_students = []
        for student in self.students_data:

            if class_filter != "Все классы":
                if student['class'].strip() != class_filter.strip():
                    continue


            if search_text:
                fio = f"{student['lname']} {student['fname']} {student['och']}".lower()
                if search_text not in fio:
                    continue

            filtered_students.append(student)


        filtered_students.sort(key=lambda x: x['lname'])


        if not filtered_students:
            placeholder = ctk.CTkLabel(
                self.students_frame,
                text="Ничего не найдено",
                font=ctk.CTkFont(family="Segoe UI", size=14),
                text_color="#999999"
            )
            placeholder.pack(expand=True, pady=50)
        else:
            for student in filtered_students:
                self._create_student_item(student)

    def _create_student_item(self, student):
        """Создание элемента списка ученика"""

        student_frame = ctk.CTkFrame(
            self.students_frame,
            fg_color="#F9F9F9",
            corner_radius=8,
            border_width=1,
            border_color="#E0E0E0"
        )
        student_frame.pack(fill="x", padx=5, pady=5)


        inner_frame = ctk.CTkFrame(student_frame, fg_color="transparent")
        inner_frame.pack(fill="x", padx=15, pady=10)


        info_frame = ctk.CTkFrame(inner_frame, fg_color="transparent")
        info_frame.pack(side="left", fill="both", expand=True)


        fio = f"{student['lname']} {student['fname']} {student['och']}"
        fio_label = ctk.CTkLabel(
            info_frame,
            text=fio,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333",
            anchor="w"
        )
        fio_label.pack(anchor="w")


        details = f"Класс: {student['class']} | Средний балл: {student['avg_score']}"
        details_label = ctk.CTkLabel(
            info_frame,
            text=details,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#666666",
            anchor="w"
        )
        details_label.pack(anchor="w", pady=(5, 0))


        select_btn = ctk.CTkButton(
            inner_frame,
            text="Выбрать",
            width=120,
            height=40,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._select_student(student['id'])
        )
        select_btn.pack(side="right", padx=(10, 0))

    def _select_student(self, student_id):
        """Выбор ученика"""
        self.callback(student_id)
        self._on_closing()

