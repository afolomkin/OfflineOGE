"""Auto-split from start.py (classes: StatisticsHubWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.toplevel_mixin import BaseWindow
from app.ui.theme import Theme
from app.ui.icons import (
    chart_bar,
    chart_line,
    person,
    users,
    star,
    clock,
    book,
    student,
    dynamics,
    exit_icon,
    report,
    theory,
    warning_icon,
)
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.core import settings_repo
from app.stats import ui_style
from app.stats.class_summary import ClassSummaryPanel
from app.stats.student_summary import StudentSummaryPanel
from app.stats.task_summary import TaskSummaryPanel
from app.stats.class_dynamics import ClassDynamicsPanel
from app.stats.theory import TheoryAnalysisPanel
from app.stats.theory import TheoryGraphPanel
from app.skills.class_panel import ClassSkillsPanel
from app.skills.student_panel import StudentSkillsPanel
from app.chat.teacher_messages import TeacherMessagesPanel
from app.editors.time_check import TimeCheckWindow
from app.stats.teacher_report import ClassProgressPanel
from app.stats.error_analysis import ErrorClusterPanel
from app.stats.fatigue_analysis import FatigueAnalysisPanel
from app.stats.pattern_analysis import PatternAnalysisPanel


class StatisticsHubWindow(BaseWindow):
    """Централизованное окно для доступа ко всем видам статистики."""

    def __init__(self, parent=None):
        """Инициализирует виджет и раскладывает UI."""
        super().__init__("Центр статистики", "1400x800", parent)
        self.window.minsize(1200, 700)
        Utils.maximize_window(self.window)
        self.current_content_frame = None
        self.active_button = None
        self._active_section = None
        self._create_widgets()


        self._show_class_stats()
        self._set_active_section("class_stats")

    def _create_widgets(self):
        """Создание элементов управления."""

        main_paned = tk.PanedWindow(
            self.window, orient=tk.HORIZONTAL, sashwidth=1, bg="#E2E8F0"
        )
        main_paned.pack(fill=BOTH, expand=True)

        # Чистая белая панель в стиле раздела «Администратор»:
        # белая поверхность, светло-синий hover и голубой активный пункт.
        sidebar_bg = "#FFFFFF"
        sidebar_border = "#E2E8F0"
        sidebar_text = "#334155"
        sidebar_muted = "#64748B"
        sidebar_section = "#64748B"
        sidebar_hover = "#F1F5F9"
        sidebar_active = "#DBEAFE"
        sidebar_active_hover = "#BFDBFE"
        sidebar_active_text = "#1D4ED8"
        sidebar_primary = "#2563EB"

        self._sidebar_bg = sidebar_bg
        self._sidebar_text = sidebar_text
        self._sidebar_hover = sidebar_hover
        self._sidebar_active = sidebar_active
        self._sidebar_active_hover = sidebar_active_hover
        self._sidebar_active_text = sidebar_active_text

        left_menu_frame = ctk.CTkFrame(
            main_paned,
            fg_color=sidebar_bg,
            border_width=1,
            border_color=sidebar_border,
            corner_radius=0,
            width=260,
        )
        main_paned.add(left_menu_frame, minsize=230)
        left_menu_frame.pack_propagate(False)

        # Шапка: значок, название и подпись.
        header = ctk.CTkFrame(
            left_menu_frame, fg_color=sidebar_bg, corner_radius=0
        )
        header.pack(fill="x", padx=16, pady=(18, 10))

        badge = ctk.CTkFrame(
            header,
            width=38,
            height=38,
            corner_radius=10,
            fg_color=sidebar_active,
        )
        badge.pack(side="left", padx=(0, 10))
        badge.pack_propagate(False)
        ctk.CTkLabel(
            badge,
            text="S",
            font=ctk.CTkFont(
                family=Theme.FONT_FAMILY_UI, size=16, weight="bold"
            ),
            text_color=sidebar_primary,
        ).pack(expand=True)

        title_col = ctk.CTkFrame(
            header, fg_color=sidebar_bg, corner_radius=0
        )
        title_col.pack(side="left", fill="y")
        ctk.CTkLabel(
            title_col,
            text="Статистика",
            font=ctk.CTkFont(
                family=Theme.FONT_FAMILY_UI, size=17, weight="bold"
            ),
            text_color="#0F172A",
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_col,
            text="Центр анализа",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=10),
            text_color=sidebar_muted,
            anchor="w",
        ).pack(anchor="w", pady=(1, 0))

        tk.Frame(left_menu_frame, bg=sidebar_border, height=1).pack(
            fill="x", padx=16, pady=(0, 6)
        )

        # «Выход» всегда закреплён внизу, прокручивается только меню.
        footer = ctk.CTkFrame(
            left_menu_frame, fg_color=sidebar_bg, corner_radius=0
        )
        footer.pack(side="bottom", fill="x", pady=(4, 12))
        tk.Frame(footer, bg=sidebar_border, height=1).pack(
            fill="x", padx=16, pady=(0, 6)
        )

        scroll_frame = ctk.CTkScrollableFrame(
            left_menu_frame,
            fg_color=sidebar_bg,
            corner_radius=0,
            scrollbar_fg_color=sidebar_bg,
            scrollbar_button_color="#CBD5E1",
            scrollbar_button_hover_color="#94A3B8",
        )
        scroll_frame.pack(fill="both", expand=True)

        sidebar = scroll_frame

        self._nav_buttons = {}
        self._icon_refs = []

        def add_section_label(text):
            """Добавляет заголовок группы пунктов."""
            tk.Label(
                sidebar,
                text=text.upper(),
                bg=sidebar_bg,
                fg=sidebar_section,
                font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                anchor="w",
            ).pack(fill="x", padx=20, pady=(14, 4))

        def add_divider():
            tk.Frame(sidebar, bg=sidebar_border, height=1).pack(
                fill="x", padx=16, pady=(6, 2)
            )

        def add_nav_button(
            name,
            text,
            command,
            icon=None,
            opens_window=False,
            parent=None,
        ):
            """Добавляет пункт меню с иконкой и hover/active-фоном."""
            image = None
            if icon is not None:
                try:
                    image = icon
                    self._icon_refs.append(image)
                except Exception:
                    image = None
            target = parent if parent is not None else sidebar
            btn = ctk.CTkButton(
                target,
                text=f"  {text}" + ("   ↗" if opens_window else ""),
                image=image,
                compound="left" if image is not None else "text",
                fg_color=sidebar_bg,
                hover_color=sidebar_hover,
                text_color=sidebar_text,
                height=42,
                corner_radius=10,
                border_width=0,
                border_spacing=0,
                anchor="w",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=13),
                command=command,
            )
            btn.pack(fill="x", padx=10, pady=2)
            self._nav_buttons[name] = btn
            return btn

        add_section_label("Основное")
        add_nav_button(
            "class_stats",
            "Статистика класса",
            lambda: self._navigate("class_stats", self._show_class_stats),
            icon=chart_bar(color="#2563EB"),
        )
        add_nav_button(
            "task_stats",
            "Статистика по заданиям",
            lambda: self._navigate("task_stats", self._show_task_stats),
            icon=chart_line(color="#0EA5E9"),
        )
        add_nav_button(
            "class_dynamics",
            "Динамика класса",
            lambda: self._navigate("class_dynamics", self._show_class_dynamics),
            icon=dynamics(color="#0EA5E9"),
        )

        add_divider()
        add_section_label("Ученики")
        add_nav_button(
            "individual",
            "Индивидуальный анализ",
            lambda: self._navigate("individual", self._show_individual_analysis),
            icon=person(color="#0EA5E9"),
        )
        add_nav_button(
            "student_skills",
            "Навыки ученика",
            lambda: self._navigate("student_skills", self._show_student_skills),
            icon=student(color="#10B981"),
        )
        add_nav_button(
            "class_skills",
            "Навыки класса",
            lambda: self._navigate("class_skills", self._show_class_skills),
            icon=users(color="#2563EB"),
        )

        add_divider()
        add_section_label("Теория")
        add_nav_button(
            "theory_analysis",
            "Анализ использования теории",
            lambda: self._navigate("theory_analysis", self._show_theory_analysis),
            icon=book(color="#8B5CF6"),
        )
        add_nav_button(
            "theory_graph",
            "График использования теории",
            lambda: self._navigate("theory_graph", self._show_theory_graph),
            icon=theory(color="#8B5CF6"),
        )

        add_divider()
        add_section_label("Прочее")
        add_nav_button(
            "time_check",
            "Проверка времени",
            self._show_time_check,
            icon=clock(color="#F59E0B"),
            opens_window=True,
        )

        add_divider()
        add_section_label("Учителю")
        add_nav_button(
            "teacher_report",
            "Прогресс класса",
            lambda: self._navigate("teacher_report", self._show_teacher_report),
            icon=report(color="#10B981"),
        )
        add_nav_button(
            "error_analysis",
            "Анализ ошибок",
            lambda: self._navigate("error_analysis", self._show_error_analysis),
            icon=warning_icon(color="#F97316"),
        )
        add_nav_button(
            "fatigue_analysis",
            "Анализ утомляемости",
            lambda: self._navigate("fatigue_analysis", self._show_fatigue_analysis),
            icon=chart_line(color="#F97316"),
        )
        add_nav_button(
            "pattern_analysis",
            "Паттерны решений",
            lambda: self._navigate("pattern_analysis", self._show_pattern_analysis),
            icon=dynamics(color="#8B5CF6"),
        )

        add_nav_button(
            "exit",
            "Выход",
            self.window.destroy,
            icon=exit_icon(color="#E11D48"),
            parent=footer,
        )

        self.content_container = Frame(main_paned, bg=ui_style.PAGE_BG)
        main_paned.add(self.content_container)

    def _navigate(self, name, command):
        """Подсвечивает активный пункт меню и открывает раздел."""
        self._set_active_section(name)
        command()

    def _set_active_section(self, name):
        """Подсветить активный пункт меню голубым прямоугольником."""
        self._active_section = name
        for section, button in self._nav_buttons.items():
            is_active = section == name
            try:
                button.configure(
                    fg_color=(
                        self._sidebar_active if is_active else self._sidebar_bg
                    ),
                    hover_color=(
                        self._sidebar_active_hover
                        if is_active
                        else self._sidebar_hover
                    ),
                    text_color=(
                        self._sidebar_active_text
                        if is_active
                        else self._sidebar_text
                    ),
                )
            except Exception:
                pass

    def _clear_content(self):
        """Очистить контейнер контента."""
        if self.current_content_frame is not None:
            self.current_content_frame.destroy()
            self.current_content_frame = None

    def _show_class_stats(self):
        """Показать статистику класса во фрейме."""
        self._clear_content()


        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassSummaryPanel(self.current_content_frame)

    def _show_class_dynamics(self):
        """Показать динамику класса с линейными графиками оценок."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassDynamicsPanel(self.current_content_frame)

    def _show_theory_analysis(self):
        """Показать анализ использования теории."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        TheoryAnalysisPanel(self.current_content_frame)

    def _show_theory_graph(self):
        """Показать график использования теории."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)

        TheoryGraphPanel(self.current_content_frame)

    def _show_task_stats(self):
        """Показать статистику по заданиям."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        TaskSummaryPanel(self.current_content_frame)

    def _show_individual_analysis(self):
        """Показать индивидуальный анализ."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        StudentSummaryPanel(self.current_content_frame)

    def _show_student_skills(self):
        """Показать навыки ученика."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        StudentSkillsPanel(self.current_content_frame)

    def _show_class_skills(self):
        """Показать навыки класса."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassSkillsPanel(self.current_content_frame)

    def _show_correspondence(self):
        """Показать переписку."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        TeacherMessagesPanel(self.current_content_frame)

    def _show_time_check(self):
        """Открыть окно «Проверка времени» поверх центра статистики."""
        TimeCheckWindow()

    def _show_teacher_report(self):
        """Показать отчёт учителю — прогресс класса."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ClassProgressPanel(self.current_content_frame)

    def _show_error_analysis(self):
        """Показать анализ ошибок — кластеризацию учеников."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)


        ErrorClusterPanel(self.current_content_frame)

    def _show_fatigue_analysis(self):
        """Показать анализ утомляемости — динамика времени и ошибок."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)

        FatigueAnalysisPanel(self.current_content_frame)

    def _show_pattern_analysis(self):
        """Показать анализ паттернов решений — повторяющиеся ошибки и аномалии времени."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)

        PatternAnalysisPanel(self.current_content_frame)

    def _show_analytics(self):
        """Показать аналитику."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)

        ui_style.page_header(
            self.current_content_frame,
            chart_bar,
            "Аналитика",
            "Расширенные отчёты по результатам обучения",
        )

        placeholder_card = ui_style.card(self.current_content_frame)
        placeholder_card.pack(fill=BOTH, expand=True, padx=12, pady=(0, 12))

        Label(
            placeholder_card,
            text="Здесь будет расширенная аналитика\n\n(В разработке)",
            font=(Theme.FONT_FAMILY_UI, 14),
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
            padx=50,
            pady=100,
        ).pack(fill=BOTH, expand=True)

    def _show_theory_settings(self):
        """Показать настройки доступа к теории."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)

        ui_style.page_header(
            self.current_content_frame,
            theory,
            "Настройки доступа к теории",
            "Уровень, с которого ученикам открываются подсказки",
        )

        theory_section = ui_style.card_ctk(self.current_content_frame)
        theory_section.pack(fill=BOTH, expand=True, padx=12, pady=(0, 12))


        current_level = self._read_theory_level()


        slider_container = ui_style.card_ctk(theory_section)
        slider_container.pack(pady=50, padx=50)


        self.theory_level_label = ctk.CTkLabel(
            slider_container,
            text=f"Текущий уровень: {current_level}",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=24, weight="bold"),
            text_color=ui_style.PRIMARY
        )
        self.theory_level_label.pack(pady=(30, 20))


        self.theory_slider = ctk.CTkSlider(
            slider_container,
            from_=-1,
            to=2,
            number_of_steps=3,
            width=500,
            height=25,
            button_color=ui_style.PRIMARY,
            button_hover_color=ui_style.PRIMARY_HOVER,
            progress_color=ui_style.PRIMARY_SOFT,
            fg_color=ui_style.BORDER,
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
                text_color=ui_style.MUTED
            )
            lbl.grid(row=0, column=i, padx=50)


        self.theory_description = ctk.CTkLabel(
            slider_container,
            text=self._get_level_description(current_level),
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15),
            text_color=ui_style.TEXT_SECONDARY,
            wraplength=600
        )
        self.theory_description.pack(pady=(20, 30))


        apply_button = ui_style.primary_button_ctk(
            slider_container,
            "Применить изменения",
            self._save_theory_level,
            width=250,
            height=42,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14, weight="bold"),
        )
        apply_button.pack(pady=(20, 40))

    def _show_admin_panel(self):
        """Показать панель администратора."""
        self._clear_content()
        self.current_content_frame = Frame(
            self.content_container, bg=ui_style.PAGE_BG
        )
        self.current_content_frame.pack(fill=BOTH, expand=True)

        ui_style.page_header(
            self.current_content_frame,
            star,
            "Панель администратора",
            "Дополнительные инструменты статистики",
        )


        buttons_frame = ui_style.card(self.current_content_frame)
        buttons_frame.pack(fill=BOTH, expand=True, padx=12, pady=(0, 12))


        correspondence_btn = ui_style.primary_button_ctk(
            buttons_frame,
            "Переписка с учениками",
            self._show_correspondence,
            width=300,
            height=64,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14, weight="bold"),
        )
        correspondence_btn.pack(pady=(40, 10))


        desc_label = Label(
            buttons_frame,
            text="Просмотр и управление перепиской с учениками",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=ui_style.SURFACE,
            fg=ui_style.MUTED,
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

