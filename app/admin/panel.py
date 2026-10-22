"""Auto-split from start.py (classes: AdminPanelWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.core import test_history_repo
from app.core import settings_repo
from app.core.tasks_repository import (
    get_answer_map,
    resolve_existing_task_path,
)
from app.ui import icons as ui_icons
from app.core.messaging import MessageManager
from app.skills.labeler import SkillLabeler
from app.skills.reports import SkillReports
from app.skills.class_panel import ClassSkillsPanel
from app.skills.dynamics import SkillDynamicsWindow
from app.skills.analytics import SkillAnalyticsWindow
from app.chat.student_picker import StudentPickerWindow
from app.chat.teacher_messages import TeacherMessagesPanel
from app.chat.student_chat import StudentChatWindow
from app.editors.students_editor import StudentsEditorWindow
from app.editors.time_check import TimeCheckWindow
from app.editors.tasks_editor_panel import TasksEditorPanel
from app.skills.usage_report import SkillsUsageReportPanel
from app.skills.low_coverage import LowCoverageSkillsReportPanel
from app.skills.priority_panel import SkillPriorityPanel
from app.skills.task_list import TaskListWindow
from app.skills.student_panel import StudentSkillsPanel
from app.admin.level_recalc import LevelRecalcPanel
from app.admin.level_reset import LevelResetPanel
from app.testing.oge_variant import OgeVariantWindow
from app.testing.training import TrainingWindow
from app.stats.hub import StatisticsHubWindow
from app.stats.theory_report import TheoryUsageReportPanel
from app.admin.drafts_panel import DraftsListPanel
from app.testing.draft_review import DraftReviewWindow


class AdminPanelWindow:
    """Полное администраторское окно: настройки, навыки, экспорт, управление БД, отчёты для учителя."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""
        class PasswordDialog:
            """PasswordDialog."""
            def __init__(self, parent):
                """Инициализирует виджет и раскладывает UI."""
                self.parent = parent
                self.result = None

                self.top = tk.Toplevel(parent)
                self.top.title("")
                self.top.overrideredirect(True)
                self.top.resizable(False, False)
                self.top.attributes("-topmost", True)
                self.top.attributes("-alpha", 0.0)

                w, h = 380, 220
                sw = parent.winfo_screenwidth()
                sh = parent.winfo_screenheight()
                self.top.geometry(f"{w}x{h}+{sw//2-w//2}+{sh//2-h//2}")

                self.top.protocol("WM_DELETE_WINDOW", self.cancel)

                # ---- outer frame (acts as shadow border) ----
                outer = tk.Frame(self.top, bg=Theme.BORDER, bd=0)
                outer.pack(fill=tk.BOTH, expand=True)

                inner = tk.Frame(outer, bg=Theme.BG_PANEL, bd=0)
                inner.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

                # ---- draggable header ----
                header = tk.Frame(inner, bg=Theme.PRIMARY, height=52)
                header.pack(fill=tk.X)
                header.pack_propagate(False)

                self._drag_data = {"x": 0, "y": 0}
                header.bind("<Button-1>", self._drag_start)
                header.bind("<B1-Motion>", self._drag_move)

                tk.Label(
                    header,
                    text="🔐  Панель администратора",
                    font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                    bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY,
                ).place(relx=0.5, rely=0.5, anchor=tk.CENTER)

                # ---- body ----
                body = tk.Frame(inner, bg=Theme.BG_PANEL)
                body.pack(fill=tk.BOTH, expand=True, padx=28, pady=(20, 14))

                tk.Label(
                    body,
                    text="Введите пароль для доступа:",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY,
                ).pack(anchor=tk.W)

                self.password_entry = ttk.Entry(
                    body, font=(Theme.FONT_FAMILY_UI, 12), show="*"
                )
                self.password_entry.pack(fill=tk.X, pady=(6, 18))
                self.password_entry.bind("<Return>", self.check_password)

                # Linux Cyrillic workaround
                if Theme.IS_LINUX:
                    def _on_key_press(event):
                        _state.utils.filelog(
                            f"Key press char (PasswordDialog): {event.char!r} | Keycode: {event.keycode} | Keysym: {event.keysym!r}"
                        )
                        char_to_insert = None
                        if event.char and event.char.isprintable():
                            char_to_insert = event.char
                        elif event.keysym in _state.CYRILLIC_KEYSYM_TO_CHAR:
                            char_to_insert = _state.CYRILLIC_KEYSYM_TO_CHAR[event.keysym]
                        if char_to_insert:
                            event.widget.insert(tk.INSERT, char_to_insert)
                            return "break"
                    self.password_entry.bind("<KeyPress>", _on_key_press)

                # ---- buttons ----
                btn_fr = tk.Frame(body, bg=Theme.BG_PANEL)
                btn_fr.pack(fill=tk.X)

                ttk.Button(
                    btn_fr, text="Отмена", command=self.cancel, style="TButton"
                ).pack(side=tk.RIGHT, padx=(6, 0))

                ttk.Button(
                    btn_fr, text="Войти", command=self.check_password, style="Accent.TButton"
                ).pack(side=tk.RIGHT)

                # ---- focus + grab ----
                self.top.update_idletasks()
                Utils.safe_grab_set(self.top)
                self.top.focus_set()
                self.password_entry.focus()

                # ---- fade-in ----
                self._fade_in()

                self.parent.wait_window(self.top)

            def _fade_in(self):
                alpha = self.top.attributes("-alpha")
                if alpha < 1.0:
                    alpha = min(alpha + 0.1, 1.0)
                    self.top.attributes("-alpha", alpha)
                    self.top.after(25, self._fade_in)

            def _drag_start(self, event):
                self._drag_data["x"] = event.x
                self._drag_data["y"] = event.y

            def _drag_move(self, event):
                dx = event.x - self._drag_data["x"]
                dy = event.y - self._drag_data["y"]
                x = self.top.winfo_x() + dx
                y = self.top.winfo_y() + dy
                self.top.geometry(f"+{x}+{y}")

            def check_password(self, event=None):
                """Проверяет пароль администратора из таблицы ``settings``."""
                expected = settings_repo.get_admin_password()
                if self.password_entry.get().strip() == expected:
                    self.result = True
                    self.top.destroy()
                else:
                    messagebox.showerror(
                        "Ошибка", "Неверный пароль", parent=self.top
                    )
                    self.password_entry.delete(0, tk.END)
                    self.password_entry.focus()

            def cancel(self):
                """Cancel."""
                self.result = False
                self.top.destroy()

        class RecordEditor:
            """RecordEditor."""
            def __init__(self, root):
                """Инициализирует виджет и раскладывает UI."""
                self.root = root
                self.root.title("Записи тестирований")
                Utils.maximize_window(self.root)

                self.filepath = _state.filepath
                # Новый путь из настроек применяется только после перезапуска,
                # но до него показываем его в поле «Путь к данным».
                self._pending_data_path = None

                self.db_path = os.path.join(self.filepath, "database.db")
                self.records = []
                self.current_record_index = -1
                self.edited = False
                self.delimiter = "|"
                self.current_academic_year = getattr(_state, "current_academic_year", "") or ""

                self.computer_colors = [
                    "#FFE6E6",
                    "#E6F3FF",
                    "#E6FFE6",
                    "#FFF9E6",
                    "#F0E6FF",
                    "#FFE6F5",
                    "#E6FFFF",
                    "#FFE6CC",
                    "#F5F5DC",
                    "#E6E6FA",
                    "#FFE4E1",
                    "#E0FFE0",
                ]
                self.computer_tags = {}

                self.create_widgets()
                self.load_records()
                self.configure_computer_tags()
                if self.current_academic_year:
                    self.apply_filter()
                else:
                    self.update_display()

            def detect_encoding(self, filename):
                """Detect encoding."""
                with open(filename, "rb") as f:
                    rawdata = f.read(1024)
                return chardet.detect(rawdata)["encoding"]

            def load_records(self):
                """Загружает records."""
                self.records = []
                try:
                    for line in test_history_repo.iter_legacy_lines(self.db_path):
                        record = [
                            field.strip()
                            for field in line.strip().split(self.delimiter)
                        ]
                        if record:
                            self.records.append(record)
                except Exception as e:
                    messagebox.showerror(
                        "Ошибка", f"Не удалось загрузить test_history: {str(e)}"
                    )
                self._session_cache = {}
                self._task_answer_map = None
                try:
                    self._refresh_filter_options()
                except Exception:
                    pass

            def configure_computer_tags(self):
                """Настраивает теги для каждого уникального имени компьютера"""
                computer_names = set()
                for record in self.records:
                    if len(record) > 49:
                        comp_name = record[49].strip()
                        if comp_name:
                            computer_names.add(comp_name)


                for idx, comp_name in enumerate(sorted(computer_names)):
                    tag_name = f"comp_{idx}"
                    color = self.computer_colors[idx % len(self.computer_colors)]
                    self.tree.tag_configure(tag_name, background=color)
                    self.computer_tags[comp_name] = tag_name

            def toggle_block(self):
                """Переключает block."""
                if self.current_record_index == -1:
                    return

                record = self.records[self.current_record_index]
                if record[0].startswith("#"):
                    record[0] = record[0].lstrip("#")
                    messagebox.showinfo("Инфо", "Запись разблокирована")
                else:
                    record[0] = "#" + record[0]
                    messagebox.showinfo(
                        "Инфо", "Запись заблокирована (не учитывается в статистике)"
                    )

                self.edited = True
                self.save_btn.config(state=tk.NORMAL)
                self._session_cache.clear()
                self.update_display()
                self._reselect_current_record()

            def create_widgets(self):
                """Создаёт widgets."""

                main_paned = tk.PanedWindow(
                    self.root, orient=tk.HORIZONTAL, sashwidth=1, bg="#E2E8F0"
                )
                main_paned.pack(fill=tk.BOTH, expand=True)

                # Чистая белая панель в стиле раздела «Настройка»:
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

                sidebar = ctk.CTkFrame(
                    main_paned,
                    fg_color=sidebar_bg,
                    border_width=1,
                    border_color=sidebar_border,
                    corner_radius=0,
                    width=260,
                )
                main_paned.add(sidebar, minsize=230)
                sidebar.pack_propagate(False)

                # Шапка: значок, название и подпись.
                header = ctk.CTkFrame(
                    sidebar, fg_color=sidebar_bg, corner_radius=0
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
                    text="A",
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
                    text="Администратор",
                    font=ctk.CTkFont(
                        family=Theme.FONT_FAMILY_UI, size=17, weight="bold"
                    ),
                    text_color="#0F172A",
                    anchor="w",
                ).pack(anchor="w")
                ctk.CTkLabel(
                    title_col,
                    text="Панель управления",
                    font=ctk.CTkFont(
                        family=Theme.FONT_FAMILY_UI, size=10
                    ),
                    text_color=sidebar_muted,
                    anchor="w",
                ).pack(anchor="w", pady=(1, 0))

                tk.Frame(
                    sidebar, bg=sidebar_border, height=1
                ).pack(fill="x", padx=16, pady=(0, 6))

                nav_scroll = ctk.CTkScrollableFrame(
                    sidebar,
                    fg_color=sidebar_bg,
                    corner_radius=0,
                    scrollbar_fg_color=sidebar_bg,
                    scrollbar_button_color="#CBD5E1",
                    scrollbar_button_hover_color="#94A3B8",
                )
                nav_scroll.pack(fill="both", expand=True)

                sidebar = nav_scroll

                self._nav_buttons = {}
                self._nav_icon_refs = []
                self._active_section = None
                self._other_view = None
                self._students_panel = None
                self._skills_labeler_panel = None
                self._tasks_editor_panel = None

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
                    tk.Frame(
                        sidebar, bg=sidebar_border, height=1
                    ).pack(fill="x", padx=16, pady=(6, 2))

                def add_nav_button(
                    name, text, command, opens_window=False, icon=None
                ):
                    """Добавляет пункт меню с иконкой и hover/active-фоном."""
                    image = None
                    if icon is not None:
                        try:
                            image = icon
                            self._nav_icon_refs.append(image)
                        except Exception:
                            image = None
                    btn = ctk.CTkButton(
                        sidebar,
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
                        font=ctk.CTkFont(
                            family=Theme.FONT_FAMILY_UI, size=13
                        ),
                        command=command,
                    )
                    btn.pack(fill="x", padx=10, pady=2)
                    self._nav_buttons[name] = btn

                add_section_label("Основные")
                add_nav_button(
                    "records",
                    "Записи",
                    self._show_records_view,
                    icon=ui_icons.task_list(color="#2563EB"),
                )
                add_nav_button(
                    "students",
                    "Пользователи",
                    self._show_students_view,
                    icon=ui_icons.users(color="#0EA5E9"),
                )
                add_nav_button(
                    "drafts",
                    "Черновики решений",
                    self._show_drafts_view,
                    icon=ui_icons.edit_icon(color="#8B5CF6"),
                )

                add_divider()
                add_section_label("Навыки")
                add_nav_button(
                    "skills",
                    "Навыки ученика",
                    self._show_skills_panel_view,
                    icon=ui_icons.star(color="#F59E0B"),
                )
                add_nav_button(
                    "skills_report",
                    "Отчёт навыков",
                    self._show_skills_usage_view,
                    icon=ui_icons.report(color="#10B981"),
                )
                add_nav_button(
                    "problem_skills",
                    "Проблемные навыки",
                    self._show_low_coverage_view,
                    icon=ui_icons.warning_icon(color="#F97316"),
                )
                add_nav_button(
                    "priority_skills",
                    "Приоритеты навыков",
                    self._show_priority_panel_view,
                    icon=ui_icons.star(color="#F59E0B"),
                )

                add_divider()
                add_section_label("Аналитика")
                add_nav_button(
                    "dynamics",
                    "Динамика",
                    self._show_dynamics_view,
                    icon=ui_icons.dynamics(color="#0EA5E9"),
                )
                add_nav_button(
                    "analytics",
                    "Аналитика навыков",
                    self._show_analytics_view,
                    icon=ui_icons.chart_bar(color="#2563EB"),
                )
                add_nav_button(
                    "theory_report",
                    "Отчёт по теории",
                    self._show_theory_report_view,
                    icon=ui_icons.theory(color="#8B5CF6"),
                )

                add_divider()
                add_section_label("Прочее")
                add_nav_button(
                    "messages",
                    "Переписка",
                    self._show_correspondence_view,
                    icon=ui_icons.message(color="#06B6D4"),
                )
                add_nav_button(
                    "skill_labeler",
                    "Редактор навыков",
                    self._show_skill_labeler_view,
                    icon=ui_icons.edit_icon(color="#8B5CF6"),
                )
                add_nav_button(
                    "answers_editor",
                    "Задания для тестов",
                    self._show_tasks_editor_view,
                    icon=ui_icons.book(color="#0EA5E9"),
                )
                add_nav_button(
                    "level_recalc",
                    "Корректировка уровней",
                    self._show_level_recalc_view,
                    icon=ui_icons.settings_icon(color="#2563EB"),
                )
                add_nav_button(
                    "level_reset",
                    "Сброс к эталону",
                    self._show_level_reset_view,
                    icon=ui_icons.refresh(color="#64748B"),
                )
                add_nav_button(
                    "settings",
                    "Настройка",
                    self._show_settings_view,
                    icon=ui_icons.settings_icon(color="#64748B"),
                )

                add_divider()
                add_nav_button(
                    "exit",
                    "Выход",
                    self.exit_app,
                    icon=ui_icons.exit_icon(color="#E11D48"),
                )
                self.exit_btn = self._nav_buttons["exit"]


                self.content_container = tk.Frame(main_paned, bg=Theme.BG_BASE)
                main_paned.add(self.content_container)


                self.records_workspace = tk.Frame(
                    self.content_container, bg=Theme.BG_BASE
                )

                # Палитра рабочей области «Записи» — как в разделе «Настройка»:
                # светло-сиреневый фон, белые карточки, синий акцент.
                record_bg = "#EEF2FF"
                record_surface = "#FFFFFF"
                record_border = "#E2E8F0"
                record_text = "#0F172A"
                record_muted = "#64748B"
                record_primary = "#2563EB"
                record_primary_hover = "#1D4ED8"
                record_primary_soft = "#DBEAFE"
                record_pale = "#EFF6FF"
                record_danger = "#E11D48"

                def record_button(
                    parent,
                    text,
                    command,
                    primary=False,
                    danger=False,
                    compact=False,
                ):
                    """Единый стиль кнопок рабочей области «Записи»."""
                    bg = record_primary if primary else record_surface
                    fg = "white" if primary else (
                        record_danger if danger else record_text
                    )
                    active_bg = (
                        record_primary_hover if primary else record_pale
                    )
                    active_fg = "white" if primary else (
                        record_danger if danger else record_primary
                    )
                    btn = tk.Button(
                        parent,
                        text=text,
                        command=command,
                        bg=bg,
                        fg=fg,
                        activebackground=active_bg,
                        activeforeground=active_fg,
                        disabledforeground="#94A3B8",
                        relief="flat",
                        bd=0,
                        cursor="hand2",
                        padx=10 if compact else 14,
                        pady=5 if compact else 7,
                        font=(
                            Theme.FONT_FAMILY_UI,
                            9 if compact else 10,
                            "bold" if primary else "normal",
                        ),
                    )
                    return btn

                # ---- Шапка раздела ----
                header_card = tk.Frame(
                    self.records_workspace,
                    bg=record_surface,
                    highlightbackground=record_border,
                    highlightthickness=1,
                )
                header_card.pack(fill="x", padx=12, pady=(12, 8))

                header_inner = tk.Frame(header_card, bg=record_surface)
                header_inner.pack(fill="x", padx=16, pady=12)

                header_icon = ctk.CTkFrame(
                    header_inner,
                    width=44,
                    height=44,
                    corner_radius=12,
                    fg_color=record_primary_soft,
                )
                header_icon.pack(side="left", padx=(0, 12))
                header_icon.pack_propagate(False)
                self._records_icon_ref = ui_icons.task_list(
                    color=record_primary
                )
                ctk.CTkLabel(
                    header_icon,
                    text="",
                    image=self._records_icon_ref,
                ).pack(expand=True)

                header_title = tk.Frame(header_inner, bg=record_surface)
                header_title.pack(side="left", fill="y")
                tk.Label(
                    header_title,
                    text="Записи тестирований",
                    bg=record_surface,
                    fg=record_text,
                    font=(Theme.FONT_FAMILY_UI, 17, "bold"),
                    anchor="w",
                ).pack(anchor="w")
                tk.Label(
                    header_title,
                    text="Попытки учеников, задания, ответы и черновики",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9),
                    anchor="w",
                ).pack(anchor="w", pady=(2, 0))

                header_summary = tk.Frame(header_inner, bg=record_surface)
                header_summary.pack(side="right", fill="y")

                def add_summary_chip(title):
                    chip = tk.Frame(
                        header_summary,
                        bg=record_pale,
                        highlightbackground=record_primary_soft,
                        highlightthickness=1,
                    )
                    chip.pack(side="left", padx=(0, 6))
                    value = tk.Label(
                        chip,
                        text="0",
                        bg=record_pale,
                        fg=record_primary,
                        font=(Theme.FONT_FAMILY_UI, 14, "bold"),
                    )
                    value.pack(anchor="w", padx=10, pady=(5, 0))
                    tk.Label(
                        chip,
                        text=title,
                        bg=record_pale,
                        fg=record_muted,
                        font=(Theme.FONT_FAMILY_UI, 8),
                    ).pack(anchor="w", padx=10, pady=(0, 5))
                    return value

                self.summary_total_label = add_summary_chip("Всего")
                self.summary_visible_label = add_summary_chip("Показано")
                self.summary_avg_label = add_summary_chip("Средний балл")
                self.summary_problem_label = add_summary_chip("Проблемные")

                self.save_btn = record_button(
                    header_summary,
                    "💾 Сохранить",
                    self.save_to_file,
                    primary=True,
                )
                self.save_btn.pack(side="left", padx=(8, 0))
                self.save_btn.config(state=tk.DISABLED)

                # ---- Фильтры и действия ----
                toolbar_card = tk.Frame(
                    self.records_workspace,
                    bg=record_surface,
                    highlightbackground=record_border,
                    highlightthickness=1,
                )
                toolbar_card.pack(fill="x", padx=12, pady=(0, 8))

                filters = tk.Frame(toolbar_card, bg=record_surface)
                filters.pack(fill="x", padx=12, pady=(9, 4))

                tk.Label(
                    filters,
                    text="Поиск:",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                ).pack(side="left", padx=(0, 5))
                self.search_var = tk.StringVar()
                self.search_entry = ttk.Entry(
                    filters, textvariable=self.search_var, width=30
                )
                self.search_entry.pack(side="left", padx=(0, 12))
                self.search_entry.bind(
                    "<KeyRelease>", self._schedule_filter
                )

                tk.Label(
                    filters,
                    text="Класс:",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                ).pack(side="left", padx=(0, 5))
                self.class_filter = ttk.Combobox(
                    filters, state="readonly", width=10
                )
                self.class_filter.set("Все")
                self.class_filter.pack(side="left", padx=(0, 12))
                self.class_filter.bind(
                    "<<ComboboxSelected>>", lambda e: self.apply_filter()
                )

                tk.Label(
                    filters,
                    text="Учебный год:",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                ).pack(side="left", padx=(0, 5))
                self.year_filter = ttk.Combobox(
                    filters, state="readonly", width=12
                )
                self.year_filter.set("Все")
                self.year_filter.pack(side="left", padx=(0, 12))
                self.year_filter.bind(
                    "<<ComboboxSelected>>", lambda e: self.apply_filter()
                )

                self.problem_var = tk.BooleanVar(value=False)
                self.problem_check = tk.Checkbutton(
                    filters,
                    text="Только проблемные",
                    variable=self.problem_var,
                    command=self.apply_filter,
                    bg=record_surface,
                    fg=record_text,
                    activebackground=record_surface,
                    activeforeground=record_primary,
                    selectcolor=record_surface,
                    font=(Theme.FONT_FAMILY_UI, 9),
                    bd=0,
                    highlightthickness=0,
                )
                self.problem_check.pack(side="left", padx=(0, 12))

                clear_btn = record_button(
                    filters, "↺ Сбросить", self.clear_filter, compact=True
                )
                clear_btn.pack(side="right")

                actions = tk.Frame(toolbar_card, bg=record_surface)
                actions.pack(fill="x", padx=12, pady=(0, 9))

                tk.Label(
                    actions,
                    text="Ctrl+S — сохранить · Ctrl+F — поиск · F5 — обновить",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 8),
                ).pack(side="left")

                self.recalc_btn = record_button(
                    actions,
                    "🔄 Пересчитать ср. балл",
                    self._recalculate_averages,
                    compact=True,
                )
                self.recalc_btn.pack(side="right", padx=(4, 0))

                self.cancel_btn = record_button(
                    actions, "↶ Отмена", self.cancel_changes, compact=True
                )
                self.cancel_btn.pack(side="right", padx=(4, 0))
                self.cancel_btn.config(state=tk.DISABLED)

                self.block_btn = record_button(
                    actions,
                    "⚠ Подозрительная",
                    self.toggle_block,
                    compact=True,
                )
                self.block_btn.pack(side="right", padx=(4, 0))
                self.block_btn.config(state=tk.DISABLED)

                self.delete_btn = record_button(
                    actions,
                    "🗑 Удалить",
                    self.delete_record,
                    danger=True,
                    compact=True,
                )
                self.delete_btn.pack(side="right", padx=(4, 0))
                self.delete_btn.config(state=tk.DISABLED)

                # ---- Основная рабочая область: список слева, детали справа ----
                records_pane = tk.PanedWindow(
                    self.records_workspace,
                    orient=tk.HORIZONTAL,
                    sashwidth=6,
                    bg=record_bg,
                    bd=0,
                    relief=tk.FLAT,
                    opaqueresize=True,
                )
                records_pane.pack(
                    fill=tk.BOTH, expand=True, padx=12, pady=(0, 10)
                )
                self.records_pane = records_pane

                left_card = tk.Frame(
                    records_pane,
                    bg=record_surface,
                    highlightbackground=record_border,
                    highlightthickness=1,
                )
                right_card = tk.Frame(
                    records_pane,
                    bg=record_surface,
                    highlightbackground=record_border,
                    highlightthickness=1,
                )
                records_pane.add(left_card, minsize=430, width=690)
                records_pane.add(right_card, minsize=620)

                left_head = tk.Frame(left_card, bg=record_surface)
                left_head.pack(fill="x", padx=14, pady=(12, 6))
                tk.Label(
                    left_head,
                    text="Ученики и попытки",
                    bg=record_surface,
                    fg=record_text,
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                ).pack(side="left")
                self.records_count_label = tk.Label(
                    left_head,
                    text="0 записей",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9),
                )
                self.records_count_label.pack(side="right")

                records_style = ttk.Style()
                try:
                    records_style.configure(
                        "Records.Treeview",
                        rowheight=34,
                        font=(Theme.FONT_FAMILY_UI, 11),
                        background=record_surface,
                        fieldbackground=record_surface,
                        foreground=record_text,
                        borderwidth=0,
                    )
                    records_style.map(
                        "Records.Treeview",
                        background=[("selected", record_primary_soft)],
                        foreground=[("selected", record_primary_hover)],
                    )
                    records_style.configure(
                        "Records.Treeview.Heading",
                        font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                        background=record_primary,
                        foreground="white",
                        relief="flat",
                        borderwidth=0,
                        padding=(5, 6),
                    )
                    records_style.map(
                        "Records.Treeview.Heading",
                        background=[("active", record_primary_hover)],
                    )
                    records_style.configure(
                        "Records.TNotebook",
                        background=record_surface,
                        borderwidth=0,
                    )
                    records_style.configure(
                        "Records.TNotebook.Tab",
                        font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                        padding=(16, 7),
                        background="#F1F5F9",
                        foreground=record_muted,
                    )
                    records_style.map(
                        "Records.TNotebook.Tab",
                        background=[("selected", record_surface)],
                        foreground=[("selected", record_primary)],
                    )
                except Exception:
                    pass

                tree_frame = tk.Frame(left_card, bg=record_surface)
                tree_frame.pack(
                    fill=tk.BOTH, expand=True, padx=10, pady=(0, 10)
                )

                record_columns = (
                    "date",
                    "time",
                    "class",
                    "student",
                    "variant",
                    "total",
                    "grade",
                    "status",
                )
                self.tree = ttk.Treeview(
                    tree_frame,
                    columns=record_columns,
                    show="headings",
                    style="Records.Treeview",
                    selectmode="browse",
                )
                record_headers = {
                    "date": ("Дата", 85, "center"),
                    "time": ("Время", 50, "center"),
                    "class": ("Класс", 55, "center"),
                    "student": ("Ученик", 205, "w"),
                    "variant": ("Вариант", 80, "center"),
                    "total": ("Баллы", 55, "center"),
                    "grade": ("Оценка", 55, "center"),
                    "status": ("Статус", 65, "center"),
                }
                for col_id, (title, width, anchor) in record_headers.items():
                    self.tree.heading(col_id, text=title)
                    self.tree.column(
                        col_id,
                        width=width,
                        minwidth=44,
                        anchor=anchor,
                        stretch=col_id == "student",
                    )

                self.tree.tag_configure("odd", background="#F8FAFC")
                self.tree.tag_configure(
                    "blocked", background="#FEF2F2", foreground="#B91C1C"
                )
                self.tree.tag_configure(
                    "problem", background="#FFF7ED", foreground="#9A3412"
                )

                tree_vsb = ttk.Scrollbar(
                    tree_frame, orient="vertical", command=self.tree.yview
                )
                self.tree.configure(yscrollcommand=tree_vsb.set)
                tree_vsb.pack(side="right", fill="y")
                self.tree.pack(side="left", fill="both", expand=True)
                self.tree.bind("<<TreeviewSelect>>", self.on_record_select)
                self.tree.bind(
                    "<Double-Button-1>", self._on_record_double_click
                )

                self.records_empty_label = tk.Label(
                    tree_frame,
                    text="Записи не найдены\nИзмените фильтры или обновите данные",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 10),
                    justify="center",
                )

                # ---- Правая карточка: информация о записи ----
                right_head = tk.Frame(right_card, bg=record_surface)
                right_head.pack(fill="x", padx=16, pady=(12, 6))

                detail_info = tk.Frame(right_head, bg=record_surface)
                detail_info.pack(side="left", fill="x", expand=True)
                self.detail_name_label = tk.Label(
                    detail_info,
                    text="Выберите запись",
                    bg=record_surface,
                    fg=record_text,
                    font=(Theme.FONT_FAMILY_UI, 15, "bold"),
                    anchor="w",
                )
                self.detail_name_label.pack(anchor="w")
                self.detail_meta_label = tk.Label(
                    detail_info,
                    text="Слева выберите попытку ученика",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9),
                    anchor="w",
                )
                self.detail_meta_label.pack(anchor="w", pady=(2, 0))
                self.detail_status_label = tk.Label(
                    detail_info,
                    text="",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                    anchor="w",
                )
                self.detail_status_label.pack(anchor="w", pady=(4, 0))

                detail_score = tk.Frame(right_head, bg=record_surface)
                detail_score.pack(side="right", padx=(12, 0))
                self.detail_score_label = tk.Label(
                    detail_score,
                    text="—",
                    bg=record_surface,
                    fg=record_primary,
                    font=(Theme.FONT_FAMILY_UI, 22, "bold"),
                )
                self.detail_score_label.pack(anchor="e")
                self.detail_grade_label = tk.Label(
                    detail_score,
                    text="",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                )
                self.detail_grade_label.pack(anchor="e")

                self.records_notebook = ttk.Notebook(
                    right_card, style="Records.TNotebook"
                )
                self.records_notebook.pack(
                    fill=tk.BOTH, expand=True, padx=10, pady=(0, 10)
                )

                tasks_tab = tk.Frame(self.records_notebook, bg=record_surface)
                fields_tab = tk.Frame(self.records_notebook, bg=record_surface)
                self.records_notebook.add(tasks_tab, text="  Задания  ")
                self.records_notebook.add(fields_tab, text="  Все поля  ")

                # ---- Вкладка «Задания» ----
                tasks_toolbar = tk.Frame(tasks_tab, bg=record_surface)
                tasks_toolbar.pack(fill="x", padx=12, pady=(9, 6))
                self.task_count_label = tk.Label(
                    tasks_toolbar,
                    text="Выберите запись, чтобы увидеть задания",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 9),
                )
                self.task_count_label.pack(side="left")

                self.open_draft_btn = record_button(
                    tasks_toolbar,
                    "📝 Открыть черновик",
                    self._open_selected_draft,
                    primary=True,
                    compact=True,
                )
                self.open_draft_btn.pack(side="right", padx=(6, 0))
                self.open_draft_btn.config(state=tk.DISABLED)

                self.view_task_btn = record_button(
                    tasks_toolbar,
                    "🖼 Показать задание",
                    self._preview_selected_task,
                    compact=True,
                )
                self.view_task_btn.pack(side="right", padx=(6, 0))
                self.view_task_btn.config(state=tk.DISABLED)

                task_pane = tk.PanedWindow(
                    tasks_tab,
                    orient=tk.HORIZONTAL,
                    sashwidth=6,
                    bg=record_bg,
                    bd=0,
                    relief=tk.FLAT,
                    opaqueresize=True,
                )
                task_pane.pack(
                    fill=tk.BOTH, expand=True, padx=10, pady=(0, 10)
                )

                tasks_card = tk.Frame(
                    task_pane,
                    bg=record_surface,
                    highlightbackground=record_border,
                    highlightthickness=1,
                )
                image_card = tk.Frame(
                    task_pane,
                    bg=record_surface,
                    highlightbackground=record_border,
                    highlightthickness=1,
                )
                task_pane.add(tasks_card, minsize=300, width=500)
                task_pane.add(image_card, minsize=300)

                tasks_head = tk.Frame(tasks_card, bg=record_surface)
                tasks_head.pack(fill="x", padx=10, pady=(8, 4))
                tk.Label(
                    tasks_head,
                    text="Задания варианта",
                    bg=record_surface,
                    fg=record_text,
                    font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                ).pack(side="left")
                tk.Label(
                    tasks_head,
                    text="двойной клик — черновик",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 8),
                ).pack(side="right")

                tasks_tree_frame = tk.Frame(tasks_card, bg=record_surface)
                tasks_tree_frame.pack(
                    fill=tk.BOTH, expand=True, padx=8, pady=(0, 8)
                )
                task_columns = (
                    "num",
                    "file",
                    "student",
                    "correct",
                    "score",
                    "time",
                    "status",
                )
                self.tasks_tree = ttk.Treeview(
                    tasks_tree_frame,
                    columns=task_columns,
                    show="headings",
                    style="Records.Treeview",
                    selectmode="browse",
                    height=10,
                )
                task_headers = {
                    "num": ("№", 40, "center"),
                    "file": ("Файл", 170, "w"),
                    "student": ("Ответ", 80, "center"),
                    "correct": ("Верно", 80, "center"),
                    "score": ("Балл", 50, "center"),
                    "time": ("Время", 65, "center"),
                    "status": ("Итог", 60, "center"),
                }
                for col_id, (title, width, anchor) in task_headers.items():
                    self.tasks_tree.heading(col_id, text=title)
                    self.tasks_tree.column(
                        col_id,
                        width=width,
                        minwidth=34,
                        anchor=anchor,
                        stretch=col_id == "file",
                    )

                self.tasks_tree.tag_configure(
                    "solved", background="#F0FDF4", foreground="#166534"
                )
                self.tasks_tree.tag_configure(
                    "unsolved", background="#FFF7ED", foreground="#9A3412"
                )

                task_vsb = ttk.Scrollbar(
                    tasks_tree_frame,
                    orient="vertical",
                    command=self.tasks_tree.yview,
                )
                self.tasks_tree.configure(yscrollcommand=task_vsb.set)
                task_vsb.pack(side="right", fill="y")
                self.tasks_tree.pack(side="left", fill="both", expand=True)
                self.tasks_tree.bind(
                    "<<TreeviewSelect>>", self._on_task_select
                )
                self.tasks_tree.bind(
                    "<Double-Button-1>", lambda e: self._open_selected_draft()
                )

                image_head = tk.Frame(image_card, bg=record_surface)
                image_head.pack(fill="x", padx=10, pady=(8, 4))
                self.image_title_label = tk.Label(
                    image_head,
                    text="Просмотр задания",
                    bg=record_surface,
                    fg=record_text,
                    font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                )
                self.image_title_label.pack(side="left")
                self.image_status_label = tk.Label(
                    image_head,
                    text="",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 8, "bold"),
                )
                self.image_status_label.pack(side="right")

                image_info = tk.Frame(
                    image_card,
                    bg=record_pale,
                    highlightbackground=record_primary_soft,
                    highlightthickness=1,
                )
                image_info.pack(fill="x", padx=10, pady=(0, 6))
                for index in range(3):
                    image_info.grid_columnconfigure(index, weight=1)

                def add_image_info_cell(column, title):
                    cell = tk.Frame(image_info, bg=record_pale)
                    cell.grid(
                        row=0,
                        column=column,
                        sticky="nsew",
                        padx=7,
                        pady=5,
                    )
                    tk.Label(
                        cell,
                        text=title,
                        bg=record_pale,
                        fg=record_muted,
                        font=(Theme.FONT_FAMILY_UI, 8),
                        anchor="w",
                    ).pack(anchor="w")
                    value = tk.Label(
                        cell,
                        text="—",
                        bg=record_pale,
                        fg=record_text,
                        font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                        anchor="w",
                    )
                    value.pack(anchor="w")
                    return value

                self.correct_answer_label = add_image_info_cell(
                    0, "Верный ответ"
                )
                self.student_answer_label = add_image_info_cell(
                    1, "Ответ ученика"
                )
                self.score_label = add_image_info_cell(2, "Балл")

                send_frame = tk.Frame(image_card, bg=record_surface)
                send_frame.pack(
                    side=tk.BOTTOM, fill=tk.X, padx=10, pady=(6, 8)
                )
                self.send_image_btn = record_button(
                    send_frame,
                    "📤 Отправить изображение ученику",
                    self._send_current_image_to_student,
                    compact=True,
                )
                self.send_image_btn.pack(fill=tk.X)
                self.send_image_btn.config(state=tk.DISABLED)

                self.image_canvas = tk.Canvas(
                    image_card, bg="#F8FAFC", highlightthickness=0
                )
                image_scrollbar_v = ttk.Scrollbar(
                    image_card,
                    orient=tk.VERTICAL,
                    command=self.image_canvas.yview,
                )
                image_scrollbar_h = ttk.Scrollbar(
                    image_card,
                    orient=tk.HORIZONTAL,
                    command=self.image_canvas.xview,
                )
                self.image_canvas.configure(
                    yscrollcommand=image_scrollbar_v.set,
                    xscrollcommand=image_scrollbar_h.set,
                )
                image_scrollbar_v.pack(side=tk.RIGHT, fill=tk.Y)
                image_scrollbar_h.pack(side=tk.BOTTOM, fill=tk.X)
                self.image_canvas.pack(
                    side=tk.LEFT,
                    fill=tk.BOTH,
                    expand=True,
                    padx=(10, 0),
                    pady=(0, 0),
                )

                self.image_label = tk.Label(
                    self.image_canvas,
                    bg="#F8FAFC",
                    text="Выберите задание — изображение появится здесь",
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 10),
                )
                self.image_label_window = self.image_canvas.create_window(
                    0, 0, window=self.image_label, anchor="nw"
                )
                self.image_label.bind(
                    "<Configure>",
                    lambda e: self.image_canvas.configure(
                        scrollregion=self.image_canvas.bbox("all")
                    ),
                )

                # ---- Вкладка «Все поля» ----
                fields_top = tk.Frame(fields_tab, bg=record_surface)
                fields_top.pack(fill="x", padx=12, pady=(9, 4))
                tk.Label(
                    fields_top,
                    text="Все поля записи",
                    bg=record_surface,
                    fg=record_text,
                    font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                ).pack(side="left")
                self.fields_changed_label = tk.Label(
                    fields_top,
                    text="Изменения применяются кнопкой «Сохранить»",
                    bg=record_surface,
                    fg=record_muted,
                    font=(Theme.FONT_FAMILY_UI, 8),
                )
                self.fields_changed_label.pack(side="right")

                fields_canvas = tk.Canvas(
                    fields_tab, bg=record_surface, highlightthickness=0
                )
                fields_vsb = ttk.Scrollbar(
                    fields_tab,
                    orient="vertical",
                    command=fields_canvas.yview,
                )
                fields_canvas.configure(yscrollcommand=fields_vsb.set)
                fields_vsb.pack(side="right", fill="y")
                fields_canvas.pack(
                    side="left",
                    fill="both",
                    expand=True,
                    padx=(10, 0),
                    pady=(0, 10),
                )
                self.fields_canvas = fields_canvas

                self.inner_edit_frame = tk.Frame(
                    fields_canvas, bg=record_surface
                )
                fields_canvas.create_window(
                    (0, 0), window=self.inner_edit_frame, anchor="nw"
                )
                self.inner_edit_frame.bind(
                    "<Configure>",
                    lambda e: fields_canvas.configure(
                        scrollregion=fields_canvas.bbox("all")
                    ),
                )

                field_descriptions = [
                    "1. Номер варианта",
                    "2. Время записи (ЧЧ:ММ)",
                    "3. Дата записи (ГГГГ-ММ-ДД)",
                    "4. Класс",
                    "5. Фамилия",
                    "6. Имя",
                    "7. Отчество",
                    "8. Файл задания 1",
                    "9. Файл задания 2",
                    "10. Файл задания 3",
                    "11. Файл задания 4",
                    "12. Файл задания 5",
                    "13. Файл задания 6",
                    "14. Файл задания 7",
                    "15. Файл задания 8",
                    "16. Файл задания 9",
                    "17. Файл задания 10",
                    "18. Ответ на задание 1",
                    "19. Ответ на задание 2",
                    "20. Ответ на задание 3",
                    "21. Ответ на задание 4",
                    "22. Ответ на задание 5",
                    "23. Ответ на задание 6",
                    "24. Ответ на задание 7",
                    "25. Ответ на задание 8",
                    "26. Ответ на задание 9",
                    "27. Ответ на задание 10",
                    "28. Балл за задание 1",
                    "29. Балл за задание 2",
                    "30. Балл за задание 3",
                    "31. Балл за задание 4",
                    "32. Балл за задание 5",
                    "33. Балл за задание 6",
                    "34. Балл за задание 7",
                    "35. Балл за задание 8",
                    "36. Балл за задание 9",
                    "37. Балл за задание 10",
                    "38. Всего баллов",
                    "39. Время задания 1",
                    "40. Время задания 2",
                    "41. Время задания 3",
                    "42. Время задания 4",
                    "43. Время задания 5",
                    "44. Время задания 6",
                    "45. Время задания 7",
                    "46. Время задания 8",
                    "47. Время задания 9",
                    "48. Время задания 10",
                    "49. Оценка",
                    "50. Имя компьютера",
                    "51. Подсказки",
                    "52. Пустое поле 3",
                    "53. Учебный год",
                    "54. Пустое поле 5",
                    "55. Пустое поле 6",
                    "56. Пустое поле 7",
                    "57. Пустое поле 8",
                    "58. Пустое поле 9",
                ]

                self.field_labels = []
                self.field_entries = []
                for i in range(58):
                    field_frame = tk.Frame(
                        self.inner_edit_frame, bg=record_surface
                    )
                    field_frame.grid(
                        row=i // 2,
                        column=i % 2,
                        sticky="we",
                        padx=8,
                        pady=3,
                    )
                    lbl = tk.Label(
                        field_frame,
                        text=field_descriptions[i],
                        width=25,
                        anchor="w",
                        bg=record_surface,
                        fg=record_muted,
                        font=(Theme.FONT_FAMILY_UI, 9),
                    )
                    lbl.pack(side=tk.LEFT)
                    ent = ttk.Entry(field_frame, width=30)
                    ent.pack(side=tk.LEFT, fill=tk.X, expand=True)
                    ent.bind("<KeyRelease>", self._mark_edited)
                    if 7 <= i <= 16:
                        ent.bind(
                            "<Double-Button-1>",
                            lambda e, idx=i: self.show_image_for_task(idx),
                        )
                    self.field_labels.append(lbl)
                    self.field_entries.append(ent)

                self.inner_edit_frame.grid_columnconfigure(0, weight=1)
                self.inner_edit_frame.grid_columnconfigure(1, weight=1)

                def _fields_wheel(event):
                    try:
                        fields_canvas.yview_scroll(
                            int(-event.delta / 120), "units"
                        )
                    except Exception:
                        pass

                fields_canvas.bind("<MouseWheel>", _fields_wheel)
                self.inner_edit_frame.bind("<MouseWheel>", _fields_wheel)

                self.current_image = None
                self.current_image_path = None
                self.current_task_number = None
                self._task_answer_map = None
                self._session_cache = {}
                self._current_tasks = []
                self._filter_after_id = None

                self.notif_label = tk.Label(
                    self.records_workspace,
                    text="",
                    bg=Theme.SUCCESS,
                    fg="white",
                    font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                    anchor="center",
                    padx=10,
                    pady=8,
                )

                def _hk_save(event=None):
                    if str(self.save_btn.cget("state")) == tk.NORMAL:
                        self.save_to_file()
                    return "break"

                def _hk_focus_filter(event=None):
                    try:
                        self.search_entry.focus_set()
                        self.search_entry.selection_range(0, tk.END)
                    except Exception:
                        pass
                    return "break"

                def _hk_refresh(event=None):
                    try:
                        self.load_records()
                        self._refresh_filter_options()
                        self.apply_filter()
                    except Exception as e:
                        _state.utils.filelog(f"F5 refresh error: {e}")
                    return "break"

                self.root.bind_all("<Control-s>", _hk_save)
                self.root.bind_all("<Control-S>", _hk_save)
                self.root.bind_all("<Control-f>", _hk_focus_filter)
                self.root.bind_all("<Control-F>", _hk_focus_filter)
                self.root.bind_all("<F5>", _hk_refresh)


                self.root.protocol("WM_DELETE_WINDOW", self.exit_app)


                self._show_records_view()

            def _set_active_section(self, name):
                """Подсветить активный пункт меню голубым прямоугольником."""
                self._active_section = name
                for section, button in self._nav_buttons.items():
                    is_active = section == name
                    try:
                        button.configure(
                            fg_color=(
                                self._sidebar_active
                                if is_active
                                else self._sidebar_bg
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

            def _hide_records_workspace(self):
                """Скрыть «Записи» (без уничтожения, чтобы сохранить состояние)."""
                try:
                    if self.records_workspace.winfo_manager():
                        self.records_workspace.pack_forget()
                except Exception:
                    pass

            def _destroy_other_view(self):
                """Уничтожить текущий встроенный раздел (не-Записи)."""
                if self._skills_labeler_panel is not None:
                    try:
                        self._skills_labeler_panel.close(save=True)
                    except Exception:
                        pass
                    self._skills_labeler_panel = None
                if self._tasks_editor_panel is not None:
                    try:
                        self._tasks_editor_panel.close()
                    except Exception:
                        pass
                    self._tasks_editor_panel = None
                if self._other_view is not None:
                    try:
                        if self._other_view.winfo_exists():
                            self._other_view.destroy()
                    except Exception:
                        pass
                    self._other_view = None
                    self._students_panel = None

            def _make_other_view_container(self):
                """Создать чистый контейнер для встраивания раздела."""
                self._destroy_other_view()
                self._hide_records_workspace()
                self._other_view = tk.Frame(self.content_container, bg="white")
                self._other_view.pack(fill=tk.BOTH, expand=True)
                return self._other_view

            def _show_records_view(self):
                """Вернуться к рабочему пространству «Записи»."""
                self._destroy_other_view()
                try:
                    self.records_workspace.pack(fill=tk.BOTH, expand=True)
                except Exception:
                    pass
                self._set_active_section("records")

            def _show_students_view(self):
                """Показать «Пользователи» внутри админ-панели."""
                container = self._make_other_view_container()
                try:
                    container.configure(bg="#EEF2FF")
                    self._students_panel = StudentsEditorWindow(
                        parent=container,
                        embedded=True,
                        container=container,
                    )
                except Exception as e:
                    self._show_view_error(container, "Пользователи", e)
                self._set_active_section("students")

            def _show_drafts_view(self):
                container = self._make_other_view_container()
                try:
                    DraftsListPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Черновики решений", e)
                self._set_active_section("drafts")

            def _show_skill_labeler_view(self):
                """Показать редактор навыков внутри админ-панели."""
                container = self._make_other_view_container()
                try:
                    container.configure(bg="#EEF2FF")
                    self._skills_labeler_panel = SkillLabeler(
                        parent=container,
                        base_path=_state.filepath,
                        embedded=True,
                        container=container,
                    )
                except Exception as e:
                    self._show_view_error(container, "Редактор навыков", e)
                self._set_active_section("skill_labeler")

            def _show_tasks_editor_view(self):
                """Показать редактор заданий внутри админ-панели."""
                container = self._make_other_view_container()
                try:
                    container.configure(bg="#EEF2FF")
                    self._tasks_editor_panel = TasksEditorPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Задания для тестов", e)
                self._set_active_section("answers_editor")

            def _show_skills_panel_view(self):
                container = self._make_other_view_container()
                try:
                    StudentSkillsPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Навыки ученика", e)
                self._set_active_section("skills")

            def _show_skills_usage_view(self):
                container = self._make_other_view_container()
                try:
                    SkillsUsageReportPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Отчёт навыков", e)
                self._set_active_section("skills_report")

            def _show_low_coverage_view(self):
                container = self._make_other_view_container()
                try:
                    LowCoverageSkillsReportPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Проблемные навыки", e)
                self._set_active_section("problem_skills")

            def _show_priority_panel_view(self):
                container = self._make_other_view_container()
                try:
                    SkillPriorityPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Приоритеты навыков", e)
                self._set_active_section("priority_skills")

            def _show_dynamics_view(self):
                container = self._make_other_view_container()
                try:
                    SkillDynamicsWindow(parent_frame=container)
                except Exception as e:
                    self._show_view_error(container, "Динамика навыков", e)
                self._set_active_section("dynamics")

            def _show_analytics_view(self):
                container = self._make_other_view_container()
                try:
                    SkillAnalyticsWindow(parent_frame=container)
                except Exception as e:
                    self._show_view_error(container, "Аналитика навыков", e)
                self._set_active_section("analytics")

            def _show_theory_report_view(self):
                container = self._make_other_view_container()
                try:
                    TheoryUsageReportPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Отчёт по теории", e)
                self._set_active_section("theory_report")

            def _show_correspondence_view(self):
                container = self._make_other_view_container()
                try:
                    TeacherMessagesPanel(container)
                except Exception as e:
                    self._show_view_error(container, "Переписка с учениками", e)
                self._set_active_section("messages")

            def _show_level_recalc_view(self):
                """Показать корректировку уровней во встроенной области."""
                container = self._make_other_view_container()
                try:
                    LevelRecalcPanel(
                        container, on_close=self._show_records_view
                    )
                except Exception as e:
                    self._show_view_error(container, "Корректировка уровней", e)
                self._set_active_section("level_recalc")

            def _show_level_reset_view(self):
                """Открывает сброс к эталону во встроенной области."""
                container = self._make_other_view_container()
                try:
                    LevelResetPanel(
                        container, on_close=self._show_records_view
                    )
                except Exception as e:
                    self._show_view_error(
                        container, "Сброс к эталону", e
                    )
                self._set_active_section("level_reset")

            def _show_settings_view(self):
                """Показать настройки во встроенной области справа."""
                container = self._make_other_view_container()
                try:
                    self._open_settings(parent=container, embedded=True)
                except Exception as e:
                    self._show_view_error(container, "Настройки", e)
                self._set_active_section("settings")

            def _show_view_message(self, container, title, text):
                tk.Label(
                    container,
                    text=title,
                    bg="white",
                    fg=Theme.TEXT_PRIMARY,
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                ).pack(anchor="w", padx=20, pady=(20, 5))
                tk.Label(
                    container,
                    text=text,
                    bg="white",
                    fg=Theme.TEXT_TERTIARY,
                    font=(Theme.FONT_FAMILY_UI, 11),
                    wraplength=600,
                    justify="left",
                ).pack(anchor="w", padx=20, pady=(0, 20))

            def _show_view_error(self, container, title, exc):
                _state.utils.filelog(f"Admin view '{title}' failed: {exc}")
                self._show_view_message(
                    container,
                    f"Не удалось открыть: {title}",
                    f"Ошибка: {exc}\n\nПопробуйте обновить данные (F5) или вернуться в «Записи».",
                )

            def _show_skills_usage_report(self):
                self._show_skills_usage_view()

            def _show_low_coverage_skills_report(self):
                self._show_low_coverage_view()

            def _show_skill_dynamics(self):
                self._show_dynamics_view()

            def _show_skill_analytics(self):
                self._show_analytics_view()

            def _open_correspondence(self):
                self._show_correspondence_view()

            def _mark_edited(self, event=None):
                """Помечает запись изменённой и включает сохранение."""
                self.edited = True
                try:
                    self.save_btn.config(state=tk.NORMAL)
                    self.fields_changed_label.config(
                        text="Есть несохранённые изменения",
                        fg="#EA580C",
                    )
                except Exception:
                    pass

            def _reset_edited_marker(self):
                """Сбрасывает подпись о несохранённых изменениях."""
                try:
                    self.fields_changed_label.config(
                        text="Изменения применяются кнопкой «Сохранить»",
                        fg="#64748B",
                    )
                except Exception:
                    pass

            def _reselect_current_record(self):
                """Возвращает выделение на текущую запись после перерисовки."""
                index = self.current_record_index
                if index is None or index < 0 or index >= len(self.records):
                    return
                iid = str(index)
                try:
                    if self.tree.exists(iid):
                        self.tree.selection_set(iid)
                        self.tree.focus(iid)
                        self.tree.see(iid)
                        self.on_record_select()
                except Exception:
                    pass

            def _record_total(self, record):
                """Сумма баллов за задания (с учётом старых и новых записей)."""
                if len(record) > 37:
                    value = str(record[37]).strip()
                    if value:
                        try:
                            return int(value)
                        except (TypeError, ValueError):
                            pass
                total = 0
                for index in range(27, min(37, len(record))):
                    try:
                        total += int(record[index])
                    except (TypeError, ValueError):
                        pass
                return total

            def _record_grade(self, record):
                """Оценка записи: из БД, иначе по сумме баллов."""
                if len(record) > 48 and str(record[48]).strip():
                    return str(record[48]).strip()
                total = self._record_total(record)
                if total >= 9:
                    return "5"
                if total >= 6:
                    return "4"
                if total >= 4:
                    return "3"
                return "2"

            def _is_problem_record(self, record):
                """Проблемная запись: заблокирована или оценка 2."""
                variant = str(record[0]).strip() if record else ""
                if variant.startswith("#"):
                    return True
                return self._record_grade(record) == "2"

            def _update_summary(self, visible_count, total_sum, problem_count):
                """Обновляет сводные показатели в шапке."""
                try:
                    average = total_sum / visible_count if visible_count else 0
                    self.summary_total_label.config(text=str(len(self.records)))
                    self.summary_visible_label.config(text=str(visible_count))
                    self.summary_avg_label.config(text=f"{average:.1f}")
                    self.summary_problem_label.config(text=str(problem_count))
                    self.records_count_label.config(
                        text=f"{visible_count} из {len(self.records)}"
                    )
                except Exception:
                    pass

            def update_display(self, filtered_indices=None):
                """Перерисовывает список записей и сводку."""
                self.tree.delete(*self.tree.get_children())

                if filtered_indices is not None:
                    display_records = [
                        (index, self.records[index]) for index in filtered_indices
                    ]
                else:
                    display_records = list(enumerate(self.records))
                display_records.reverse()
                self.current_display_records = display_records

                total_sum = 0
                problem_count = 0

                for display_idx, (original_idx, record) in enumerate(display_records):
                    variant = record[0] if len(record) > 0 else ""
                    is_blocked = variant.startswith("#")
                    time_value = record[1] if len(record) > 1 else ""
                    date_value = record[2] if len(record) > 2 else ""
                    class_name = record[3] if len(record) > 3 else ""
                    last_name = record[4] if len(record) > 4 else ""
                    first_name = record[5] if len(record) > 5 else ""
                    student = f"{last_name} {first_name}".strip() or "—"

                    total = self._record_total(record)
                    grade = self._record_grade(record)
                    is_problem = self._is_problem_record(record)
                    total_sum += total
                    if is_problem:
                        problem_count += 1

                    if is_blocked:
                        status = "⚠"
                    elif is_problem:
                        status = "!"
                    else:
                        status = "✓"

                    row_tags = []
                    if is_blocked:
                        row_tags.append("blocked")
                    elif is_problem:
                        row_tags.append("problem")
                    elif display_idx % 2:
                        row_tags.append("odd")

                    self.tree.insert(
                        "",
                        "end",
                        iid=str(original_idx),
                        values=(
                            date_value,
                            time_value,
                            class_name,
                            student,
                            variant.lstrip("#"),
                            total,
                            grade,
                            status,
                        ),
                        tags=tuple(row_tags),
                    )

                self._update_summary(
                    len(display_records), total_sum, problem_count
                )
                try:
                    if display_records:
                        self.records_empty_label.place_forget()
                    else:
                        self.records_empty_label.place(
                            relx=0.5, rely=0.5, anchor="center"
                        )
                        self.current_record_index = -1
                        self._clear_details()
                except Exception:
                    pass

                # Для быстрого старта сразу показываем первую (свежую) запись.
                if display_records:
                    visible_indices = {index for index, _ in display_records}
                    if self.current_record_index not in visible_indices:
                        first_iid = str(display_records[0][0])
                        try:
                            self.tree.selection_set(first_iid)
                            self.tree.focus(first_iid)
                            self.tree.see(first_iid)
                            self.on_record_select()
                        except Exception:
                            pass

            def on_record_select(self, event=None):
                """Показывает выбранную запись справа."""
                selected_item = self.tree.focus()
                if not selected_item:
                    return
                try:
                    original_idx = int(selected_item)
                except (TypeError, ValueError):
                    return
                if original_idx < 0 or original_idx >= len(self.records):
                    return

                self.current_record_index = original_idx
                self.display_record(original_idx)
                for button in (
                    self.save_btn,
                    self.delete_btn,
                    self.block_btn,
                    self.cancel_btn,
                    self.open_draft_btn,
                ):
                    try:
                        button.config(state=tk.NORMAL)
                    except Exception:
                        pass

            def _on_record_double_click(self, event=None):
                """Двойной клик по записи открывает черновики решений."""
                self._open_selected_draft()

            def _build_session_info(self, record):
                """Собирает данные сессии для окна черновиков и вкладки заданий."""
                variant_str = record[0].strip() if len(record) > 0 else ""
                test_date = record[2].strip() if len(record) > 2 else ""
                klass = record[3].strip() if len(record) > 3 else ""
                lname = record[4].strip() if len(record) > 4 else ""
                fname = record[5].strip() if len(record) > 5 else ""
                och = record[6].strip() if len(record) > 6 else ""
                fio = f"{lname} {fname} {och}".strip()

                test_id = None
                try:
                    test_id = int(variant_str.lstrip("#"))
                except (TypeError, ValueError):
                    pass

                cache_key = f"test:{test_id}" if test_id else f"record:{id(record)}"
                cached = self._session_cache.get(cache_key)
                if cached is not None:
                    return cached

                tasks_dict = {}
                total_score = self._record_total(record)
                grade = self._record_grade(record)
                student_id = None

                if test_id:
                    try:
                        db_path = os.path.join(self.filepath, "database.db")
                        conn = sqlite3.connect(db_path)
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT tasks, total_score, grade, student_id "
                            "FROM test_history WHERE id = ?",
                            (test_id,),
                        )
                        row = cur.fetchone()
                        conn.close()
                        if row:
                            if row[0]:
                                try:
                                    tasks_dict = json.loads(row[0])
                                except Exception:
                                    tasks_dict = {}
                            if row[1] is not None:
                                total_score = row[1]
                            if row[2] is not None:
                                grade = row[2]
                            student_id = row[3]
                    except Exception as ex:
                        _state.utils.filelog(
                            f"[AdminPanel] ошибка загрузки заданий: {ex}"
                        )

                if not tasks_dict:
                    for index in range(10):
                        image_index = 7 + index
                        answer_index = 17 + index
                        score_index = 27 + index
                        image = (
                            record[image_index].strip()
                            if image_index < len(record)
                            else ""
                        )
                        answer = (
                            record[answer_index].strip()
                            if answer_index < len(record)
                            else ""
                        )
                        score_value = (
                            record[score_index].strip()
                            if score_index < len(record)
                            else "0"
                        )
                        try:
                            is_solved = int(score_value)
                        except (TypeError, ValueError):
                            is_solved = 0
                        tasks_dict[str(index + 1)] = {
                            "image": image,
                            "answer": answer,
                            "is_solved": is_solved,
                        }

                session_info = {
                    "test_id": test_id,
                    "variant_num": variant_str.lstrip("#"),
                    "student_name": fio,
                    "klass": klass,
                    "test_date": test_date,
                    "total_score": total_score,
                    "grade": grade,
                    "student_id": student_id,
                    "tasks": tasks_dict,
                }
                self._session_cache[cache_key] = session_info
                return session_info

            def _ensure_answer_map(self):
                """Ленивая карта правильных ответов из банка заданий."""
                if self._task_answer_map is None:
                    try:
                        self._task_answer_map = get_answer_map(self.filepath)
                    except Exception:
                        self._task_answer_map = {}
                return self._task_answer_map

            def _populate_tasks(self, record):
                """Заполняет таблицу заданий выбранной записи."""
                self.tasks_tree.delete(*self.tasks_tree.get_children())
                self._current_tasks = []
                info = self._build_session_info(record)
                tasks_dict = info.get("tasks", {}) or {}
                task_count = max(10, len(tasks_dict))
                answer_map = self._ensure_answer_map()
                solved_count = 0

                for task_num in range(1, task_count + 1):
                    data = tasks_dict.get(str(task_num), {}) or {}
                    image = data.get("image_path") or data.get("image") or ""
                    image_index = 7 + task_num - 1
                    if not image and image_index < len(record):
                        image = record[image_index].strip()

                    student_answer = data.get("answer")
                    answer_index = 17 + task_num - 1
                    if student_answer is None:
                        student_answer = (
                            record[answer_index].strip()
                            if answer_index < len(record)
                            else ""
                        )

                    correct_answer = data.get("correct_answer") or ""
                    if not correct_answer and image:
                        correct_answer = answer_map.get(
                            os.path.basename(image), ""
                        )

                    if "is_solved" in data:
                        score_raw = data.get("is_solved")
                    elif "score" in data:
                        score_raw = data.get("score")
                    else:
                        score_index = 27 + task_num - 1
                        score_raw = (
                            record[score_index].strip()
                            if score_index < len(record)
                            else "0"
                        )
                    try:
                        score = int(score_raw)
                    except (TypeError, ValueError):
                        score = 0

                    time_index = 38 + task_num - 1
                    time_value = data.get("time") or ""
                    if not time_value and time_index < len(record):
                        time_value = record[time_index].strip()

                    if score > 0:
                        solved_count += 1
                    status = "✓" if score > 0 else "—"

                    self.tasks_tree.insert(
                        "",
                        "end",
                        iid=f"task_{task_num}",
                        values=(
                            task_num,
                            image or "—",
                            student_answer or "—",
                            correct_answer or "—",
                            score,
                            time_value or "—",
                            status,
                        ),
                        tags=("solved" if score > 0 else "unsolved",),
                    )
                    self._current_tasks.append(
                        {
                            "num": task_num,
                            "image": image,
                            "student_answer": student_answer,
                            "correct_answer": correct_answer,
                            "score": score,
                            "time": time_value,
                        }
                    )

                self.task_count_label.config(
                    text=(
                        f"Заданий: {task_count} · решено: {solved_count}"
                        if record
                        else "Выберите запись, чтобы увидеть задания"
                    )
                )

                if self._current_tasks:
                    first_iid = "task_1"
                    self.tasks_tree.selection_set(first_iid)
                    self.tasks_tree.focus(first_iid)
                    self._preview_task(1)
                else:
                    self._show_image_placeholder(
                        "В записи нет данных о заданиях"
                    )

            def _on_task_select(self, event=None):
                """Показывает выбранное задание в просмотрщике."""
                selected = self.tasks_tree.focus()
                if not selected:
                    return
                try:
                    task_num = int(selected.split("_", 1)[1])
                except (IndexError, ValueError):
                    return
                self._preview_task(task_num)

            def _preview_selected_task(self):
                """Кнопка «Показать задание» для текущей строки."""
                selected = self.tasks_tree.focus()
                if not selected:
                    messagebox.showinfo(
                        "Задание", "Сначала выберите задание в таблице."
                    )
                    return
                self._on_task_select()

            def _show_image_placeholder(self, text):
                """Показывает текстовую заглушку вместо изображения."""
                self.current_image = None
                self.current_image_path = None
                self.current_task_number = None
                try:
                    self.image_label.config(image="", text=text)
                    self.image_canvas.configure(
                        scrollregion=self.image_canvas.bbox("all")
                    )
                except Exception:
                    pass
                try:
                    self.send_image_btn.config(state=tk.DISABLED)
                    self.view_task_btn.config(state=tk.DISABLED)
                except Exception:
                    pass

            def _preview_task(self, task_num):
                """Загружает изображение задания и его ответы."""
                task = next(
                    (
                        item
                        for item in self._current_tasks
                        if item["num"] == task_num
                    ),
                    None,
                )
                if task is None:
                    self._show_image_placeholder(
                        "Задание не найдено в записи"
                    )
                    return

                self.image_title_label.config(text=f"Задание {task_num}")
                self.correct_answer_label.config(
                    text=task.get("correct_answer") or "—"
                )
                self.student_answer_label.config(
                    text=task.get("student_answer") or "—"
                )
                self.score_label.config(text=str(task.get("score", 0)))
                if task.get("score", 0) > 0:
                    self.image_status_label.config(
                        text="Решено", fg="#16A34A"
                    )
                else:
                    self.image_status_label.config(
                        text="Не решено", fg="#F97316"
                    )

                image_name = task.get("image") or ""
                if not image_name:
                    self._show_image_placeholder("Файл задания не указан")
                    return

                relative_path = resolve_existing_task_path(
                    self.filepath, image_name
                )
                if not relative_path:
                    self._show_image_placeholder(
                        f"Файл не найден:\n{image_name}"
                    )
                    return

                image_path = os.path.join(
                    self.filepath, relative_path.replace("/", os.sep)
                )
                try:
                    image = Image.open(image_path)
                    canvas_width = max(self.image_canvas.winfo_width(), 320)
                    canvas_height = max(self.image_canvas.winfo_height(), 240)
                    image_width, image_height = image.size
                    image_ratio = image_width / image_height
                    canvas_ratio = canvas_width / canvas_height

                    if image_ratio > canvas_ratio:
                        new_width = canvas_width - 30
                        new_height = int(new_width / image_ratio)
                    else:
                        new_height = canvas_height - 30
                        new_width = int(new_height * image_ratio)

                    if new_width > 0 and new_height > 0:
                        image = image.resize(
                            (new_width, new_height),
                            Image.Resampling.LANCZOS,
                        )

                    self.current_image = ImageTk.PhotoImage(
                        image, master=self.image_canvas
                    )
                    self.current_image_path = image_path
                    self.current_task_number = task_num
                    self.image_label.config(
                        image=self.current_image, text=""
                    )
                    self.image_canvas.configure(
                        scrollregion=self.image_canvas.bbox("all")
                    )
                    self.send_image_btn.config(state=tk.NORMAL)
                    self.view_task_btn.config(state=tk.NORMAL)
                except Exception as exc:
                    self._show_image_placeholder(
                        f"Не удалось открыть изображение:\n{exc}"
                    )

            def _open_selected_draft(self):
                """Открывает окно решений и черновиков для выбранной записи."""
                if self.current_record_index < 0:
                    messagebox.showinfo(
                        "Черновик", "Сначала выберите запись ученика."
                    )
                    return
                if self.current_record_index >= len(self.records):
                    return

                record = self.records[self.current_record_index]
                session_info = self._build_session_info(record)
                initial_task_idx = 0
                selected = self.tasks_tree.focus()
                if selected:
                    try:
                        initial_task_idx = max(
                            0, int(selected.split("_", 1)[1]) - 1
                        )
                    except (IndexError, ValueError):
                        initial_task_idx = 0
                try:
                    DraftReviewWindow(
                        self.root,
                        session_info,
                        initial_task_idx=initial_task_idx,
                    )
                except Exception as exc:
                    _state.utils.filelog(
                        f"[AdminPanel] ошибка открытия черновика: {exc}"
                    )
                    messagebox.showerror(
                        "Черновик",
                        f"Не удалось открыть окно черновика:\n{exc}",
                    )

            def display_record(self, record_index):
                """Показывает запись в правой карточке и заполняет поля."""
                if record_index < 0 or record_index >= len(self.records):
                    self._clear_details()
                    return

                record = self.records[record_index]

                for entry in self.field_entries:
                    entry.delete(0, tk.END)
                    entry.config(
                        background="white",
                        foreground="#0F172A",
                        font=(Theme.FONT_FAMILY_UI, 9),
                    )

                for index in range(58):
                    value = record[index] if index < len(record) else ""
                    self.field_entries[index].insert(0, value)

                for task_num in range(10):
                    image_index = 7 + task_num
                    score_index = 27 + task_num
                    if score_index < len(record):
                        try:
                            score = int(record[score_index].strip())
                        except (TypeError, ValueError):
                            continue
                        if score == 0:
                            self.field_entries[image_index].config(
                                foreground="#DC2626",
                                font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                            )

                variant = record[0].lstrip("#") if len(record) > 0 else ""
                time_value = record[1] if len(record) > 1 else ""
                date_value = record[2] if len(record) > 2 else ""
                class_name = record[3] if len(record) > 3 else ""
                last_name = record[4] if len(record) > 4 else ""
                first_name = record[5] if len(record) > 5 else ""
                och = record[6] if len(record) > 6 else ""
                fio = f"{last_name} {first_name} {och}".strip() or "Без имени"

                self.detail_name_label.config(text=fio)
                self.detail_meta_label.config(
                    text=(
                        f"{class_name} класс · {date_value} {time_value} · "
                        f"Вариант №{variant or '—'}"
                    )
                )

                total = self._record_total(record)
                grade = self._record_grade(record)
                self.detail_score_label.config(text=f"{total} б.")
                self.detail_grade_label.config(
                    text=f"Оценка {grade}" if grade else ""
                )

                if record[0].startswith("#"):
                    self.detail_status_label.config(
                        text="⚠ Запись заблокирована",
                        fg="#DC2626",
                    )
                elif self._is_problem_record(record):
                    self.detail_status_label.config(
                        text="! Проблемная запись",
                        fg="#EA580C",
                    )
                else:
                    self.detail_status_label.config(
                        text="✓ Активная запись",
                        fg="#16A34A",
                    )

                self._populate_tasks(record)

            def _clear_details(self):
                """Сбрасывает правую карточку, если запись не выбрана."""
                self.detail_name_label.config(text="Выберите запись")
                self.detail_meta_label.config(
                    text="Слева выберите попытку ученика"
                )
                self.detail_status_label.config(text="", fg="#64748B")
                self.detail_score_label.config(text="—")
                self.detail_grade_label.config(text="")
                self.tasks_tree.delete(*self.tasks_tree.get_children())
                self._current_tasks = []
                self.task_count_label.config(
                    text="Выберите запись, чтобы увидеть задания"
                )
                self._show_image_placeholder(
                    "Выберите задание — изображение появится здесь"
                )
                for entry in self.field_entries:
                    entry.delete(0, tk.END)
                for button in (
                    self.save_btn,
                    self.delete_btn,
                    self.block_btn,
                    self.cancel_btn,
                    self.open_draft_btn,
                ):
                    try:
                        button.config(state=tk.DISABLED)
                    except Exception:
                        pass

            def _refresh_filter_options(self):
                """Обновляет списки классов и учебных годов."""
                classes = sorted(
                    {
                        record[3].strip()
                        for record in self.records
                        if len(record) > 3 and record[3].strip()
                    }
                )
                years = sorted(
                    {
                        self._get_record_academic_year(record)
                        for record in self.records
                        if self._get_record_academic_year(record)
                    },
                    reverse=True,
                )
                current_class = self.class_filter.get()
                current_year = self.year_filter.get()
                self.class_filter["values"] = ["Все"] + classes
                self.year_filter["values"] = ["Все"] + years
                self.class_filter.set(
                    current_class
                    if current_class in self.class_filter["values"]
                    else "Все"
                )
                self.year_filter.set(
                    current_year
                    if current_year in self.year_filter["values"]
                    else "Все"
                )

            def _get_record_academic_year(self, record):
                """Определяет учебный год для записи."""
                if len(record) > 52 and record[52].strip():
                    return record[52].strip()
                if len(record) > 2 and record[2].strip():
                    d_str = record[2].strip()
                    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%Y.%m.%d"):
                        try:
                            dt = datetime.strptime(d_str, fmt)
                            if dt.month >= 9:
                                return f"{dt.year}-{dt.year + 1}"
                            else:
                                return f"{dt.year - 1}-{dt.year}"
                        except ValueError:
                            pass
                return ""

            def _schedule_filter(self, event=None):
                """Откладывает фильтрацию, чтобы не грузить картинки на каждый символ."""
                if self._filter_after_id is not None:
                    try:
                        self.root.after_cancel(self._filter_after_id)
                    except Exception:
                        pass
                self._filter_after_id = self.root.after(220, self.apply_filter)

            def apply_filter(self):
                """Фильтрует записи по поиску, классу, году и проблемности."""
                query = self.search_var.get().strip().lower()
                selected_class = self.class_filter.get().strip()
                selected_year = self.year_filter.get().strip()
                only_problem = bool(self.problem_var.get())

                filtered_indices = []
                for index, record in enumerate(self.records):
                    if selected_year and selected_year != "Все":
                        if self._get_record_academic_year(record) != selected_year:
                            continue
                    if (
                        selected_class
                        and selected_class != "Все"
                        and (
                            len(record) <= 3
                            or record[3].strip() != selected_class
                        )
                    ):
                        continue
                    if only_problem and not self._is_problem_record(record):
                        continue
                    if query:
                        haystack = " ".join(
                            str(value) for value in record[:7]
                        ).lower()
                        haystack += " " + " ".join(
                            str(value) for value in record[48:53]
                        ).lower()
                        if query not in haystack:
                            continue
                    filtered_indices.append(index)

                self.filtered_indices = filtered_indices
                self._filter_after_id = None
                self.update_display(filtered_indices)

            def clear_filter(self):
                """Сбрасывает все фильтры и показывает все записи."""
                self.search_var.set("")
                self.class_filter.set("Все")
                self.year_filter.set("Все")
                self.problem_var.set(False)
                if hasattr(self, "filtered_indices"):
                    del self.filtered_indices
                self.update_display()

            def save_changes(self):
                """Сохраняет changes."""
                if self.current_record_index == -1:
                    return

                record = self.records[self.current_record_index]
                changes_for_cascade = []


                for idx in range(27, 37):
                    old_score = record[idx] if idx < len(record) else "0"
                    new_score = self.field_entries[idx].get()

                    if old_score != new_score:
                        img_idx, ans_idx = idx - 20, idx - 10
                        changes_for_cascade.append(
                            {
                                "task_idx": idx,
                                "task_num": idx - 26,
                                "image": self.field_entries[img_idx].get(),
                                "answer": self.field_entries[ans_idx].get(),
                                "new_score": new_score,
                            }
                        )


                for idx in range(58):
                    value = self.field_entries[idx].get()
                    if idx < len(record):
                        record[idx] = value
                    else:
                        while len(record) <= idx:
                            record.append("")
                        record[idx] = value

                self._recalculate_single_row(record)


                affected_data = []
                if changes_for_cascade:
                    for r in self.records:
                        if r is record:
                            continue
                        student_changes = []
                        for c in changes_for_cascade:

                            if (
                                len(r) > c["task_idx"]
                                and r[c["task_idx"] - 20] == c["image"]
                                and r[c["task_idx"] - 10] == c["answer"]
                                and r[c["task_idx"]] != c["new_score"]
                            ):
                                student_changes.append(
                                    {
                                        "idx": c["task_idx"],
                                        "val": c["new_score"],
                                        "num": c["task_num"],
                                    }
                                )

                        if student_changes:
                            affected_data.append(
                                {
                                    "record": r,
                                    "name": f"{r[4] if len(r) > 4 else ''} {r[5] if len(r) > 5 else ''}",
                                    "class": r[3] if len(r) > 3 else "",
                                    "date": r[2] if len(r) > 2 else "",
                                    "changes": student_changes,
                                }
                            )

                if affected_data and self._show_cascade_dialog(affected_data):
                    for data in affected_data:
                        for ch in data["changes"]:
                            data["record"][ch["idx"]] = ch["val"]
                        self._recalculate_single_row(data["record"])
                    messagebox.showinfo(
                        "Каскад", f"Обновлено записей: {len(affected_data)}"
                    )

                self.edited = True
                self.save_btn.config(state=tk.NORMAL)
                self._session_cache.clear()
                self.update_display()
                self._reselect_current_record()

            def _show_cascade_dialog(self, affected_data):
                """Отрисовывает окно с таблицей кого затронут изменения и ждет решения пользователя"""
                dialog = tk.Toplevel(self.root)
                dialog.title("Подтверждение каскадного обновления")
                dialog.geometry("800x400")
                dialog.transient(self.root)
                Utils.safe_grab_set(dialog)

                self.cascade_result = False

                lbl = ttk.Label(
                    dialog,
                    text=f"Найдено {len(affected_data)} совпадений у других учеников. Применить изменения ко всем?",
                    font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                )
                lbl.pack(pady=10)


                columns = ("name", "class", "date", "task", "old", "new")
                tree = ttk.Treeview(dialog, columns=columns, show="headings")
                tree.heading("name", text="Ученик")
                tree.heading("class", text="Класс")
                tree.heading("date", text="Дата")
                tree.heading("task", text="Задание")
                tree.heading("old", text="Был балл")
                tree.heading("new", text="Станет балл")

                tree.column("name", width=250)
                tree.column("class", width=80, anchor="center")
                tree.column("date", width=100, anchor="center")
                tree.column("task", width=80, anchor="center")
                tree.column("old", width=80, anchor="center")
                tree.column("new", width=80, anchor="center")


                for data in affected_data:
                    name = data["name"]
                    cls = data["class"]
                    date = data["date"]
                    for ch in data["changes"]:
                        tree.insert(
                            "",
                            "end",
                            values=(
                                name,
                                cls,
                                date,
                                f"№{ch['task']}",
                                ch["old"],
                                ch["new"],
                            ),
                        )


                vsb = ttk.Scrollbar(dialog, orient="vertical", command=tree.yview)
                tree.configure(yscrollcommand=vsb.set)

                tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=15, pady=5)
                vsb.place(in_=tree, relx=1.0, rely=0, relheight=1.0, anchor="ne")


                btn_frame = ttk.Frame(dialog)
                btn_frame.pack(pady=15)

                def on_yes():
                    """Обрабатывает the yes event."""
                    self.cascade_result = True
                    dialog.destroy()

                def on_no():
                    """Обрабатывает the no event."""
                    self.cascade_result = False
                    dialog.destroy()

                ttk.Button(
                    btn_frame, text="Применить ко всем найденным", command=on_yes
                ).pack(side=tk.LEFT, padx=10)
                ttk.Button(
                    btn_frame, text="Отмена (изменить только текущего)", command=on_no
                ).pack(side=tk.LEFT, padx=10)

                self.root.wait_window(dialog)
                return self.cascade_result

            def _recalculate_total_and_grade(self, record):
                """Вспомогательная функция для пересчета суммы баллов и итоговой оценки"""
                total_score = 0

                for i in range(27, 37):
                    if i < len(record):
                        try:
                            total_score += int(record[i])
                        except ValueError:
                            pass


                if 37 < len(record):
                    record[37] = str(total_score)
                else:
                    while len(record) < 38:
                        record.append("")
                    record[37] = str(total_score)


                if total_score >= 9:
                    grade = "5"
                elif total_score >= 6:
                    grade = "4"
                elif total_score >= 4:
                    grade = "3"
                else:
                    grade = "2"


                if 48 < len(record):
                    record[48] = grade
                else:
                    while len(record) < 49:
                        record.append("")
                    record[48] = grade

            def delete_record(self):
                """Удаляет record."""
                if self.current_record_index == -1:
                    return

                del self.records[self.current_record_index]
                self.edited = True
                self.current_record_index = -1


                self.save_btn.config(state=tk.DISABLED)
                self.delete_btn.config(state=tk.DISABLED)
                self.block_btn.config(state=tk.DISABLED)
                self.cancel_btn.config(state=tk.DISABLED)
                self._clear_details()

                if hasattr(self, "filtered_indices"):
                    self.apply_filter()
                else:
                    self.update_display()

            def cancel_changes(self):
                """Cancel changes."""
                if self.current_record_index != -1:
                    self.display_record(self.current_record_index)

                self.save_btn.config(state=tk.DISABLED)
                self.delete_btn.config(state=tk.DISABLED)
                self.block_btn.config(state=tk.DISABLED)
                self.cancel_btn.config(state=tk.DISABLED)
                self.edited = False
                self._reset_edited_marker()

            def _recalculate_averages(self):
                """Пересчёт среднего балла учеников."""
                try:
                    utils = Utils(_state.filepath)
                    utils.pere_stat()
                except Exception as e:
                    utils = getattr(_state, "utils", None)
                    if utils:
                        try:
                            utils.pere_stat()
                        except Exception as e2:
                            self._show_notification(f"Ошибка: {e2}", is_error=True)
                            return
                    else:
                        self._show_notification(f"Ошибка: {e}", is_error=True)
                        return
                self._show_notification("Пересчёт среднего балла выполнен")

            def _show_notification(self, msg, is_error=False):
                self.notif_label.config(text=msg, bg=Theme.DANGER if is_error else Theme.SUCCESS)
                self.notif_label.pack(side=tk.BOTTOM, fill=tk.X, padx=5, pady=(0, 5))
                self.root.after(3000, lambda: self.notif_label.pack_forget())

            def show_image_for_task(self, field_index):
                """Двойной клик по полю файла открывает это задание."""
                if self.current_record_index == -1:
                    messagebox.showwarning(
                        "Внимание", "Сначала выберите запись!"
                    )
                    return

                task_num = field_index - 6
                if task_num < 1:
                    return
                try:
                    self.records_notebook.select(0)
                except Exception:
                    pass
                self._preview_task(task_num)
                try:
                    self.tasks_tree.selection_set(f"task_{task_num}")
                    self.tasks_tree.focus(f"task_{task_num}")
                    self.tasks_tree.see(f"task_{task_num}")
                except Exception:
                    pass

            def _send_current_image_to_student(self):
                """Отправляет текущее изображение ученику через систему сообщений."""
                if self.current_record_index == -1:
                    return

                if not self.current_image_path:
                    return

                try:

                    record = self.records[self.current_record_index]

                    if len(record) < 7:
                        return

                    class_name = record[3].strip()
                    lname = record[4].strip()
                    fname = record[5].strip()
                    och = record[6].strip()


                    student_id = None
                    db_path_lookup = os.path.join(self.filepath, "database.db")
                    if os.path.exists(db_path_lookup):
                        try:
                            lookup_conn = sqlite3.connect(db_path_lookup)
                            lookup_cur = lookup_conn.cursor()
                            lookup_cur.execute(
                                "SELECT id FROM students "
                                "WHERE COALESCE(klass, '') = ? AND lname = ? "
                                "AND fname = ? AND COALESCE(och, '') = ? LIMIT 1",
                                (class_name, lname, fname, och),
                            )
                            row = lookup_cur.fetchone()
                            lookup_conn.close()
                            if row:
                                student_id = int(row[0])
                        except Exception as ex:
                            print(f"Ошибка поиска student_id: {ex}")

                    if student_id is None:
                        messagebox.showwarning(
                            "Отправка",
                            "Ученик не найден в базе. Проверьте класс и ФИО.",
                        )
                        return

                    try:
                        relative_path = os.path.relpath(
                            self.current_image_path, self.filepath
                        ).replace("\\", "/")
                    except ValueError:
                        relative_path = (
                            f"{self.current_task_number}/"
                            f"{os.path.basename(self.current_image_path)}"
                        )


                    db_path = os.path.join(self.filepath, "database.db")
                    msg_manager = MessageManager(db_path)


                    message_text = f"Задание {self.current_task_number}"
                    msg_manager.send_message(
                        student_id=student_id,
                        sender_type='teacher',
                        message_text=message_text,
                        task_image=relative_path
                    )


                    text_message = f"Здравствуй, {fname}. Перерешай это задание и отправь мне письмо с новым ответом."
                    msg_manager.send_message(
                        student_id=student_id,
                        sender_type='teacher',
                        message_text=text_message,
                        task_image=None
                    )

                    print(f"Изображение и сообщение отправлены ученику {lname} {fname}")


                    self._flash_button_success()
                    self._show_notification(
                        f"Изображение отправлено: {lname} {fname}"
                    )

                except Exception as e:
                    print(f"Ошибка отправки изображения: {e}")

                    self._flash_button_error()
                    import traceback
                    traceback.print_exc()

            def _flash_button_success(self):
                """Мигание кнопки зеленым цветом при успешной отправке."""
                original_bg = self.send_image_btn.cget("bg")
                original_fg = self.send_image_btn.cget("fg")

                def flash(count=0):
                    if count < 6:
                        if count % 2 == 0:
                            self.send_image_btn.configure(
                                bg=Theme.SUCCESS, fg="white"
                            )
                        else:
                            self.send_image_btn.configure(
                                bg=original_bg, fg=original_fg
                            )
                        self.root.after(200, lambda: flash(count + 1))
                    else:
                        self.send_image_btn.configure(
                            bg=original_bg, fg=original_fg
                        )

                flash()

            def _flash_button_error(self):
                """Мигание кнопки красным цветом при ошибке."""
                original_bg = self.send_image_btn.cget("bg")
                original_fg = self.send_image_btn.cget("fg")

                def flash(count=0):
                    if count < 6:
                        if count % 2 == 0:
                            self.send_image_btn.configure(
                                bg=Theme.DANGER, fg="white"
                            )
                        else:
                            self.send_image_btn.configure(
                                bg=original_bg, fg=original_fg
                            )
                        self.root.after(200, lambda: flash(count + 1))
                    else:
                        self.send_image_btn.configure(
                            bg=original_bg, fg=original_fg
                        )

                flash()

            def show_class_stats_dialog(self):
                """Показывает диалог выбора класса и периода, затем открывает окно статистики"""
                class_selector = tk.Toplevel()
                class_selector.title("Выбор класса и периода")
                class_selector.geometry("400x300")


                tk.Label(
                    class_selector, text="Выберите класс:", font=(Theme.FONT_FAMILY_UI, 10, "bold")
                ).pack(pady=10)

                class_var = tk.StringVar()
                class_combo = ttk.Combobox(
                    class_selector,
                    textvariable=class_var,
                    values=_state.utils.load_class_list(),
                    state="readonly",
                    width=30,
                )
                class_combo.pack(pady=5)


                period_frame = ttk.LabelFrame(class_selector, text="Период", padding=10)
                period_frame.pack(pady=15, padx=20, fill=tk.BOTH)


                from_frame = ttk.Frame(period_frame)
                from_frame.pack(fill=tk.X, pady=5)
                tk.Label(from_frame, text="С:", width=5).pack(side=tk.LEFT)
                date_from = DateEntry(
                    from_frame,
                    width=25,
                    background="darkblue",
                    foreground="white",
                    borderwidth=2,
                    date_pattern="dd.mm.yyyy",
                )
                date_from.pack(side=tk.LEFT, padx=5)


                to_frame = ttk.Frame(period_frame)
                to_frame.pack(fill=tk.X, pady=5)
                tk.Label(to_frame, text="По:", width=5).pack(side=tk.LEFT)
                date_to = DateEntry(
                    to_frame,
                    width=25,
                    background="darkblue",
                    foreground="white",
                    borderwidth=2,
                    date_pattern="dd.mm.yyyy",
                )
                date_to.pack(side=tk.LEFT, padx=5)


                date_to.set_date(datetime.now())
                date_from.set_date(
                    datetime.now().replace(
                        month=datetime.now().month - 1 if datetime.now().month > 1 else 12
                    )
                )

                def on_select():
                    """Обрабатывает the select event."""
                    selected_class = class_var.get()
                    if not selected_class:
                        messagebox.showwarning("Внимание", "Выберите класс")
                        return

                    date_from_val = date_from.get_date()
                    date_to_val = date_to.get_date()

                    if date_from_val > date_to_val:
                        messagebox.showwarning(
                            "Внимание", "Дата 'С' не может быть больше даты 'По'"
                        )
                        return

                    class_selector.destroy()
                    self.show_student_dynamics(selected_class, date_from_val, date_to_val)

                ttk.Button(
                    class_selector, text="Показать статистику", command=on_select
                ).pack(pady=15)

            def show_student_dynamics(self, selected_class, date_from, date_to):
                """Показывает окно с динамикой баллов учеников выбранного класса за выбранный период"""


                period_str = (
                    f"{date_from.strftime('%d.%m.%Y')} - {date_to.strftime('%d.%m.%Y')}"
                )

                dynamics_window = tk.Toplevel()
                dynamics_window.title(
                    f"Динамика баллов - {selected_class} класс ({period_str})"
                )
                dynamics_window.geometry("1400x800")
                dynamics_window.configure(bg=Theme.BG_BASE)


                student_data = {}

                try:
                    file_content = test_history_repo.read_legacy_lines(
                        os.path.join(_state.filepath, "database.db")
                    )

                    if not file_content:
                        messagebox.showerror(
                            "Ошибка", "В test_history нет записей"
                        )
                        dynamics_window.destroy()
                        return

                    for line in file_content:
                        parts = line.strip().split("|")
                        if len(parts) < 49:
                            continue

                        class_name = parts[3].strip()
                        if class_name != selected_class:
                            continue

                        surname = parts[4].strip()
                        name = parts[5].strip()
                        full_name = f"{surname} {name}"
                        date_str = parts[2].strip()


                        try:

                            date_formats = ["%d.%m.%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y.%m.%d"]
                            record_date = None
                            for fmt in date_formats:
                                try:
                                    record_date = datetime.strptime(date_str, fmt).date()
                                    break
                                except ValueError:
                                    continue

                            if (
                                record_date is None
                                or record_date < date_from
                                or record_date > date_to
                            ):
                                continue
                        except Exception:
                            continue

                        try:
                            score = int(parts[37].strip())
                        except Exception:
                            score = 0

                        if full_name not in student_data:
                            student_data[full_name] = []
                        student_data[full_name].append((date_str, score))

                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")
                    dynamics_window.destroy()
                    return

                if not student_data:
                    messagebox.showinfo(
                        "Информация",
                        f"Нет данных для класса {selected_class} за период {period_str}",
                    )
                    dynamics_window.destroy()
                    return


                for student in student_data:
                    student_data[student].sort(key=lambda x: x[0])

                header_frame = ttk.Frame(dynamics_window)
                header_frame.pack(fill=tk.X, padx=20, pady=15)

                title_label = tk.Label(
                    header_frame,
                    text=f"Статистика по классу {selected_class}",
                    font=(Theme.FONT_FAMILY_UI, 18, "bold"),
                    bg=Theme.BG_BASE,
                    fg="#2c3e50",
                )
                title_label.pack()

                info_label = tk.Label(
                    header_frame,
                    text=f"Период: {period_str} | Количество учеников: {len(student_data)}",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    bg=Theme.BG_BASE,
                    fg="#7f8c8d",
                )
                info_label.pack()


                main_frame = ttk.Frame(dynamics_window)
                main_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

                canvas = tk.Canvas(main_frame, bg=Theme.BG_BASE, highlightthickness=0)
                scrollbar = ttk.Scrollbar(
                    main_frame, orient="vertical", command=canvas.yview
                )
                scrollable_frame = ttk.Frame(canvas)

                scrollable_frame.bind(
                    "<Configure>",
                    lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
                )

                canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
                canvas.configure(yscrollcommand=scrollbar.set)


                colors = [
                    "#3498db",
                    "#e74c3c",
                    "#2ecc71",
                    "#f39c12",
                    "#9b59b6",
                    "#1abc9c",
                    "#e67e22",
                    "#34495e",
                    "#16a085",
                    "#c0392b",
                ]

                num_students = len(student_data)
                fig = Figure(
                    figsize=(14, max(num_students * 1.8 + 1, 7)), facecolor=Theme.BG_BASE
                )


                fig.suptitle(
                    f"Статистика по классу {selected_class} ({period_str})\nКоличество учеников: {len(student_data)}",
                    fontsize=16,
                    fontweight="bold",
                    color="#2c3e50",
                    y=0.995,
                )

                for idx, (student_name, scores) in enumerate(
                    sorted(student_data.items()), 1
                ):
                    ax = fig.add_subplot(num_students, 1, idx)
                    ax.set_facecolor(Theme.BG_PANEL)

                    dates = [item[0] for item in scores]
                    score_values = [item[1] for item in scores]

                    color = colors[(idx - 1) % len(colors)]


                    avg_score = sum(score_values) / len(score_values)
                    avg_grade = _state.utils.calculate_grade(avg_score)


                    ax.plot(
                        dates,
                        score_values,
                        marker="o",
                        linestyle="-",
                        linewidth=2.5,
                        markersize=9,
                        color=color,
                        markerfacecolor=color,
                        markeredgecolor="white",
                        markeredgewidth=2,
                    )

                    ax.fill_between(range(len(dates)), score_values, alpha=0.2, color=color)


                    for i, score in enumerate(score_values):
                        grade = _state.utils.calculate_grade(score)
                        label_text = f"{grade} ({score})"
                        ax.annotate(
                            label_text,
                            (i, score),
                            textcoords="offset points",
                            xytext=(0, 8),
                            ha="center",
                            fontsize=9,
                            fontweight="bold",
                            bbox=dict(
                                boxstyle="round,pad=0.4",
                                facecolor=color,
                                alpha=0.7,
                                edgecolor="white",
                                linewidth=1.5,
                            ),
                            color="white",
                        )


                    ax.set_ylabel("Баллы", fontsize=10, fontweight="bold", color="#2c3e50")
                    ax.set_title(
                        f"{student_name} | Средняя оценка: {avg_grade} ({avg_score:.1f})",
                        fontsize=12,
                        fontweight="bold",
                        color="#2c3e50",
                        pad=10,
                    )
                    ax.grid(True, alpha=0.3, linestyle="--", linewidth=0.8)
                    ax.set_ylim(-0.5, 11)
                    ax.set_xlim(-0.5, len(dates) - 0.5)


                    ax.spines["top"].set_visible(False)
                    ax.spines["right"].set_visible(False)
                    ax.spines["left"].set_color("#bdc3c7")
                    ax.spines["bottom"].set_color("#bdc3c7")


                    ax.set_xticks(range(len(dates)))
                    ax.set_xticklabels(dates, rotation=30, ha="right", fontsize=8)
                    ax.tick_params(colors="#7f8c8d", labelsize=9)


                    ax.axhline(
                        y=avg_score, color=color, linestyle=":", linewidth=1.5, alpha=0.5
                    )

                fig.tight_layout(pad=2.0, rect=[0, 0, 1, 0.98])


                canvas_plot = FigureCanvasTkAgg(fig, master=scrollable_frame)
                canvas_plot.draw()
                canvas_plot.get_tk_widget().pack(fill=tk.BOTH, expand=True)

                canvas.pack(side="left", fill="both", expand=True)
                scrollbar.pack(side="right", fill="y")

                def save_to_pdf():
                    """Функция сохранения в PDF"""
                    default_filename = f"Статистика_{selected_class}_класс_{date_from.strftime('%d%m%Y')}-{date_to.strftime('%d%m%Y')}.pdf"

                    pdf_path = filedialog.asksaveasfilename(
                        defaultextension=".pdf",
                        initialfile=default_filename,
                        filetypes=[("PDF файлы", "*.pdf"), ("Все файлы", "*.*")],
                        title="Сохранить статистику в PDF",
                    )

                    if pdf_path:
                        try:
                            fig.savefig(
                                pdf_path, format="pdf", bbox_inches="tight", dpi=300
                            )
                            messagebox.showinfo(
                                "Успех", f"Статистика сохранена в:\n{pdf_path}"
                            )
                        except Exception as e:
                            messagebox.showerror(
                                "Ошибка", f"Не удалось сохранить PDF:\n{e}"
                            )


                button_frame = ttk.Frame(dynamics_window)
                button_frame.pack(fill=tk.X, padx=20, pady=15)

                save_btn = ttk.Button(
                    button_frame, text="Сохранить в PDF", command=save_to_pdf
                )
                save_btn.pack(side=tk.LEFT, padx=5)

                close_btn = ttk.Button(
                    button_frame, text="✖ Закрыть", command=dynamics_window.destroy
                )
                close_btn.pack(side=tk.RIGHT, padx=5)

            def _show_theory_settings(self):
                """Показать окно настроек доступа к теории."""
                settings_window = tk.Toplevel(self.root)
                settings_window.title("Уровень теории")
                settings_window.geometry("800x550")
                settings_window.resizable(False, False)
                Utils.safe_grab_set(settings_window)
                settings_window.configure(bg=Theme.BG_BASE)

                settings_window.update_idletasks()
                x = (settings_window.winfo_screenwidth() // 2) - (800 // 2)
                y = (settings_window.winfo_screenheight() // 2) - (550 // 2)
                settings_window.geometry(f"+{x}+{y}")

                header_frame = tk.Frame(settings_window, bg=Theme.PRIMARY, height=70)
                header_frame.pack(fill=tk.X)
                header_frame.pack_propagate(False)

                header_label = tk.Label(
                    header_frame,
                    text="Настройки уровня доступа к теории",
                    font=(Theme.FONT_FAMILY_UI, 18, "bold"),
                    bg=Theme.PRIMARY,
                    fg="white"
                )
                header_label.pack(expand=True)


                main_container = tk.Frame(settings_window, bg=Theme.BG_BASE)
                main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)


                card_frame = tk.Frame(main_container, bg="white", relief=tk.RAISED, bd=1)
                card_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)


                current_level = self._read_theory_level()


                current_label = tk.Label(
                    card_frame,
                    text=f"Текущий уровень: {current_level}",
                    font=(Theme.FONT_FAMILY_UI, 22, "bold"),
                    bg="white",
                    fg=Theme.PRIMARY
                )
                current_label.pack(pady=(30, 20))


                slider_container = tk.Frame(card_frame, bg="white")
                slider_container.pack(pady=20)

                slider_var = tk.IntVar(value=current_level)

                def on_slider_move(value):
                    """Обработчик изменения слайдера"""
                    level = int(float(value))
                    slider_var.set(level)
                    current_label.config(text=f"Текущий уровень: {level}")
                    description_label.config(text=self._get_level_description(level))

                slider = tk.Scale(
                    slider_container,
                    from_=-1,
                    to=2,
                    orient=tk.HORIZONTAL,
                    variable=slider_var,
                    length=500,
                    width=30,
                    sliderlength=50,
                    bg="white",
                    fg=Theme.PRIMARY,
                    troughcolor=Theme.BORDER,
                    activebackground=Theme.PRIMARY_PRESSED,
                    highlightthickness=0,
                    font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                    resolution=1,
                    showvalue=0,
                    command=on_slider_move
                )
                slider.set(current_level)
                slider.pack()


                labels_container = tk.Frame(card_frame, bg="white", width=500, height=30)
                labels_container.pack(pady=(5, 20))
                labels_container.pack_propagate(False)

                label_texts = ["Отключено", "Уровень 0", "Уровень 1", "Уровень 2"]
                label_positions = [0, 167, 334, 500]

                for i, (text, pos) in enumerate(zip(label_texts, label_positions)):
                    lbl = tk.Label(
                        labels_container,
                        text=text,
                        font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                        bg="white",
                        fg=Theme.TEXT_TERTIARY
                    )
                    lbl.place(x=pos, y=0, anchor="n" if i == 0 else "n" if i == 3 else "n")


                desc_frame = tk.Frame(card_frame, bg="#f8f9fa", relief=tk.FLAT, bd=1)
                desc_frame.pack(fill=tk.X, padx=40, pady=(10, 30))

                description_label = tk.Label(
                    desc_frame,
                    text=self._get_level_description(current_level),
                    font=(Theme.FONT_FAMILY_UI, 13),
                    bg="#f8f9fa",
                    fg=Theme.TEXT_PRIMARY,
                    wraplength=650,
                    justify=tk.CENTER,
                    pady=15
                )
                description_label.pack()


                button_frame = tk.Frame(card_frame, bg="white")
                button_frame.pack(pady=(10, 30))

                def save_settings():
                    """Сохраняет settings."""
                    try:
                        new_level = slider_var.get()


                        old_level = settings_repo.get_int_setting(
                            self.filepath, "theory_perm_level", -999
                        )

                        settings_repo.set_setting(
                            self.filepath, "theory_perm_level", new_level
                        )


                        saved_value = settings_repo.get_int_setting(
                            self.filepath, "theory_perm_level", new_level - 1
                        )

                        if saved_value != new_level:
                            raise Exception(f"Ошибка записи: сохранено {saved_value}, ожидалось {new_level}")


                        _state.utils.filelog(f"Изменен уровень доступа к теории: {old_level} -> {new_level}")


                        messagebox.showinfo(
                            "Успешно",
                            f"Уровень доступа к теории изменен на {new_level}\n\n{self._get_level_description(new_level)}",
                            parent=settings_window
                        )
                        settings_window.destroy()

                    except Exception as e:
                        messagebox.showerror("Ошибка", f"Не удалось сохранить настройки:\n{e}", parent=settings_window)

                save_btn = tk.Button(
                    button_frame,
                    text="Применить",
                    font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                    bg=Theme.PRIMARY,
                    fg="white",
                    activebackground=Theme.PRIMARY_PRESSED,
                    activeforeground="white",
                    relief=tk.FLAT,
                    padx=40,
                    pady=12,
                    cursor="hand2",
                    command=save_settings
                )
                save_btn.pack(side=tk.LEFT, padx=10)

                cancel_btn = tk.Button(
                    button_frame,
                    text="Отмена",
                    font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                    bg=Theme.BORDER,
                    fg=Theme.TEXT_PRIMARY,
                    activebackground="#D0D0D0",
                    activeforeground=Theme.TEXT_PRIMARY,
                    relief=tk.FLAT,
                    padx=40,
                    pady=12,
                    cursor="hand2",
                    command=settings_window.destroy
                )
                cancel_btn.pack(side=tk.LEFT, padx=10)

            def _read_theory_level(self):
                """Читает текущий уровень доступа к теории из таблицы ``settings``."""
                try:
                    return settings_repo.get_int_setting(
                        self.filepath, "theory_perm_level", 1
                    )
                except Exception as e:
                    print(f"Ошибка чтения уровня теории: {e}")
                    return 1

            def _get_level_description(self, level):
                """Возвращает описание уровня доступа."""
                descriptions = {
                    -1: "Теория отключена для всех студентов",
                    0: "Доступ только для уровня 0 (средний балл ≤ 4.0)",
                    1: "Доступ для уровней 0-1 (средний балл ≤ 4.5)",
                    2: "Доступ для всех уровней (все студенты)"
                }
                return descriptions.get(int(level), "Неизвестный уровень")

            def _open_level_reset(self):
                """Открыть окно сброса уровней заданий к эталонным."""
                self._show_level_reset_view()

            def _open_settings(self, parent=None, embedded=False):
                """Открыть настройки отдельным окном или внутри админ-панели."""
                if embedded and parent is not None:
                    settings_window = parent
                    settings_window.configure(bg="#EEF2FF")
                else:
                    settings_window = tk.Toplevel(self.root)
                    settings_window.title("Настройки программы")
                    settings_window.resizable(True, True)
                    settings_window.configure(bg="#EEF2FF")

                    screen_w = settings_window.winfo_screenwidth()
                    screen_h = settings_window.winfo_screenheight()
                    width = min(1180, max(1000, screen_w - 120))
                    height = min(880, max(750, screen_h - 60))
                    x = (screen_w - width) // 2
                    y = (screen_h - height) // 2
                    settings_window.geometry(f"{width}x{height}+{x}+{y}")
                    settings_window.minsize(min(1160, width), min(700, height))

                    settings_window.lift()
                    settings_window.attributes('-topmost', True)
                    settings_window.after(100, lambda: settings_window.attributes('-topmost', False))
                    settings_window.focus_force()

                # Палитра как в Qt-окне «Тестирование — выбор ученика»:
                # светло-сиреневый фон, белые поверхности, синий акцент.
                settings_bg = "#EEF2FF"
                settings_surface = "#FFFFFF"
                settings_border = "#E2E8F0"
                settings_text = "#0F172A"
                settings_muted = "#334155"
                settings_primary = "#2563EB"
                settings_primary_hover = "#1D4ED8"
                settings_primary_soft = "#DBEAFE"
                settings_primary_pale = "#EFF6FF"
                settings_primary_border = "#BFDBFE"

                # ---- Шапка в стиле «Редактора навыков заданий» ----
                header_card = tk.Frame(
                    settings_window,
                    bg=settings_surface,
                    highlightbackground=settings_border,
                    highlightthickness=1,
                )
                header_card.pack(fill="x", padx=16, pady=(14, 12))

                header_inner = tk.Frame(header_card, bg=settings_surface)
                header_inner.pack(fill="x", padx=18, pady=12)

                icon_box = tk.Frame(
                    header_inner, bg=settings_primary_soft, width=46, height=46
                )
                icon_box.pack(side="left", padx=(0, 12))
                icon_box.pack_propagate(False)
                tk.Label(
                    icon_box,
                    text="⚙",
                    font=("Segoe UI Symbol", 20),
                    bg=settings_primary_soft,
                    fg=settings_primary,
                ).pack(expand=True)

                title_col = tk.Frame(header_inner, bg=settings_surface)
                title_col.pack(side="left", fill="y")

                title_row = tk.Frame(title_col, bg=settings_surface)
                title_row.pack(anchor="w")
                tk.Label(
                    title_row,
                    text="Настройки программы",
                    font=(Theme.FONT_FAMILY_UI, 18, "bold"),
                    bg=settings_surface,
                    fg=settings_text,
                ).pack(side="left")
                tk.Label(
                    title_row,
                    text="ОГЭ",
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                    bg=settings_primary_soft,
                    fg=settings_primary,
                    padx=8,
                    pady=2,
                ).pack(side="left", padx=(8, 0))

                tk.Label(
                    title_col,
                    text="Параметры, оценивание и данные",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    bg=settings_surface,
                    fg="#64748B",
                ).pack(anchor="w", pady=(3, 0))

                header_actions = tk.Frame(header_inner, bg=settings_surface)
                header_actions.pack(side="right", fill="y")

                self._init_settings_table()

                # ---- Основная область: меню слева, раздел справа ----
                body = tk.Frame(settings_window, bg=settings_bg)
                body.pack(fill="both", expand=True, padx=16, pady=(0, 16))

                sidebar_card = tk.Frame(
                    body,
                    bg=settings_surface,
                    width=260,
                    highlightbackground=settings_border,
                    highlightthickness=1,
                )
                sidebar_card.pack(side="left", fill="y")
                sidebar_card.pack_propagate(False)

                sidebar_menu = tk.Frame(sidebar_card, bg=settings_surface)
                sidebar_menu.pack(fill="both", expand=True)

                tk.Label(
                    sidebar_menu,
                    text="РАЗДЕЛЫ",
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                    bg=settings_surface,
                    fg="#94A3B8",
                ).pack(anchor="w", padx=18, pady=(16, 8))

                tk.Frame(
                    sidebar_menu, bg=settings_border, height=1
                ).pack(fill="x", padx=14, pady=(0, 8))

                tk.Label(
                    sidebar_menu,
                    text="Изменения применяются\nпосле сохранения",
                    font=(Theme.FONT_FAMILY_UI, 9),
                    bg=settings_surface,
                    fg="#94A3B8",
                    justify="left",
                ).pack(side="bottom", anchor="w", padx=18, pady=14)

                content_card = tk.Frame(
                    body,
                    bg=settings_surface,
                    highlightbackground=settings_border,
                    highlightthickness=1,
                )
                content_card.pack(side="left", fill="both", expand=True, padx=(12, 0))

                content_inner = tk.Frame(content_card, bg=settings_surface)
                content_inner.pack(fill="both", expand=True, padx=8, pady=8)

                # ---- Стили ttk: белые поля и аккуратные кнопки ----
                style = ttk.Style(settings_window)
                try:
                    style.theme_use("clam")
                except Exception:
                    pass

                style.configure(
                    "Settings.TEntry",
                    fieldbackground=settings_surface,
                    background=settings_surface,
                    foreground=settings_text,
                    bordercolor=settings_border,
                    lightcolor=settings_border,
                    darkcolor=settings_border,
                    padding=(8, 5),
                )
                style.map(
                    "Settings.TEntry",
                    bordercolor=[("focus", settings_primary)],
                    lightcolor=[("focus", settings_primary)],
                    darkcolor=[("focus", settings_primary)],
                )

                style.configure(
                    "Settings.TButton",
                    font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                    background=settings_surface,
                    foreground=settings_primary,
                    bordercolor=settings_border,
                    lightcolor=settings_border,
                    darkcolor=settings_border,
                    padding=(12, 6),
                    relief="flat",
                )
                style.map(
                    "Settings.TButton",
                    background=[
                        ("active", settings_primary_soft),
                        ("pressed", settings_primary_soft),
                    ],
                    foreground=[
                        ("active", settings_primary_hover),
                        ("pressed", settings_primary_hover),
                    ],
                    bordercolor=[
                        ("active", settings_primary),
                        ("pressed", settings_primary),
                    ],
                )

                style.configure(
                    "Settings.TCombobox",
                    fieldbackground=settings_surface,
                    background=settings_surface,
                    foreground=settings_text,
                    bordercolor=settings_border,
                    lightcolor=settings_border,
                    darkcolor=settings_border,
                    arrowcolor=settings_primary,
                    padding=(8, 5),
                )
                style.map(
                    "Settings.TCombobox",
                    fieldbackground=[("readonly", settings_surface)],
                    bordercolor=[("focus", settings_primary)],
                    lightcolor=[("focus", settings_primary)],
                    darkcolor=[("focus", settings_primary)],
                )

                style.configure(
                    "Settings.TSpinbox",
                    fieldbackground=settings_surface,
                    background=settings_surface,
                    foreground=settings_text,
                    bordercolor=settings_border,
                    lightcolor=settings_border,
                    darkcolor=settings_border,
                    arrowcolor=settings_primary,
                    padding=(8, 5),
                )
                style.map(
                    "Settings.TSpinbox",
                    fieldbackground=[("readonly", settings_surface)],
                    bordercolor=[("focus", settings_primary)],
                    lightcolor=[("focus", settings_primary)],
                    darkcolor=[("focus", settings_primary)],
                )

                for radio_style in ("Settings.TRadiobutton", "Settings.TCheckbutton"):
                    style.configure(
                        radio_style,
                        background=settings_surface,
                        foreground=settings_text,
                        font=(Theme.FONT_FAMILY_UI, 11),
                        padding=(0, 4),
                    )
                    style.map(
                        radio_style,
                        background=[("active", settings_surface)],
                        foreground=[("active", settings_primary)],
                        indicatorbackground=[
                            ("selected", settings_primary),
                            ("!selected", settings_surface),
                        ],
                        indicatorforeground=[
                            ("selected", settings_surface),
                            ("!selected", settings_border),
                        ],
                        upperbordercolor=[
                            ("selected", settings_primary),
                            ("!selected", settings_border),
                        ],
                        lowerbordercolor=[
                            ("selected", settings_primary),
                            ("!selected", settings_border),
                        ],
                    )

                style.configure(
                    "Settings.TLabel",
                    background=settings_surface,
                    foreground=settings_text,
                )
                style.configure("Settings.TFrame", background=settings_surface)

                # ---- Меню разделов ----
                section_frames = []
                section_buttons = []
                current_index = [0]

                def _on_menu_enter(index):
                    if current_index[0] != index:
                        section_buttons[index].configure(bg=settings_primary_pale)

                def _on_menu_leave(index):
                    if current_index[0] != index:
                        section_buttons[index].configure(bg=settings_surface)

                def select_section(index):
                    current_index[0] = index
                    for i, frame in enumerate(section_frames):
                        if i == index:
                            frame.pack(fill="both", expand=True)
                        else:
                            frame.pack_forget()
                    for i, button in enumerate(section_buttons):
                        if i == index:
                            button.configure(
                                bg=settings_primary_soft, fg=settings_primary
                            )
                        else:
                            button.configure(bg=settings_surface, fg=settings_muted)

                def add_section(frame, label, icon):
                    index = len(section_frames)
                    section_frames.append(frame)
                    button = tk.Button(
                        sidebar_menu,
                        text=f"{icon}   {label}",
                        font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                        bg=settings_surface,
                        fg=settings_muted,
                        activebackground=settings_primary_soft,
                        activeforeground=settings_primary,
                        bd=0,
                        relief="flat",
                        anchor="w",
                        padx=14,
                        pady=10,
                        cursor="hand2",
                        command=lambda i=index: select_section(i),
                    )
                    button.pack(fill="x", padx=8, pady=1)
                    section_buttons.append(button)
                    button.bind(
                        "<Enter>", lambda _e, i=index: _on_menu_enter(i)
                    )
                    button.bind(
                        "<Leave>", lambda _e, i=index: _on_menu_leave(i)
                    )
                    if index == 0:
                        frame.pack(fill="both", expand=True)
                        button.configure(
                            bg=settings_primary_soft, fg=settings_primary
                        )

                def _flatten_bg(widget):
                    try:
                        parent_bg = widget.cget("bg")
                    except Exception:
                        parent_bg = settings_surface
                    for child in widget.winfo_children():
                        try:
                            child_class = child.winfo_class()
                        except Exception:
                            child_class = ""
                        if child_class in (
                            "Label", "Frame", "Checkbutton", "Radiobutton",
                            "Canvas", "Scale", "Spinbox", "Text", "Listbox",
                        ):
                            try:
                                current_bg = str(child.cget("bg")).lower()
                            except Exception:
                                current_bg = ""
                            if current_bg in (
                                "systembuttonface", "#f0f0f0",
                                "#f3f3f3", "#d9d9d9",
                            ):
                                try:
                                    child.configure(bg=parent_bg)
                                except Exception:
                                    pass
                        _flatten_bg(child)

                def _apply_ttk_styles(widget):
                    for child in widget.winfo_children():
                        try:
                            child_class = child.winfo_class()
                        except Exception:
                            child_class = ""
                        try:
                            if child_class == "TEntry":
                                child.configure(style="Settings.TEntry")
                            elif child_class == "TButton":
                                child.configure(style="Settings.TButton")
                            elif child_class == "TCombobox":
                                child.configure(style="Settings.TCombobox")
                            elif child_class == "TSpinbox":
                                child.configure(style="Settings.TSpinbox")
                            elif child_class == "TRadiobutton":
                                child.configure(style="Settings.TRadiobutton")
                            elif child_class == "TCheckbutton":
                                child.configure(style="Settings.TCheckbutton")
                            elif child_class == "TLabel":
                                child.configure(style="Settings.TLabel")
                        except Exception:
                            pass
                        _apply_ttk_styles(child)


                tab1 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab1, "Организация", "🏢")

                tk.Label(
                    tab1,
                    text="Название организации",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab1,
                    text="Введите название вашей организации:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY
                ).pack(pady=(0, 10), padx=20, anchor="w")

                org_name_entry = ttk.Entry(
                    tab1,
                    width=60,
                    font=(Theme.FONT_FAMILY_UI, 14)
                )
                org_name_entry.pack(pady=10, padx=20, anchor="w")


                current_org_name = self._load_organization_name()
                if current_org_name:
                    org_name_entry.insert(0, current_org_name)


                tab2 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab2, "Путь к данным", "📁")

                tk.Label(
                    tab2,
                    text="Настройка пути к данным",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab2,
                    text="Путь к рабочей директории:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY
                ).pack(pady=(0, 10), padx=20, anchor="w")

                path_frame = tk.Frame(tab2)
                path_frame.pack(pady=10, padx=20, anchor="w", fill="x")

                path_entry = ttk.Entry(
                    path_frame,
                    width=60,
                    font=(Theme.FONT_FAMILY_UI, 14)
                )
                path_entry.pack(side="left", padx=(0, 10))

                current_data_path = self._load_data_path()
                if current_data_path:
                    path_entry.insert(0, current_data_path)

                browse_btn = ttk.Button(
                    path_frame,
                    text="📁 Обзор...",
                    command=lambda: self._browse_folder(path_entry)
                )
                browse_btn.pack(side="left")

                tk.Label(
                    tab2,
                    text="Путь к папке, в которой находится database.db. "
                         "После изменения сохраните настройки и перезапустите программу.",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left",
                ).pack(pady=(6, 10), padx=20, anchor="w")


                tab3 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab3, "Интервал", "⏱")

                tk.Label(
                    tab3,
                    text="Интервал вывода данных",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab3,
                    text="Выберите период для отображения статистики:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY
                ).pack(pady=(0, 20), padx=20, anchor="w")


                start_date, end_date = self._load_date_interval()


                date_start_frame = tk.Frame(tab3)
                date_start_frame.pack(pady=10, padx=40, anchor="w", fill="x")

                tk.Label(
                    date_start_frame,
                    text="Дата начала:",
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    fg=Theme.TEXT_PRIMARY,
                    width=15,
                    anchor="w"
                ).pack(side="left", padx=(0, 10))

                start_date_var = tk.StringVar(master=settings_window)
                start_date_str = start_date.strftime("%Y-%m-%d")

                start_date_entry = ttk.Entry(
                    date_start_frame,
                    textvariable=start_date_var,
                    width=15,
                    font=(Theme.FONT_FAMILY_UI, 11)
                )
                start_date_entry.pack(side="left", padx=(0, 10))
                start_date_entry.insert(0, start_date_str)

                start_cal_btn = ttk.Button(
                    date_start_frame,
                    text="📅 Выбрать",
                    command=lambda: self._open_calendar(start_date_var, start_date),
                    width=12
                )
                start_cal_btn.pack(side="left")


                date_end_frame = tk.Frame(tab3)
                date_end_frame.pack(pady=10, padx=40, anchor="w", fill="x")

                tk.Label(
                    date_end_frame,
                    text="Дата окончания:",
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    fg=Theme.TEXT_PRIMARY,
                    width=15,
                    anchor="w"
                ).pack(side="left", padx=(0, 10))

                end_date_var = tk.StringVar(master=settings_window)
                end_date_str = end_date.strftime("%Y-%m-%d")

                end_date_entry = ttk.Entry(
                    date_end_frame,
                    textvariable=end_date_var,
                    width=15,
                    font=(Theme.FONT_FAMILY_UI, 11)
                )
                end_date_entry.pack(side="left", padx=(0, 10))
                end_date_entry.insert(0, end_date_str)

                end_cal_btn = ttk.Button(
                    date_end_frame,
                    text="📅 Выбрать",
                    command=lambda: self._open_calendar(end_date_var, end_date),
                    width=12
                )
                end_cal_btn.pack(side="left")


                tk.Label(
                    tab3,
                    text="Эти даты используются для фильтрации данных в статистике и отчетах.\nФормат даты: ГГГГ-ММ-ДД (например: 2026-04-24)",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left"
                ).pack(pady=(30, 10), padx=40, anchor="w")


                tab4 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab4, "Теория", "📚")


                main_container = tk.Frame(tab4, bg="white")
                main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

                header_label = tk.Label(
                    main_container,
                    text="Настройки уровня доступа к теории",
                    font=(Theme.FONT_FAMILY_UI, 18, "bold"),
                    bg="white",
                    fg=Theme.PRIMARY
                )
                header_label.pack(pady=(20, 10))


                current_level = self._read_theory_level()


                current_label = tk.Label(
                    main_container,
                    text=f"Текущий уровень: {current_level}",
                    font=(Theme.FONT_FAMILY_UI, 22, "bold"),
                    bg="white",
                    fg=Theme.PRIMARY
                )
                current_label.pack(pady=(20, 20))


                slider_container = tk.Frame(main_container, bg="white")
                slider_container.pack(pady=20)

                theory_level_var = tk.IntVar(value=current_level)

                def on_slider_move(value):
                    """Обработчик изменения слайдера"""
                    level = int(float(value))
                    theory_level_var.set(level)
                    current_label.config(text=f"Текущий уровень: {level}")
                    description_label.config(text=self._get_level_description(level))

                slider = tk.Scale(
                    slider_container,
                    from_=-1,
                    to=2,
                    orient=tk.HORIZONTAL,
                    variable=theory_level_var,
                    length=500,
                    width=30,
                    sliderlength=50,
                    bg="white",
                    fg=Theme.PRIMARY,
                    troughcolor=settings_primary_soft,
                    activebackground=settings_primary_hover,
                    sliderrelief=tk.RAISED,
                    bd=1,
                    highlightthickness=0,
                    font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                    resolution=1,
                    showvalue=0,
                    command=on_slider_move
                )
                slider.set(current_level)
                slider.pack()


                labels_container = tk.Frame(main_container, bg="white", width=500, height=30)
                labels_container.pack(pady=(5, 20))
                labels_container.pack_propagate(False)

                label_texts = ["Отключено", "Уровень 0", "Уровень 1", "Уровень 2"]
                label_positions = [0, 167, 334, 500]

                for i, (text, pos) in enumerate(zip(label_texts, label_positions)):
                    lbl = tk.Label(
                        labels_container,
                        text=text,
                        font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                        bg="white",
                        fg=Theme.TEXT_TERTIARY
                    )
                    # Крайние подписи прижимаем к краям шкалы, чтобы они
                    # не обрезались границей контейнера.
                    if i == 0:
                        anchor = "nw"
                    elif i == len(label_texts) - 1:
                        anchor = "ne"
                    else:
                        anchor = "n"
                    lbl.place(x=pos, y=0, anchor=anchor)


                desc_frame = tk.Frame(
                    main_container,
                    bg=settings_primary_pale,
                    highlightbackground=settings_primary_border,
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                desc_frame.pack(fill=tk.X, padx=40, pady=(10, 30))

                description_label = tk.Label(
                    desc_frame,
                    text=self._get_level_description(current_level),
                    font=(Theme.FONT_FAMILY_UI, 13),
                    bg=settings_primary_pale,
                    fg=Theme.TEXT_PRIMARY,
                    wraplength=650,
                    justify=tk.CENTER,
                    pady=15
                )
                description_label.pack()


                tab5 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab5, "Интернет", "🌐")

                tk.Label(
                    tab5,
                    text="Контроль подключения к интернету",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab5,
                    text="Управление проверкой наличия интернет-соединения во время тестирования:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY
                ).pack(pady=(0, 20), padx=20, anchor="w")


                internet_control = self._load_internet_control()


                internet_var = tk.IntVar(master=settings_window)


                info_frame = tk.Frame(
                    tab5,
                    bg=Theme.PRIMARY_LIGHT,
                    highlightbackground=settings_primary_border,
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                info_frame.pack(fill="x", padx=40, pady=(0, 20))

                tk.Label(
                    info_frame,
                    text="ℹ️ Информация",
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=Theme.PRIMARY_LIGHT,
                    fg=Theme.PRIMARY
                ).pack(pady=(10, 5), padx=15, anchor="w")

                tk.Label(
                    info_frame,
                    text="Когда контроль включен, программа будет отслеживать наличие интернет-соединения.\nПри обнаружении подключения к интернету программа выдаст предупреждение\nи будет ожидать отключения интернета для продолжения работы.",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    bg=Theme.PRIMARY_LIGHT,
                    fg=Theme.TEXT_PRIMARY,
                    justify="left"
                ).pack(pady=(0, 10), padx=15, anchor="w")


                current_status_frame = tk.Frame(
                    tab5,
                    bg="#FFF3CD",
                    highlightbackground="#FDE68A",
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                current_status_frame.pack(fill="x", padx=40, pady=(0, 20))

                tk.Label(
                    current_status_frame,
                    text=f"📁 Текущее значение в файле: {'1 (Контроль включен)' if internet_control == 1 else '0 (Контроль отключен)'}",
                    font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                    bg="#FFF3CD",
                    fg="#856404"
                ).pack(pady=10, padx=15, anchor="w")


                control_frame = tk.Frame(tab5)
                control_frame.pack(pady=20, padx=40, anchor="w")

                ttk.Radiobutton(
                    control_frame,
                    text="🔴 Контроль отключен (интернет разрешен) - значение 0",
                    variable=internet_var,
                    value=0
                ).pack(pady=10, anchor="w")

                ttk.Radiobutton(
                    control_frame,
                    text="🟢 Контроль включен (интернет запрещен) - значение 1",
                    variable=internet_var,
                    value=1
                ).pack(pady=10, anchor="w")


                internet_var.set(internet_control)

                # ---- Голосовой ввод ----
                tk.Label(
                    tab5,
                    text="Голосовой ввод ответов",
                    font=(Theme.FONT_FAMILY_UI, 14, "bold"),
                    fg=Theme.TEXT_PRIMARY
                ).pack(pady=(20, 5), padx=20, anchor="w")

                voice_input = self._load_voice_input()
                voice_input_var = tk.IntVar(master=settings_window)

                voice_frame = tk.Frame(tab5)
                voice_frame.pack(pady=5, padx=40, anchor="w")

                ttk.Radiobutton(
                    voice_frame,
                    text="Отключен",
                    variable=voice_input_var,
                    value=0
                ).pack(pady=5, anchor="w")

                ttk.Radiobutton(
                    voice_frame,
                    text="Включен (рядом с полем ответа появится кнопка Mic)",
                    variable=voice_input_var,
                    value=1
                ).pack(pady=5, anchor="w")

                voice_input_var.set(voice_input)


                # ---- Tab 6: Учебный год и школа ----
                tab6 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab6, "Год и школа", "🎓")

                tk.Label(
                    tab6,
                    text="Настройки учебного года и школы",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY
                ).pack(pady=20, padx=20, anchor="w")

                # Учебный год
                tk.Label(
                    tab6,
                    text="Текущий учебный год:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY
                ).pack(pady=(10, 5), padx=20, anchor="w")

                academic_year_var = tk.StringVar(master=settings_window)
                current_year = self._load_current_academic_year()

                ay_frame = tk.Frame(tab6)
                ay_frame.pack(pady=5, padx=20, anchor="w", fill="x")

                academic_year_combo = ttk.Combobox(
                    ay_frame,
                    textvariable=academic_year_var,
                    width=20,
                    font=(Theme.FONT_FAMILY_UI, 14),
                    state="normal"
                )
                # Предустановленные варианты учебных годов (с запасом на 30 лет)
                import datetime as _dt
                _y = _dt.date.today().year
                ay_options = [f"{y}-{y+1}" for y in range(_y-1, _y+30)]
                academic_year_combo["values"] = ay_options
                if current_year in ay_options:
                    academic_year_combo.set(current_year)
                elif current_year:
                    academic_year_combo.set(current_year)
                else:
                    academic_year_combo.set(ay_options[0])
                academic_year_combo.pack(side="left", padx=(0, 10))

                _ay_dates_frame = tk.Frame(ay_frame)
                _ay_dates_frame.pack(side="left", padx=(10, 0))

                tk.Label(
                    _ay_dates_frame,
                    text="Диапазон года:",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_SECONDARY,
                ).pack(side="left", padx=(0, 4))

                tk.Label(
                    _ay_dates_frame,
                    text="с",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    fg=Theme.TEXT_SECONDARY,
                ).pack(side="left")

                _date_start_var = tk.StringVar(master=settings_window)
                _date_start_entry = ttk.Entry(
                    _ay_dates_frame,
                    textvariable=_date_start_var,
                    width=12,
                    font=(Theme.FONT_FAMILY_UI, 11),
                    state="readonly",
                )
                _date_start_entry.pack(side="left", padx=(2, 5))

                tk.Label(
                    _ay_dates_frame,
                    text="по",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    fg=Theme.TEXT_SECONDARY,
                ).pack(side="left")

                _date_end_var = tk.StringVar(master=settings_window)
                _date_end_entry = ttk.Entry(
                    _ay_dates_frame,
                    textvariable=_date_end_var,
                    width=12,
                    font=(Theme.FONT_FAMILY_UI, 11),
                    state="readonly",
                )
                _date_end_entry.pack(side="left", padx=(2, 0))

                try:
                    from app.core.settings_repo import academic_year_to_date_range
                    _ay_s, _ay_e = academic_year_to_date_range(
                        academic_year_combo.get()
                    )
                    _date_start_var.set(_ay_s)
                    _date_end_var.set(_ay_e)
                except Exception:
                    try:
                        _ld_start, _ld_end = self._load_date_interval()
                        _date_start_var.set(_ld_start.strftime("%Y-%m-%d"))
                        _date_end_var.set(_ld_end.strftime("%Y-%m-%d"))
                    except Exception:
                        pass

                def _update_dates_from_year(*_args):
                    try:
                        from app.core.settings_repo import academic_year_to_date_range
                        s, e = academic_year_to_date_range(academic_year_var.get())
                        _date_start_var.set(s)
                        _date_end_var.set(e)
                    except Exception:
                        pass

                academic_year_var.trace_add("write", _update_dates_from_year)

                tk.Label(
                    tab6,
                    text=(
                        "Диапазон учебного года показан справочно. Период для статистики "
                        "и отчётов задаётся на вкладке «Период» и хранится в базе по пути "
                        "из set.txt."
                    ),
                    font=(Theme.FONT_FAMILY_UI, 9),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left",
                ).pack(pady=(4, 10), padx=20, anchor="w")

                tk.Label(
                    tab6,
                    text="Школа:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY
                ).pack(pady=(15, 5), padx=20, anchor="w")

                school_entry = ttk.Entry(
                    tab6,
                    width=60,
                    font=(Theme.FONT_FAMILY_UI, 14)
                )
                school_entry.pack(pady=5, padx=20, anchor="w")

                current_school = self._load_current_school()
                if current_school:
                    school_entry.insert(0, current_school)

                tk.Label(
                    tab6,
                    text="Этот год и школа будут проставлены всем новым ученикам при импорте.\n"
                         "Статистика отфильтруется по выбранному учебному году.",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left"
                ).pack(pady=(30, 4), padx=40, anchor="w")

                tk.Label(
                    tab6,
                    text=f"Сохраняется в: {os.path.join(self.filepath, 'database.db')}",
                    font=(Theme.FONT_FAMILY_UI, 9),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left",
                ).pack(pady=(0, 10), padx=40, anchor="w")


                # Импорт учеников
                import_frame = tk.Frame(tab6)
                import_frame.pack(pady=10, padx=20, anchor="w", fill="x")

                import_btn = tk.Button(
                    import_frame,
                    text="📥 Импорт учеников из файла",
                    width=30,
                    height=2,
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=settings_primary,
                    fg="white",
                    activebackground=settings_primary_hover,
                    activeforeground="white",
                    bd=0,
                    relief="flat",
                    cursor="hand2",
                    command=lambda: self._import_students(
                        academic_year_var, school_entry
                    )
                )
                import_btn.pack(side="left", padx=5)
                import_btn.bind(
                    "<Enter>",
                    lambda _e: import_btn.configure(bg=settings_primary_hover),
                )
                import_btn.bind(
                    "<Leave>",
                    lambda _e: import_btn.configure(bg=settings_primary),
                )

                tk.Label(
                    import_frame,
                    text="(TXT/TSV: класс, фамилия, имя, отчество, балл, уровень)",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_MUTED
                ).pack(side="left", padx=10)


                # ---- Tab 7: Параметры предмета ----
                tab_params = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab_params, "Предмет", "📘")

                tk.Label(
                    tab_params,
                    text="Параметры предмета",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY,
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab_params,
                    text="Название предмета:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY,
                ).pack(pady=(0, 5), padx=20, anchor="w")

                subject_name_var = tk.StringVar(
                    master=settings_window, value=self._load_subject_name()
                )
                subject_name_entry = ttk.Entry(
                    tab_params,
                    textvariable=subject_name_var,
                    width=60,
                    font=(Theme.FONT_FAMILY_UI, 14),
                )
                subject_name_entry.pack(pady=(0, 16), padx=20, anchor="w")

                tk.Label(
                    tab_params,
                    text="Например: Информатике, Физике. В программе будет отображаться «ОГЭ по …».",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left",
                ).pack(pady=(0, 16), padx=20, anchor="w")

                tk.Label(
                    tab_params,
                    text="Количество вопросов в предмете:",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY,
                ).pack(pady=(0, 5), padx=20, anchor="w")

                task_count_var = tk.IntVar(
                    master=settings_window, value=self._load_task_count()
                )
                task_count_spin = ttk.Spinbox(
                    tab_params,
                    from_=1,
                    to=100,
                    textvariable=task_count_var,
                    width=8,
                    font=(Theme.FONT_FAMILY_UI, 12),
                )
                task_count_spin.pack(pady=(0, 12), padx=20, anchor="w")

                tk.Label(
                    tab_params,
                    text="Количество вопросов — сколько заданий формируется в одном варианте (1–100).",
                    font=(Theme.FONT_FAMILY_UI, 10),
                    fg=Theme.TEXT_MUTED,
                    wraplength=700,
                    justify="left",
                ).pack(pady=(16, 10), padx=20, anchor="w")


                # ---- Tab 8: Критерии оценок ----
                tab7 = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab7, "Оценки", "⭐")

                tk.Label(
                    tab7,
                    text="Критерии оценивания (шкала перевода баллов)",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY,
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab7,
                    text="Укажите минимальное количество первичных баллов для каждой оценки.\n"
                         "Шкала используется при завершении тестирования и отображении успеваемости.",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    fg=Theme.TEXT_TERTIARY,
                    justify="left",
                ).pack(pady=(0, 15), padx=20, anchor="w")

                current_thresholds = self._load_grade_thresholds()
                grade_5_var = tk.IntVar(master=settings_window, value=current_thresholds.get("grade_5_min", 9))
                grade_4_var = tk.IntVar(master=settings_window, value=current_thresholds.get("grade_4_min", 6))
                grade_3_var = tk.IntVar(master=settings_window, value=current_thresholds.get("grade_3_min", 4))
                grade_2_var = tk.IntVar(master=settings_window, value=current_thresholds.get("grade_2_min", 0))

                grades_card = tk.Frame(
                    tab7,
                    bg=settings_surface,
                    highlightbackground=settings_border,
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                grades_card.pack(fill="x", padx=20, pady=10)

                # 5 (Отлично)
                row5 = tk.Frame(grades_card, bg=Theme.BG_PANEL)
                row5.pack(fill="x", padx=15, pady=8)
                tk.Label(
                    row5, text="5", font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=Theme.SUCCESS, fg="white", width=3
                ).pack(side="left", padx=(0, 10))
                tk.Label(
                    row5, text="Оценка «5» (отлично) — от скольких баллов:",
                    font=(Theme.FONT_FAMILY_UI, 12), bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY
                ).pack(side="left")
                spin_5 = ttk.Spinbox(
                    row5, from_=1, to=100, textvariable=grade_5_var, width=6,
                    font=(Theme.FONT_FAMILY_UI, 12)
                )
                spin_5.pack(side="right", padx=10)

                # 4 (Хорошо)
                row4 = tk.Frame(grades_card, bg=Theme.BG_PANEL)
                row4.pack(fill="x", padx=15, pady=8)
                tk.Label(
                    row4, text="4", font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=Theme.PRIMARY, fg="white", width=3
                ).pack(side="left", padx=(0, 10))
                tk.Label(
                    row4, text="Оценка «4» (хорошо) — от скольких баллов:",
                    font=(Theme.FONT_FAMILY_UI, 12), bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY
                ).pack(side="left")
                spin_4 = ttk.Spinbox(
                    row4, from_=1, to=100, textvariable=grade_4_var, width=6,
                    font=(Theme.FONT_FAMILY_UI, 12)
                )
                spin_4.pack(side="right", padx=10)

                # 3 (Удовлетворительно)
                row3 = tk.Frame(grades_card, bg=Theme.BG_PANEL)
                row3.pack(fill="x", padx=15, pady=8)
                tk.Label(
                    row3, text="3", font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg="#F59E0B", fg="white", width=3
                ).pack(side="left", padx=(0, 10))
                tk.Label(
                    row3, text="Оценка «3» (удовлетворительно) — от скольких баллов:",
                    font=(Theme.FONT_FAMILY_UI, 12), bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY
                ).pack(side="left")
                spin_3 = ttk.Spinbox(
                    row3, from_=1, to=100, textvariable=grade_3_var, width=6,
                    font=(Theme.FONT_FAMILY_UI, 12)
                )
                spin_3.pack(side="right", padx=10)

                # 2 (Неудовлетворительно)
                row2 = tk.Frame(grades_card, bg=Theme.BG_PANEL)
                row2.pack(fill="x", padx=15, pady=8)
                tk.Label(
                    row2, text="2", font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=Theme.DANGER, fg="white", width=3
                ).pack(side="left", padx=(0, 10))
                tk.Label(
                    row2, text="Оценка «2» (неудовлетворительно) — минимальный балл (обычно 0):",
                    font=(Theme.FONT_FAMILY_UI, 12), bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY
                ).pack(side="left")
                spin_2 = ttk.Spinbox(
                    row2, from_=0, to=100, textvariable=grade_2_var, width=6,
                    font=(Theme.FONT_FAMILY_UI, 12)
                )
                spin_2.pack(side="right", padx=10)

                # Информационный блок с автообновлением шкалы
                info_scale_frame = tk.Frame(
                    tab7,
                    bg=Theme.PRIMARY_LIGHT,
                    highlightbackground=settings_primary_border,
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                info_scale_frame.pack(fill="x", padx=20, pady=(15, 10))

                tk.Label(
                    info_scale_frame,
                    text="📊 Результирующие диапазоны баллов:",
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=Theme.PRIMARY_LIGHT,
                    fg=Theme.PRIMARY,
                ).pack(pady=(10, 5), padx=15, anchor="w")

                scale_preview_lbl = tk.Label(
                    info_scale_frame,
                    text="",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    bg=Theme.PRIMARY_LIGHT,
                    fg=Theme.TEXT_PRIMARY,
                    justify="left",
                )
                scale_preview_lbl.pack(pady=(0, 10), padx=15, anchor="w")

                def update_scale_preview(*_):
                    try:
                        g2 = int(grade_2_var.get())
                        g3 = int(grade_3_var.get())
                        g4 = int(grade_4_var.get())
                        g5 = int(grade_5_var.get())

                        txt = (
                            f"• Оценка «2»: от {g2} до {g3 - 1} баллов\n"
                            f"• Оценка «3»: от {g3} до {g4 - 1} баллов\n"
                            f"• Оценка «4»: от {g4} до {g5 - 1} баллов\n"
                            f"• Оценка «5»: от {g5} баллов и выше"
                        )
                        if not (g2 <= g3 - 1 and g3 < g4 and g4 < g5):
                            txt += "\n⚠️ Внимание: пороги баллов должны строго возрастать (2 < 3 < 4 < 5)!"
                        scale_preview_lbl.config(text=txt)
                    except Exception:
                        scale_preview_lbl.config(text="Введите корректные числовые значения баллов.")

                grade_2_var.trace_add("write", update_scale_preview)
                grade_3_var.trace_add("write", update_scale_preview)
                grade_4_var.trace_add("write", update_scale_preview)
                grade_5_var.trace_add("write", update_scale_preview)
                update_scale_preview()

                def reset_default_grades():
                    grade_2_var.set(0)
                    grade_3_var.set(4)
                    grade_4_var.set(6)
                    grade_5_var.set(9)

                reset_btn = ttk.Button(
                    tab7,
                    text="🔄 Сбросить шкалу по умолчанию (ОГЭ: 4 / 6 / 9)",
                    command=reset_default_grades,
                )
                reset_btn.pack(padx=20, pady=10, anchor="w")


                # ---- Tab 9: Пароль администратора ----
                tab_password = tk.Frame(content_inner, bg=settings_surface)
                add_section(tab_password, "Пароль", "🔐")

                tk.Label(
                    tab_password,
                    text="Пароль администратора",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    fg=Theme.TEXT_PRIMARY,
                ).pack(pady=20, padx=20, anchor="w")

                tk.Label(
                    tab_password,
                    text="Пароль нужен для входа в режимы администратора и для пересчёта уровней заданий.",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    fg=Theme.TEXT_TERTIARY,
                    wraplength=700,
                    justify="left",
                ).pack(pady=(0, 15), padx=20, anchor="w")

                password_card = tk.Frame(
                    tab_password,
                    bg=settings_surface,
                    highlightbackground=settings_border,
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                password_card.pack(fill="x", padx=20, pady=10)

                password_inner = tk.Frame(password_card, bg=settings_surface)
                password_inner.pack(fill="x", padx=18, pady=16)

                current_admin_password_var = tk.StringVar(master=settings_window)
                new_admin_password_var = tk.StringVar(master=settings_window)
                confirm_admin_password_var = tk.StringVar(master=settings_window)

                def _add_password_row(label_text, variable):
                    row = tk.Frame(password_inner, bg=settings_surface)
                    row.pack(fill="x", pady=7)
                    tk.Label(
                        row,
                        text=label_text,
                        font=(Theme.FONT_FAMILY_UI, 12),
                        bg=settings_surface,
                        fg=Theme.TEXT_PRIMARY,
                        width=24,
                        anchor="w",
                    ).pack(side="left")
                    entry = ttk.Entry(
                        row,
                        textvariable=variable,
                        show="*",
                        width=42,
                        font=(Theme.FONT_FAMILY_UI, 12),
                    )
                    entry.pack(side="left", fill="x", expand=True)
                    return entry

                _add_password_row("Текущий пароль:", current_admin_password_var)
                _add_password_row("Новый пароль:", new_admin_password_var)
                _add_password_row("Повторите новый пароль:", confirm_admin_password_var)

                tk.Label(
                    password_inner,
                    text=(
                        "Оставьте все три поля пустыми, если не хотите менять пароль.\n"
                        f"Новый пароль должен содержать не менее "
                        f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов."
                    ),
                    font=(Theme.FONT_FAMILY_UI, 10),
                    bg=settings_surface,
                    fg=Theme.TEXT_MUTED,
                    justify="left",
                ).pack(anchor="w", pady=(10, 0))

                password_info = tk.Frame(
                    tab_password,
                    bg=settings_primary_pale,
                    highlightbackground=settings_primary_border,
                    highlightthickness=1,
                    bd=0,
                    relief=tk.FLAT,
                )
                password_info.pack(fill="x", padx=20, pady=(15, 10))

                tk.Label(
                    password_info,
                    text="ℹ️ Пароль хранится в базе данных и применяется сразу после сохранения.",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    bg=settings_primary_pale,
                    fg=Theme.TEXT_PRIMARY,
                    justify="left",
                ).pack(padx=15, pady=12, anchor="w")


                # Убираем системный серый фон у разделов и применяем ttk-стили
                _flatten_bg(content_inner)
                _apply_ttk_styles(content_inner)

                # ---- Кнопки действий в шапке ----
                save_btn = tk.Button(
                    header_actions,
                    text="💾  Сохранить",
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=settings_primary,
                    fg="white",
                    activebackground=settings_primary_hover,
                    activeforeground="white",
                    bd=0,
                    relief="flat",
                    padx=16,
                    pady=8,
                    cursor="hand2",
                    command=lambda: self._save_settings(
                        settings_window, org_name_entry, path_entry,
                        start_date_var, end_date_var, theory_level_var,
                        internet_var, voice_input_var, academic_year_var,
                        school_entry,
                        (grade_2_var, grade_3_var, grade_4_var, grade_5_var),
                        subject_name_var,
                        task_count_var,
                        (
                            current_admin_password_var,
                            new_admin_password_var,
                            confirm_admin_password_var,
                        ),
                    )
                )
                save_btn.pack(side="left", padx=(0, 8))
                save_btn.bind(
                    "<Enter>",
                    lambda _e: save_btn.configure(bg=settings_primary_hover),
                )
                save_btn.bind(
                    "<Leave>",
                    lambda _e: save_btn.configure(bg=settings_primary),
                )

                exit_wrap = tk.Frame(
                    header_actions,
                    bg=settings_primary_border,
                    padx=1,
                    pady=1,
                )
                exit_wrap.pack(side="left")

                exit_label = "←  К записям" if embedded else "✕  Выход"
                exit_command = self._show_records_view if embedded else settings_window.destroy

                exit_btn = tk.Button(
                    exit_wrap,
                    text=exit_label,
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=settings_surface,
                    fg=settings_primary,
                    activebackground=settings_primary_soft,
                    activeforeground=settings_primary_hover,
                    bd=0,
                    relief="flat",
                    padx=14,
                    pady=7,
                    cursor="hand2",
                    command=exit_command
                )
                exit_btn.pack()
                exit_btn.bind(
                    "<Enter>",
                    lambda _e: exit_btn.configure(bg=settings_primary_soft),
                )
                exit_btn.bind(
                    "<Leave>",
                    lambda _e: exit_btn.configure(bg=settings_surface),
                )

                _state.utils.filelog("Открыто окно настроек из раздела Администратор")

            def _open_calendar(self, date_var, initial_date):
                """Открыть окно календаря для выбора даты."""
                cal_window = tk.Toplevel(self.root)
                cal_window.title("Выбор даты")
                cal_window.geometry("300x300")
                cal_window.resizable(False, False)
                Utils.safe_grab_set(cal_window)

                cal_window.update_idletasks()
                x = (cal_window.winfo_screenwidth() // 2) - (300 // 2)
                y = (cal_window.winfo_screenheight() // 2) - (300 // 2)
                cal_window.geometry(f"300x300+{x}+{y}")

                from tkcalendar import Calendar


                try:
                    current_date_str = date_var.get()
                    if current_date_str:
                        current_date = datetime.strptime(current_date_str, "%Y-%m-%d")
                        year, month, day = current_date.year, current_date.month, current_date.day
                    else:
                        year, month, day = initial_date.year, initial_date.month, initial_date.day
                except Exception:
                    year, month, day = initial_date.year, initial_date.month, initial_date.day

                cal = Calendar(
                    cal_window,
                    selectmode='day',
                    year=year,
                    month=month,
                    day=day,
                    date_pattern="y-mm-dd"
                )
                cal.pack(pady=20, padx=20)

                def select_date():
                    """Выбирает date."""

                    selected_date = cal.selection_get()
                    if selected_date:

                        formatted_date = selected_date.strftime("%Y-%m-%d")
                        date_var.set(formatted_date)
                    cal_window.destroy()

                btn_frame = tk.Frame(cal_window)
                btn_frame.pack(pady=10)

                ttk.Button(btn_frame, text="Выбрать", command=select_date).pack(side="left", padx=5)
                ttk.Button(btn_frame, text="Отмена", command=cal_window.destroy).pack(side="left", padx=5)

            def _load_internet_control(self):
                """Загрузка настройки контроля интернета из таблицы ``settings``."""
                try:
                    return settings_repo.get_int_setting(
                        self.filepath, "internet_control", 0
                    )
                except Exception as e:
                    print(f"Ошибка загрузки настройки контроля интернета: {e}")
                    return 0

            def _save_internet_control(self, value):
                """Сохранение настройки контроля интернета в таблицу ``settings``."""
                try:
                    settings_repo.set_setting(self.filepath, "internet_control", int(value))
                except Exception as e:
                    raise Exception(f"Не удалось сохранить настройку контроля интернета: {e}")

            def _load_voice_input(self):
                """Загрузка настройки голосового ввода."""
                try:
                    return settings_repo.get_int_setting(self.filepath, "voice_input", 0)
                except Exception as e:
                    print(f"Ошибка загрузки настройки голосового ввода: {e}")
                    return 0

            def _save_voice_input(self, value):
                """Сохранение настройки голосового ввода."""
                try:
                    settings_repo.set_setting(self.filepath, "voice_input", int(value))
                except Exception as e:
                    raise Exception(f"Не удалось сохранить настройку голосового ввода: {e}")

            def _load_date_interval(self):
                """Загрузка интервала дат из таблицы ``settings``."""
                try:
                    start_str, end_str = settings_repo.get_date_range(
                        self.filepath,
                        default_start="2023-09-01",
                        default_end="2026-12-31",
                    )
                    start_date = datetime.strptime(start_str, "%Y-%m-%d").date()
                    end_date = datetime.strptime(end_str, "%Y-%m-%d").date()
                    return start_date, end_date
                except Exception as e:
                    print(f"Ошибка загрузки интервала дат: {e}")
                    return datetime(2023, 9, 1).date(), datetime(2026, 12, 31).date()

            def _save_date_interval(self, start_date, end_date):
                """Сохранение интервала дат в таблицу ``settings``."""
                try:
                    settings_repo.set_date_range(self.filepath, start_date, end_date)
                except Exception as e:
                    raise Exception(f"Не удалось сохранить интервал дат: {e}")

            def _load_grade_thresholds(self):
                """Загрузка порогов оценок из таблицы ``settings``."""
                try:
                    return settings_repo.get_grade_thresholds(self.filepath)
                except Exception as e:
                    print(f"Ошибка загрузки критериев оценок: {e}")
                    return {"grade_2_min": 0, "grade_3_min": 4, "grade_4_min": 6, "grade_5_min": 9}

            def _save_grade_thresholds(self, grade_3_min, grade_4_min, grade_5_min, grade_2_min=0):
                """Сохранение порогов оценок в таблицу ``settings``."""
                try:
                    settings_repo.set_grade_thresholds(
                        self.filepath, grade_3_min, grade_4_min, grade_5_min, grade_2_min
                    )
                    _state.grade_thresholds = {
                        "grade_2_min": int(grade_2_min),
                        "grade_3_min": int(grade_3_min),
                        "grade_4_min": int(grade_4_min),
                        "grade_5_min": int(grade_5_min),
                    }
                except Exception as e:
                    raise Exception(f"Не удалось сохранить критерии оценок: {e}")

            def _load_subject_name(self):
                """Загрузка названия предмета из таблицы ``settings``."""
                try:
                    return settings_repo.get_subject_name(self.filepath)
                except Exception as e:
                    print(f"Ошибка загрузки названия предмета: {e}")
                    return settings_repo.DEFAULT_SUBJECT_NAME

            def _save_subject_name(self, name):
                """Сохранение названия предмета в таблицу ``settings``."""
                try:
                    settings_repo.set_subject_name(self.filepath, name)
                except Exception as e:
                    raise Exception(f"Не удалось сохранить название предмета: {e}")

            def _load_task_count(self):
                """Загрузка количества вопросов из таблицы ``settings``."""
                try:
                    return settings_repo.get_task_count(self.filepath)
                except Exception as e:
                    print(f"Ошибка загрузки количества вопросов: {e}")
                    return 10

            def _save_task_count(self, count):
                """Сохранение количества вопросов в таблицу ``settings``."""
                try:
                    settings_repo.set_task_count(self.filepath, count)
                except Exception as e:
                    raise Exception(f"Не удалось сохранить количество вопросов: {e}")

            def _load_admin_password(self):
                """Загрузка пароля администратора из таблицы ``settings``."""
                try:
                    return settings_repo.get_admin_password(self.filepath)
                except Exception as e:
                    print(f"Ошибка загрузки пароля администратора: {e}")
                    return settings_repo.DEFAULT_ADMIN_PASSWORD

            def _save_admin_password(self, password):
                """Сохранение пароля администратора в таблицу ``settings``."""
                try:
                    settings_repo.set_admin_password(self.filepath, password)
                except Exception as e:
                    raise Exception(f"Не удалось сохранить пароль администратора: {e}")

            def _init_settings_table(self):
                """Создание таблицы настроек в БД и миграция пароля администратора."""
                try:
                    db_path = os.path.join(self.filepath, "database.db")
                    settings_repo.ensure_settings_table(db_path)
                    # Если ключа ещё нет, get_admin_password запишет пароль
                    # по умолчанию (oCG9NA) в существующую базу.
                    settings_repo.get_admin_password(self.filepath)
                except Exception as e:
                    print(f"Ошибка создания таблицы настроек: {e}")

            def _load_organization_name(self):
                """Загрузка названия организации из БД."""
                try:
                    return settings_repo.get_setting(
                        self.filepath, "organization_name", ""
                    ) or ""
                except Exception as e:
                    print(f"Ошибка загрузки названия организации: {e}")
                    return ""

            def _save_organization_name(self, org_name):
                """Сохранение названия организации в БД."""
                try:
                    settings_repo.set_setting(self.filepath, "organization_name", org_name)
                except Exception as e:
                    print(f"Ошибка сохранения названия организации: {e}")

            def _load_current_academic_year(self):
                """Загрузка текущего учебного года из БД."""
                try:
                    return settings_repo.get_current_academic_year(self.filepath)
                except Exception as e:
                    print(f"Ошибка загрузки учебного года: {e}")
                    return ""

            def _save_current_academic_year(self, year):
                """Сохранение текущего учебного года в БД."""
                try:
                    settings_repo.set_current_academic_year(self.filepath, year)
                except Exception as e:
                    print(f"Ошибка сохранения учебного года: {e}")

            def _load_current_school(self):
                """Загрузка названия школы из БД."""
                try:
                    return settings_repo.get_current_school(self.filepath)
                except Exception as e:
                    print(f"Ошибка загрузки школы: {e}")
                    return ""

            def _save_current_school(self, school):
                """Сохранение названия школы в БД."""
                try:
                    settings_repo.set_current_school(self.filepath, school)
                except Exception as e:
                    print(f"Ошибка сохранения школы: {e}")

            def _read_theory_level(self):
                """Читает текущий уровень доступа к теории из таблицы ``settings``."""
                try:
                    return settings_repo.get_int_setting(
                        self.filepath, "theory_perm_level", 1
                    )
                except Exception as e:
                    print(f"Ошибка чтения уровня теории: {e}")
                    return 1

            def _save_theory_level(self, level):
                """Сохраняет уровень доступа к теории в таблицу ``settings``."""
                try:
                    settings_repo.set_setting(self.filepath, "theory_perm_level", int(level))
                except Exception as e:
                    print(f"Ошибка сохранения уровня теории: {e}")

            def _get_level_description(self, level):
                """Возвращает описание уровня доступа."""
                descriptions = {
                    -1: "📛 Теория отключена для всех студентов",
                    0: "📚 Доступ только для уровня 0 (средний балл ≤ 4.0)",
                    1: "📖 Доступ для уровней 0-1 (средний балл ≤ 4.5)",
                    2: "📗 Доступ для всех уровней (все студенты)"
                }
                return descriptions.get(int(level), "Неизвестный уровень")

            def _get_set_txt_path(self):
                """Возвращает путь к ``set.txt`` рядом с exe или в корне проекта."""
                candidates = []
                if getattr(sys, "frozen", False):
                    candidates.append(
                        os.path.join(os.path.dirname(sys.executable), "set.txt")
                    )
                else:
                    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                    project_dir = os.path.dirname(app_dir)
                    candidates.append(os.path.join(project_dir, "set.txt"))
                    candidates.append(os.path.join(app_dir, "set.txt"))

                for candidate in candidates:
                    if os.path.exists(candidate):
                        return os.path.normpath(candidate)
                return os.path.normpath(candidates[0])

            def _load_data_path(self):
                """Текущий путь к папке данных для поля «Путь к данным»."""
                pending = getattr(self, "_pending_data_path", None)
                if pending:
                    return pending

                current = getattr(_state, "filepath", "") or self.filepath
                if current:
                    return os.path.normpath(current)

                # Запасной вариант: читаем set.txt напрямую.
                try:
                    set_path = self._get_set_txt_path()
                    with open(set_path, "r", encoding="utf-8") as f:
                        raw = f.read().strip()
                    if raw:
                        if not os.path.isabs(raw):
                            raw = os.path.join(os.path.dirname(set_path), raw)
                        return os.path.normpath(raw)
                except Exception as e:
                    print(f"Ошибка чтения set.txt: {e}")
                return ""

            def _save_data_path(self, path):
                """Записывает путь к данным в ``set.txt`` (после перезапуска)."""
                value = str(path or "").strip().strip('"').strip("'")
                if not value:
                    raise Exception("Путь к данным не может быть пустым!")

                value = os.path.normpath(
                    os.path.abspath(os.path.expanduser(value))
                )
                set_path = self._get_set_txt_path()
                try:
                    with open(set_path, "w", encoding="utf-8") as f:
                        f.write(value)
                except Exception as e:
                    raise Exception(f"Не удалось сохранить путь в set.txt: {e}")
                return value

            def _browse_folder(self, entry_widget):
                """Открыть диалог выбора папки."""
                folder_path = filedialog.askdirectory(title="Выберите папку")
                if folder_path:
                    entry_widget.delete(0, tk.END)
                    entry_widget.insert(0, folder_path)

            def _import_students(self, academic_year_var, school_entry):
                """Импорт учеников из TSV/TXT-файла в таблицу students."""
                file_path = filedialog.askopenfilename(
                    title="Выберите файл с учениками",
                    filetypes=[
                        ("Текстовые файлы", "*.txt *.tsv *.csv"),
                        ("Все файлы", "*.*"),
                    ],
                )
                if not file_path:
                    return

                ay = academic_year_var.get().strip() if academic_year_var else ""
                school = school_entry.get().strip() if school_entry else ""

                try:
                    # Читаем файл с автоопределением кодировки
                    encodings = ("cp1251", "utf-8", "utf-8-sig")
                    lines = None
                    for enc in encodings:
                        try:
                            with open(file_path, "r", encoding=enc) as f:
                                lines = f.readlines()
                            if lines:
                                break
                        except (UnicodeDecodeError, UnicodeError):
                            continue
                    if not lines:
                        raise Exception("Не удалось прочитать файл")

                    # Парсим строки
                    students = []
                    for line in lines:
                        line = line.strip()
                        if not line:
                            continue
                        parts = line.split("\t")
                        if len(parts) < 4:
                            continue
                        klass = parts[0].strip()
                        lname = parts[1].strip()
                        fname = parts[2].strip()
                        och = parts[3].strip()
                        try:
                            avg = float(parts[4]) if len(parts) > 4 else 0.0
                        except ValueError:
                            avg = 0.0
                        try:
                            level = int(parts[5]) if len(parts) > 5 else 0
                        except ValueError:
                            level = 0
                        students.append({
                            "klass": klass, "lname": lname,
                            "fname": fname, "och": och,
                            "avg": avg, "level": level,
                        })

                    if not students:
                        raise Exception("Нет данных для импорта")

                    # Сохраняем в БД
                    db_path = os.path.join(self.filepath, "database.db")
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    imported = 0
                    for s in students:
                        # Проверяем, есть ли уже такой ученик (по ФИО)
                        c.execute(
                            "SELECT id FROM students WHERE lname=? AND fname=? AND COALESCE(och,'')=?",
                            (s["lname"], s["fname"], s["och"]),
                        )
                        row = c.fetchone()
                        if row:
                            c.execute(
                                "UPDATE students SET klass=?, avg=?, level=?, "
                                "academic_year=?, school=? WHERE id=?",
                                (s["klass"], s["avg"], s["level"],
                                 ay, school, row[0]),
                            )
                        else:
                            c.execute(
                                "INSERT INTO students "
                                "(klass, lname, fname, och, avg, level, academic_year, school, skills) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')",
                                (s["klass"], s["lname"], s["fname"], s["och"],
                                 s["avg"], s["level"], ay, school),
                            )
                        imported += 1
                    conn.commit()
                    conn.close()

                    messagebox.showinfo(
                        "Импорт завершён",
                        f"Импортировано/обновлено: {imported}\n"
                        f"Учебный год: {ay}\n"
                        f"Школа: {school}",
                    )
                except Exception as e:
                    messagebox.showerror(
                        "Ошибка импорта",
                        f"Не удалось импортировать учеников:\n{e}",
                    )

            def _save_settings(self, window, org_entry, path_entry, start_date_var, end_date_var, theory_level_var, internet_var, voice_input_var=None, academic_year_var=None, school_entry=None, grade_vars=None, subject_name_var=None, task_count_var=None, password_vars=None):
                """Сохранение настроек."""
                try:
                    org_name = org_entry.get()
                    path = path_entry.get().strip().strip('"').strip("'").strip()
                    start_date = start_date_var.get()
                    end_date = end_date_var.get()
                    theory_level = theory_level_var.get()
                    internet_control = internet_var.get()

                    if not path:
                        raise Exception("Путь к данным не может быть пустым!")

                    normalized_data_path = os.path.normpath(
                        os.path.abspath(os.path.expanduser(path))
                    )
                    current_data_path = getattr(self, "_pending_data_path", None)
                    if not current_data_path:
                        current_data_path = (
                            os.path.normpath(os.path.abspath(self.filepath))
                            if self.filepath
                            else ""
                        )
                    data_path_changed = (
                        os.path.normcase(normalized_data_path)
                        != os.path.normcase(current_data_path)
                    )

                    try:
                        datetime.strptime(start_date, "%Y-%m-%d")
                        datetime.strptime(end_date, "%Y-%m-%d")
                    except ValueError:
                        raise Exception("Неверный формат даты. Используйте формат ГГГГ-ММ-ДД")

                    # Пароль проверяем до записи остальных настроек, чтобы
                    # ошибка в нём не оставляла частично сохранённые данные.
                    new_admin_password = None
                    if password_vars is not None:
                        (
                            current_password_var,
                            new_password_var,
                            confirm_password_var,
                        ) = password_vars
                        current_password = current_password_var.get().strip()
                        new_password = new_password_var.get().strip()
                        confirm_password = confirm_password_var.get().strip()

                        # Все три поля пустые — пароль не меняем.
                        if current_password or new_password or confirm_password:
                            if not current_password:
                                raise Exception("Введите текущий пароль администратора!")
                            if current_password != self._load_admin_password():
                                raise Exception("Текущий пароль администратора указан неверно!")
                            if not new_password:
                                raise Exception("Новый пароль не может быть пустым!")
                            if len(new_password) < settings_repo.MIN_ADMIN_PASSWORD_LENGTH:
                                raise Exception(
                                    "Новый пароль должен содержать не менее "
                                    f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов!"
                                )
                            if new_password != confirm_password:
                                raise Exception(
                                    "Новый пароль и его подтверждение не совпадают!"
                                )
                            new_admin_password = new_password


                    self._save_organization_name(org_name)


                    self._save_date_interval(start_date, end_date)
                    _state.GRAPH_START_DATE = start_date
                    _state.GRAPH_END_DATE = end_date


                    self._save_theory_level(theory_level)


                    self._save_internet_control(internet_control)

                    if voice_input_var is not None:
                        self._save_voice_input(voice_input_var.get())

                    if academic_year_var is not None:
                        ay = academic_year_var.get().strip()
                        self._save_current_academic_year(ay)
                        _state.current_academic_year = ay

                    if school_entry is not None:
                        school = school_entry.get().strip()
                        self._save_current_school(school)
                        _state.current_school = school

                    params_log_info = ""
                    if subject_name_var is not None:
                        subject_name = subject_name_var.get().strip() or settings_repo.DEFAULT_SUBJECT_NAME
                        self._save_subject_name(subject_name)
                        _state.subject_name = subject_name
                        _state.oge_title = f"ОГЭ по {subject_name}"
                        params_log_info += f", предмет: {subject_name}"

                    if task_count_var is not None:
                        try:
                            task_count = int(task_count_var.get())
                        except (ValueError, TypeError):
                            raise Exception("Количество вопросов должно быть целым числом!")
                        if task_count < 1 or task_count > 100:
                            raise Exception("Количество вопросов должно быть от 1 до 100!")
                        self._save_task_count(task_count)
                        _state.max_tasks = task_count
                        params_log_info += f", количество вопросов: {task_count}"

                    grade_log_info = ""
                    if grade_vars is not None:
                        g2_v, g3_v, g4_v, g5_v = grade_vars
                        try:
                            g2 = int(g2_v.get())
                            g3 = int(g3_v.get())
                            g4 = int(g4_v.get())
                            g5 = int(g5_v.get())
                        except (ValueError, TypeError):
                            raise Exception("Критерии оценок должны быть целыми числами!")

                        if g2 < 0:
                            raise Exception("Балл для оценки «2» не может быть отрицательным!")
                        if g3 <= g2:
                            raise Exception(f"Порог для оценки «3» ({g3}) должен быть больше балла для оценки «2» ({g2})!")
                        if g4 <= g3:
                            raise Exception(f"Порог для оценки «4» ({g4}) должен быть больше порога для оценки «3» ({g3})!")
                        if g5 <= g4:
                            raise Exception(f"Порог для оценки «5» ({g5}) должен быть больше порога для оценки «4» ({g4})!")

                        self._save_grade_thresholds(g3, g4, g5, g2)
                        grade_log_info = f", шкала оценок: 2 (от {g2}), 3 (от {g3}), 4 (от {g4}), 5 (от {g5})"

                    password_log_info = ""
                    if new_admin_password is not None:
                        self._save_admin_password(new_admin_password)
                        _state.admin_password = new_admin_password
                        password_log_info = ", пароль администратора изменён"
                        current_password_var.set("")
                        new_password_var.set("")
                        confirm_password_var.set("")

                    data_path_log_info = ""
                    if data_path_changed:
                        normalized_data_path = self._save_data_path(
                            normalized_data_path
                        )
                        self._pending_data_path = normalized_data_path
                        path_entry.delete(0, tk.END)
                        path_entry.insert(0, normalized_data_path)
                        data_path_log_info = (
                            f", путь к данным: {normalized_data_path} "
                            "(после перезапуска)"
                        )

                    _state.utils.filelog(f"Сохранены настройки: {org_name}, {path}, даты: {start_date} - {end_date}, теория: {theory_level}, интернет: {internet_control}, голосовой ввод: {voice_input_var.get() if voice_input_var is not None else '—'}{params_log_info}{grade_log_info}{password_log_info}{data_path_log_info}")

                    try:
                        from app.ui_qt.bridge import app_bridge
                        app_bridge.charts_refresh.emit()
                    except Exception:
                        pass

                    message = "Настройки успешно сохранены!"
                    if data_path_changed:
                        message += (
                            "\n\nНовый путь к данным сохранён в set.txt:\n"
                            f"{normalized_data_path}\n\n"
                            "Он начнёт использоваться после перезапуска программы."
                        )
                    messagebox.showinfo(
                        "Сохранено",
                        message,
                        parent=window.winfo_toplevel(),
                    )

                except Exception as e:
                    messagebox.showerror(
                        "Ошибка сохранения",
                        f"Не удалось сохранить настройки:\n{e}",
                        parent=window.winfo_toplevel(),
                    )
                    _state.utils.filelog(f"Ошибка сохранения настроек: {e}")

            def exit_app(self):
                """Exit app."""
                if self.edited:
                    response = messagebox.askyesnocancel(
                        "Выход", "Есть несохранённые изменения. Сохранить перед выходом?"
                    )
                    if response is None:
                        return
                    elif response:
                        self.save_to_file()

                if self._skills_labeler_panel is not None:
                    try:
                        self._skills_labeler_panel.close(save=True)
                    except Exception:
                        pass
                    self._skills_labeler_panel = None

                if self._tasks_editor_panel is not None:
                    try:
                        self._tasks_editor_panel.close()
                    except Exception:
                        pass
                    self._tasks_editor_panel = None

                self.root.destroy()

            def save_to_file(self):
                """Сохраняет records в test_history."""
                try:
                    test_history_repo.replace_all_from_legacy_lines(
                        self.db_path, self.records
                    )
                    try:
                        from app.core import drafts_repo
                        drafts_repo.cleanup_orphan_drafts(self.filepath)
                    except Exception:
                        pass
                    self.edited = False
                    self.save_btn.config(state=tk.DISABLED)
                    self._reset_edited_marker()
                    messagebox.showinfo("Сохранение", "Записи успешно сохранены")
                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить записи: {str(e)}")

            def _recalculate_single_row(self, row):
                try:
                    total = sum(
                        int(row[i])
                        for i in range(27, 37)
                        if i < len(row) and row[i].isdigit()
                    )
                    if len(row) > 37:
                        row[37] = str(total)
                    if len(row) > 48:
                        row[48] = str(_state.utils.calculate_grade(total))
                except Exception:
                    pass

            def _show_cascade_dialog(self, affected_data):
                dialog = tk.Toplevel(self.root)
                dialog.title("Каскадное обновление")
                dialog.geometry("900x450")
                Utils.safe_grab_set(dialog)
                self.cascade_res = False

                ttk.Label(
                    dialog,
                    text=f"Найдено {len(affected_data)} совпадений по ответам. Обновить их баллы автоматически?",
                    font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                ).pack(pady=10)

                cols = ("name", "class", "date", "change")
                tree = ttk.Treeview(dialog, columns=cols, show="headings")
                tree.heading("name", text="Ученик")
                tree.heading("class", text="Класс")
                tree.heading("date", text="Дата")
                tree.heading("change", text="Изменения")

                for data in affected_data:
                    ch_text = ", ".join(
                        [f"Зад.{c['num']}:→{c['val']}" for c in data["changes"]]
                    )
                    tree.insert(
                        "",
                        "end",
                        values=(data["name"], data["class"], data["date"], ch_text),
                    )

                tree.pack(fill="both", expand=True, padx=10, pady=5)

                btn_fr = ttk.Frame(dialog)
                btn_fr.pack(pady=10)

                def confirm(res):
                    """Confirm."""
                    self.cascade_res = res
                    dialog.destroy()

                ttk.Button(
                    btn_fr, text="Да, применить ко всем", command=lambda: confirm(True)
                ).pack(side="left", padx=10)
                ttk.Button(
                    btn_fr, text="Нет, только к текущей", command=lambda: confirm(False)
                ).pack(side="left", padx=10)

                self.root.wait_window(dialog)
                return self.cascade_res


        root = ctk.CTkToplevel(_state.nachalo)
        root.withdraw()


        dialog = PasswordDialog(root)
        if dialog.result:
            root.deiconify()
            app = RecordEditor(root)
        else:
            root.destroy()
