"""Auto-split from start.py (classes: StatisticsHubWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.toplevel_mixin import BaseWindow
from app.ui.theme import Theme
from app.ui.icons import chart_bar, chart_line, person, users, star, clock, book, student, dynamics, exit_icon, report
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.core import settings_repo
from qapp.stats.class_summary import ClassSummaryPanel
from qapp.stats.student_summary import StudentSummaryPanel
from qapp.stats.task_summary import TaskSummaryPanel
from qapp.stats.class_dynamics import ClassDynamicsPanel
from qapp.stats.theory import TheoryAnalysisPanel
from qapp.stats.theory import TheoryGraphPanel
from qapp.skills.class_panel import ClassSkillsPanel
from qapp.skills.student_panel import StudentSkillsPanel
from qapp.chat.teacher_messages import TeacherMessagesPanel
from qapp.editors.time_check import TimeCheckWindow
from qapp.stats.teacher_report import ClassProgressPanel
from qapp.stats.error_analysis import ErrorClusterPanel
from qapp.stats.fatigue_analysis import FatigueAnalysisPanel
from qapp.stats.pattern_analysis import PatternAnalysisPanel


class StatisticsHubWindow(BaseWindow):
    """Централизованное окно для доступа ко всем видам статистики."""

    def __init__(self, parent=None):
        """Инициализирует виджет и раскладывает UI."""
        super().__init__("Центр статистики", "1400x800", parent)
        self.window.minsize(1200, 700)
        Utils.maximize_window(self.window)
        self.current_content_frame = None
        self.active_button = None
        self._create_widgets()


        self._show_class_stats()

    def _create_widgets(self):
        """Создание элементов управления."""

        main_paned = tk.PanedWindow(self.window, orient=tk.HORIZONTAL, sashwidth=3)
        main_paned.pack(fill=BOTH, expand=True)

        sidebar_bg = "#1F1F1F"
        sidebar_hover = "#2D2D2D"
        sidebar_text = "#FFFFFF"
        sidebar_divider = "#2E2E2E"
        self._sidebar_indicator = "#60CDFF"

        left_menu_frame = ctk.CTkFrame(
            main_paned, fg_color=sidebar_bg, border_width=0, width=280
        )
        main_paned.add(left_menu_frame, minsize=250)
        left_menu_frame.pack_propagate(False)

        label_title = ctk.CTkLabel(
            left_menu_frame,
            text="Статистика",
            bg_color=sidebar_bg,
            text_color=sidebar_text,
            height=60,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=20, weight="bold"),
        )
        label_title.pack(side="top", fill="x", padx=0, pady=(20, 10))

        scroll_frame = ctk.CTkScrollableFrame(
            left_menu_frame, fg_color=sidebar_bg, border_width=0
        )
        scroll_frame.pack(side="top", fill="both", expand=True)

        button_height = 48

        def add_section_label(text):
            tk.Label(
                scroll_frame,
                text=text.upper(),
                bg=sidebar_bg,
                fg="#9CA3AF",
                font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                anchor="w",
            ).pack(fill="x", padx=20, pady=(14, 2))

        def add_divider():
            div = tk.Frame(scroll_frame, bg=sidebar_divider, height=1)
            div.pack(fill="x", padx=14, pady=4)

        self._icon_refs = []

        def add_nav_button(icon, text, command):
            btn_container = tk.Frame(scroll_frame, bg=sidebar_bg, height=button_height)
            btn_container.pack(fill="x", padx=0, pady=0)
            btn_container.pack_propagate(False)

            indicator = tk.Frame(btn_container, bg=sidebar_bg, width=4)
            indicator.pack(side="left", fill="y")

            kwargs = dict(
                text=f"  {text}",
                fg_color="transparent",
                hover_color=sidebar_hover,
                text_color=sidebar_text,
                height=button_height,
                corner_radius=0,
                anchor="w",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14, weight="normal"),
                command=command,
            )
            if icon is not None:
                try:
                    kwargs["image"] = icon
                    self._icon_refs.append(icon)
                except Exception:
                    pass
            btn = ctk.CTkButton(btn_container, **kwargs)
            btn.pack(side="left", fill="both", expand=True)
            return btn, indicator

        self.menu_buttons = []
        self.menu_indicators = []

        add_section_label("Основное")
        for icon_fn, text, cmd in [
            (chart_bar, "Статистика класса", self._show_class_stats),
            (chart_line, "Статистика по заданиям", self._show_task_stats),
            (dynamics, "Динамика класса", self._show_class_dynamics),
        ]:
            btn, ind = add_nav_button(icon_fn(), text, cmd)
            self.menu_buttons.append(btn)
            self.menu_indicators.append(ind)

        add_divider()
        add_section_label("Ученики")
        for icon_fn, text, cmd in [
            (person, "Индивидуальный анализ", self._show_individual_analysis),
            (student, "Навыки ученика", self._show_student_skills),
            (users, "Навыки класса", self._show_class_skills),
        ]:
            btn, ind = add_nav_button(icon_fn(), text, cmd)
            self.menu_buttons.append(btn)
            self.menu_indicators.append(ind)

        add_divider()
        add_section_label("Теория")
        for icon_fn, text, cmd in [
            (book, "Анализ использования теории", self._show_theory_analysis),
            (chart_line, "График использования теории", self._show_theory_graph),
        ]:
            btn, ind = add_nav_button(icon_fn(), text, cmd)
            self.menu_buttons.append(btn)
            self.menu_indicators.append(ind)

        add_divider()
        add_section_label("Прочее")
        btn, ind = add_nav_button(clock(), "Проверка времени", self._show_time_check)
        self.menu_buttons.append(btn)
        self.menu_indicators.append(ind)

        add_divider()
        add_section_label("Учителю")
        btn, ind = add_nav_button(report(), "Прогресс класса", self._show_teacher_report)
        self.menu_buttons.append(btn)
        self.menu_indicators.append(ind)

        btn, ind = add_nav_button(users(), "Анализ ошибок", self._show_error_analysis)
        self.menu_buttons.append(btn)
        self.menu_indicators.append(ind)

        btn, ind = add_nav_button(chart_line(), "Анализ утомляемости", self._show_fatigue_analysis)
        self.menu_buttons.append(btn)
        self.menu_indicators.append(ind)

        btn, ind = add_nav_button(dynamics(), "Паттерны решений", self._show_pattern_analysis)
        self.menu_buttons.append(btn)
        self.menu_indicators.append(ind)

        add_divider()
        _exit_icon = exit_icon()
        self._icon_refs.append(_exit_icon)
        ctk.CTkButton(
            left_menu_frame,
            text="  Выход",
            image=_exit_icon,
            fg_color="transparent",
            hover_color=sidebar_hover,
            text_color=sidebar_text,
            height=button_height,
            corner_radius=0,
            anchor="w",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14, weight="normal"),
            command=self.window.destroy,
        ).pack(side="bottom", padx=0, pady=(4, 0), fill="x")

        self.content_container = Frame(main_paned, bg="white")
        main_paned.add(self.content_container)

    def _on_menu_click(self, command, button, indicator):
        """Обработка клика по кнопке меню."""

        for ind in self.menu_indicators:
            ind.configure(bg="#1F1F1F")


        if indicator:
            indicator.configure(bg=self._sidebar_indicator)


        command()

    def _clear_content(self):
        """Очистить контейнер контента."""
        if self.current_content_frame is not None:
            self.current_content_frame.destroy()
            self.current_content_frame = None

    def _show_class_stats(self):
        """Показать статистику класса во фрейме."""
        self._clear_content()


        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassSummaryPanel(self.current_content_frame)

    def _show_class_dynamics(self):
        """Показать динамику класса с линейными графиками оценок."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassDynamicsPanel(self.current_content_frame)

    def _show_theory_analysis(self):
        """Показать анализ использования теории."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        TheoryAnalysisPanel(self.current_content_frame)

    def _show_theory_graph(self):
        """Показать график использования теории."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        TheoryGraphPanel(self.current_content_frame)

    def _show_task_stats(self):
        """Показать статистику по заданиям."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        TaskSummaryPanel(self.current_content_frame)

    def _show_individual_analysis(self):
        """Показать индивидуальный анализ."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        StudentSummaryPanel(self.current_content_frame)

    def _show_student_skills(self):
        """Показать навыки ученика."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        StudentSkillsPanel(self.current_content_frame)

    def _show_class_skills(self):
        """Показать навыки класса."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassSkillsPanel(self.current_content_frame)

    def _show_correspondence(self):
        """Показать переписку."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        TeacherMessagesPanel(self.current_content_frame)

    def _show_time_check(self):
        """Открыть окно «Проверка времени» поверх центра статистики."""
        TimeCheckWindow()

    def _show_teacher_report(self):
        """Показать отчёт учителю — прогресс класса."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassProgressPanel(self.current_content_frame)

    def _show_error_analysis(self):
        """Показать анализ ошибок — кластеризацию учеников."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ErrorClusterPanel(self.current_content_frame)

    def _show_fatigue_analysis(self):
        """Показать анализ утомляемости — динамика времени и ошибок."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        FatigueAnalysisPanel(self.current_content_frame)

    def _show_pattern_analysis(self):
        """Показать анализ паттернов решений — повторяющиеся ошибки и аномалии времени."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        PatternAnalysisPanel(self.current_content_frame)

    def _show_analytics(self):
        """Показать аналитику."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="📊 Аналитика",
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))

        placeholder = Label(
            self.current_content_frame,
            text="Здесь будет расширенная аналитика\n\n(В разработке)",
            font=(Theme.FONT_FAMILY_UI, 14),
            bg="#f8f9fa",
            fg="#6c757d",
            padx=50,
            pady=100,
        )
        placeholder.pack(fill=BOTH, expand=True, padx=20, pady=20)

    def _show_theory_settings(self):
        """Показать настройки доступа к теории."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="⚙️ Настройки доступа к теории",
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))


        theory_section = ctk.CTkFrame(
            self.current_content_frame,
            fg_color="#f8f9fa",
            corner_radius=15
        )
        theory_section.pack(fill=BOTH, expand=True, padx=20, pady=20)


        current_level = self._read_theory_level()


        slider_container = ctk.CTkFrame(theory_section, fg_color="white", corner_radius=10)
        slider_container.pack(pady=50, padx=50)


        self.theory_level_label = ctk.CTkLabel(
            slider_container,
            text=f"Текущий уровень: {current_level}",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=24, weight="bold"),
            text_color=Theme.PRIMARY
        )
        self.theory_level_label.pack(pady=(30, 20))


        self.theory_slider = ctk.CTkSlider(
            slider_container,
            from_=-1,
            to=2,
            number_of_steps=3,
            width=500,
            height=25,
            button_color=Theme.PRIMARY,
            button_hover_color=Theme.PRIMARY_PRESSED,
            progress_color="#64B5F6",
            fg_color=Theme.PRIMARY_LIGHT,
            command=self._on_theory_slider_change
        )
        self.theory_slider.set(current_level)
        self.theory_slider.pack(pady=30, padx=50)


        labels_frame = ctk.CTkFrame(slider_container, fg_color="transparent")
        labels_frame.pack(pady=(0, 20))

        label_positions = [
            ("-1", "Отключено"),
            ("0", "Уровень 0"),
            ("1", "Уровень 1"),
            ("2", "Уровень 2")
        ]

        for i, (val, text) in enumerate(label_positions):
            lbl = ctk.CTkLabel(
                labels_frame,
                text=text,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12, weight="bold"),
                text_color="#6c757d"
            )
            lbl.grid(row=0, column=i, padx=50)


        self.theory_description = ctk.CTkLabel(
            slider_container,
            text=self._get_level_description(current_level),
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15),
            text_color="#495057",
            wraplength=600
        )
        self.theory_description.pack(pady=(20, 30))


        apply_button = ctk.CTkButton(
            slider_container,
            text="Применить изменения",
            width=250,
            height=50,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            fg_color="#28a745",
            hover_color=Theme.SUCCESS_HOVER,
            corner_radius=10,
            command=self._save_theory_level
        )
        apply_button.pack(pady=(20, 40))

    def _show_admin_panel(self):
        """Показать панель администратора."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="Панель администратора",
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))


        buttons_frame = Frame(self.current_content_frame, bg="white")
        buttons_frame.pack(fill=BOTH, expand=True, padx=40, pady=40)


        correspondence_btn = ctk.CTkButton(
            buttons_frame,
            text="Переписка с учениками",
            width=300,
            height=80,
            fg_color=Theme.PRIMARY,
            hover_color=Theme.PRIMARY_PRESSED,
            text_color="white",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            corner_radius=10,
            command=self._show_correspondence
        )
        correspondence_btn.pack(pady=10)


        desc_label = Label(
            buttons_frame,
            text="Просмотр и управление перепиской с учениками",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg="white",
            fg=Theme.TEXT_TERTIARY,
        )
        desc_label.pack(pady=(0, 30))

    def _read_theory_level(self):
        """Читает текущий уровень доступа к теории из таблицы ``settings``."""
        try:
            return settings_repo.get_int_setting(_state.filepath, "theory_perm_level", 1)
        except Exception as e:
            print(f"Ошибка чтения уровня теории: {e}")
            return 1

    def _get_level_description(self, level):
        """Возвращает описание уровня доступа."""
        descriptions = {
            -1: "📛 Теория отключена для всех студентов",
            0: "📚 Доступ только для уровня 0 (средний балл ≤ 4.0)",
            1: "📖 Доступ для уровней 0-1 (средний балл ≤ 4.5)",
            2: "📗 Доступ для всех уровней (все студенты)"
        }
        return descriptions.get(int(level), "Неизвестный уровень")

    def _on_theory_slider_change(self, value):
        """Обработчик изменения слайдера."""
        level = int(round(value))
        self.theory_level_label.configure(text=f"Текущий уровень: {level}")
        self.theory_description.configure(text=self._get_level_description(level))

    def _save_theory_level(self):
        """Сохраняет новый уровень доступа к теории."""
        try:
            new_level = int(round(self.theory_slider.get()))
            old_level = self._read_theory_level()


            settings_repo.set_setting(_state.filepath, "theory_perm_level", new_level)


            _state.utils.filelog(f"Изменен уровень доступа к теории: {old_level} → {new_level}")


            messagebox.showinfo(
                "Успешно",
                f"Уровень доступа к теории изменен на {new_level}\n\n{self._get_level_description(new_level)}"
            )

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить настройки:\n{e}")
            print(f"Ошибка сохранения уровня теории: {e}")

