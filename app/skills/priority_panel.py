"""Панель управления эталонными приоритетами микронавыков (app).

Позволяет:
- Программно проверять наличие эталонного приоритета (reference_priority) в базе данных и автоматически создавать его при отсутствии.
- Просматривать все микронавыки с их текущим и эталонным приоритетом.
- Изменять эталонный приоритет любого микронавыка через лаконичный интерфейс в стиле Fluent Design.
- Откатывать изменённые приоритеты к эталонным (как по одному, так и массово).
- Откатывать эталонные приоритеты к стандартному значению ('средний').
"""
from __future__ import annotations

import os
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from app import _state
from app.ui.theme import Theme


PRIORITY_VALUES = ["низкий", "средний", "высокий"]
PRIORITY_COLORS = {
    "низкий":  ("#FDE7E9", Theme.DANGER, "Низкий"),
    "средний": ("#FEF3C7", "#B45309", "Средний"),
    "высокий": ("#DFF6DD", Theme.SUCCESS, "Высокий"),
}


def get_db_path() -> str:
    """Возвращает путь к файлу database.db."""
    if _state.filepath:
        return os.path.join(_state.filepath, "database.db")
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    set_path = os.path.join(base_dir, "set.txt")
    try:
        candidate = open(set_path, encoding="utf-8").read().strip()
        if candidate:
            if not os.path.isabs(candidate):
                candidate = os.path.join(base_dir, candidate)
            cand_db = os.path.join(candidate, "database.db")
            if os.path.isfile(cand_db):
                return cand_db
    except Exception:
        pass
    cand_root = os.path.join(base_dir, "database.db")
    if os.path.isfile(cand_root):
        return cand_root
    return os.path.join(base_dir, "fle", "database.db")


def ensure_reference_priority_column(conn: sqlite3.Connection) -> None:
    """Программно проверяет наличие таблицы skills и колонки reference_priority."""
    has_skills = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='skills'"
    ).fetchone()
    if not has_skills:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS skills (
                skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_type INTEGER NOT NULL,
                skill_name TEXT UNIQUE NOT NULL,
                priority TEXT DEFAULT 'средний',
                reference_priority TEXT DEFAULT 'средний'
            )
        """)
        conn.commit()
        return

    existing = {row[1] for row in conn.execute("PRAGMA table_info(skills)").fetchall()}
    if "reference_priority" not in existing:
        conn.execute(
            "ALTER TABLE skills ADD COLUMN reference_priority TEXT DEFAULT 'средний'"
        )
        conn.execute(
            "UPDATE skills SET reference_priority = priority WHERE reference_priority IS NULL"
        )
        conn.commit()


def load_skills(conn: sqlite3.Connection) -> list[dict]:
    """Загружает все микронавыки из базы данных."""
    rows = conn.execute(
        """
        SELECT s.skill_id,
               s.task_type,
               s.skill_name,
               COALESCE(s.priority, 'средний')                       AS priority,
               COALESCE(s.reference_priority, s.priority, 'средний') AS ref_priority,
               (SELECT COUNT(*) FROM task_skills ts WHERE ts.skill_id = s.skill_id) AS usage
        FROM skills s
        ORDER BY s.task_type, s.skill_name
        """
    ).fetchall()
    return [
        {
            "skill_id":           r[0],
            "task_type":          r[1],
            "skill_name":         r[2],
            "priority":           r[3],
            "reference_priority": r[4],
            "usage":              r[5],
            "changed":            r[3] != r[4],
        }
        for r in rows
    ]


def set_reference_priority(conn: sqlite3.Connection, skill_id: int, new_ref: str) -> None:
    """Сохраняет эталонный приоритет для навыка."""
    conn.execute(
        "UPDATE skills SET reference_priority = ? WHERE skill_id = ?",
        (new_ref, skill_id),
    )
    conn.commit()


def set_current_priority(conn: sqlite3.Connection, skill_id: int, new_prio: str) -> None:
    """Обновляет текущий приоритет навыка."""
    conn.execute(
        "UPDATE skills SET priority = ? WHERE skill_id = ?",
        (new_prio, skill_id),
    )
    conn.commit()


def reset_to_reference(conn: sqlite3.Connection, skill_id: int) -> None:
    """Откатывает текущий приоритет микронавыка к его эталонному значению."""
    conn.execute(
        "UPDATE skills SET priority = reference_priority WHERE skill_id = ?",
        (skill_id,),
    )
    conn.commit()


def reset_all_to_reference(conn: sqlite3.Connection) -> int:
    """Откатывает все изменённые микронавыки обратно к эталону. Возвращает кол-во."""
    cur = conn.execute(
        "UPDATE skills SET priority = reference_priority WHERE priority != reference_priority"
    )
    conn.commit()
    return cur.rowcount or 0


def reset_reference_to_default(conn: sqlite3.Connection, skill_id: int) -> None:
    """Сбрасывает эталонный приоритет микронавыка к стандартному ('средний')."""
    conn.execute(
        "UPDATE skills SET reference_priority = 'средний' WHERE skill_id = ?",
        (skill_id,),
    )
    conn.commit()


class SkillPriorityPanel:
    """Интерфейс управления эталонными приоритетами микронавыков."""

    def __init__(self, parent_frame: tk.Frame) -> None:
        self._frame = parent_frame
        self._conn: sqlite3.Connection | None = None
        self._skills: list[dict] = []
        self._filter_var = tk.StringVar()
        self._task_filter_var = tk.StringVar(value="Все")
        self._changed_only_var = tk.BooleanVar(value=False)

        self._build_ui()
        self._connect_and_load()

    def _connect_and_load(self) -> None:
        try:
            db_path = get_db_path()
            self._conn = sqlite3.connect(db_path)
            ensure_reference_priority_column(self._conn)
            self._load_data()
        except Exception as exc:
            self._show_error(f"Не удалось подключиться к базе данных:\n{exc}")

    def _load_data(self) -> None:
        if self._conn is None:
            return
        self._skills = load_skills(self._conn)
        self._refresh_task_filter_values()
        self._refresh_tree()
        self._update_stats_bar()

    def _build_ui(self) -> None:
        f = self._frame

        # ── Строгая шапка в стиле Windows 11 Fluent ──
        header = tk.Frame(
            f, bg=Theme.BG_PANEL, height=76,
            highlightthickness=1, highlightbackground=Theme.BORDER
        )
        header.pack(fill="x")
        header.pack_propagate(False)

        accent_bar = tk.Frame(header, bg=Theme.PRIMARY, width=5)
        accent_bar.pack(side="left", fill="y")

        title_container = tk.Frame(header, bg=Theme.BG_PANEL)
        title_container.pack(side="left", padx=20, pady=12)

        tk.Label(
            title_container,
            text="Эталонные приоритеты микронавыков",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            title_container,
            text="Управление эталонными значениями сложности и откат текущих приоритетов",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 11),
            anchor="w",
        ).pack(anchor="w")

        # ── Карточки статистики ──
        self.stats_cards_frame = tk.Frame(f, bg=Theme.BG_BASE, pady=8, padx=14)
        self.stats_cards_frame.pack(fill="x")

        self.card_total = self._create_stat_badge(self.stats_cards_frame, "Всего навыков", "0", Theme.PRIMARY)
        self.card_changed = self._create_stat_badge(self.stats_cards_frame, "С расхождениями", "0", Theme.WARNING)
        self.card_high = self._create_stat_badge(self.stats_cards_frame, "Эталон: Высокий", "0", Theme.SUCCESS)
        self.card_mid = self._create_stat_badge(self.stats_cards_frame, "Эталон: Средний", "0", "#B45309")
        self.card_low = self._create_stat_badge(self.stats_cards_frame, "Эталон: Низкий", "0", Theme.DANGER)

        # ── Панель фильтров и действий ──
        filter_bar = tk.Frame(
            f, bg=Theme.BG_PANEL, pady=8, padx=14,
            highlightthickness=1, highlightbackground=Theme.BORDER
        )
        filter_bar.pack(fill="x", padx=14, pady=(0, 6))

        tk.Label(
            filter_bar, text="Поиск:", bg=Theme.BG_PANEL,
            fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 11, "bold")
        ).pack(side="left", padx=(0, 6))

        search_entry = ttk.Entry(
            filter_bar, textvariable=self._filter_var, width=30,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        search_entry.pack(side="left", padx=(0, 16), ipady=3)
        self._filter_var.trace_add("write", lambda *_: self._refresh_tree())

        tk.Label(
            filter_bar, text="Задание:", bg=Theme.BG_PANEL,
            fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 11, "bold")
        ).pack(side="left", padx=(0, 6))

        self._task_combo = ttk.Combobox(
            filter_bar, textvariable=self._task_filter_var,
            values=["Все"] + [str(i) for i in range(1, 11)],
            width=8, state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self._task_combo.pack(side="left", padx=(0, 16), ipady=3)
        self._task_combo.bind("<<ComboboxSelected>>", lambda _: self._refresh_tree())

        ttk.Style().configure(
            "Priority.TCheckbutton",
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        ttk.Checkbutton(
            filter_bar,
            text="Только с расхождениями",
            variable=self._changed_only_var,
            command=self._refresh_tree,
            style="Priority.TCheckbutton",
        ).pack(side="left", padx=(0, 14))

        ttk.Button(
            filter_bar, text="Сбросить фильтры", command=self._reset_filters,
        ).pack(side="left", padx=4)

        self._reset_all_btn = tk.Button(
            filter_bar,
            text="Откатить все к эталону",
            command=self._on_reset_all,
            bg="#F3F4F6",
            fg=Theme.TEXT_PRIMARY,
            activebackground="#E5E7EB",
            activeforeground=Theme.TEXT_PRIMARY,
            relief="solid", bd=1, cursor="hand2",
            padx=14, pady=6,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self._reset_all_btn.pack(side="right", padx=4)

        ttk.Button(
            filter_bar, text="Обновить", command=self._on_reload,
            style="Accent.TButton",
        ).pack(side="right", padx=6, ipady=2)

        # ── Таблица микронавыков ──
        tree_container = tk.Frame(f, bg=Theme.BG_BASE)
        tree_container.pack(fill="both", expand=True, padx=14, pady=2)

        cols = ("task_type", "skill_name", "current_priority", "ref_priority", "usage", "diff_status")
        style = ttk.Style()
        style.configure(
            "Priority.Treeview",
            rowheight=40,
            font=(Theme.FONT_FAMILY_UI, 12),
            background=Theme.BG_PANEL,
            fieldbackground=Theme.BG_PANEL,
            foreground=Theme.TEXT_PRIMARY,
        )
        style.configure(
            "Priority.Treeview.Heading",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            padding=(8, 8),
        )
        self._tree = ttk.Treeview(
            tree_container, columns=cols, show="headings",
            selectmode="browse", style="Priority.Treeview",
        )

        headings = [
            ("task_type",        "Задание",             95,  tk.CENTER),
            ("skill_name",       "Микронавык",          520, tk.W),
            ("current_priority", "Текущий приоритет",   180, tk.CENTER),
            ("ref_priority",     "Эталонный приоритет", 190, tk.CENTER),
            ("usage",            "В заданиях",          110, tk.CENTER),
            ("diff_status",      "Статус",              140, tk.CENTER),
        ]
        for col, text, width, anchor in headings:
            self._tree.heading(col, text=text, command=lambda c=col: self._sort_by(c))
            self._tree.column(col, width=width, anchor=anchor, minwidth=50)

        vsb = ttk.Scrollbar(tree_container, orient="vertical", command=self._tree.yview)
        hsb = ttk.Scrollbar(tree_container, orient="horizontal", command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_container.grid_rowconfigure(0, weight=1)
        tree_container.grid_columnconfigure(0, weight=1)

        self._tree.tag_configure("changed", background="#EFF6FF", foreground=Theme.TEXT_PRIMARY)
        self._tree.tag_configure("ok",      background=Theme.BG_PANEL)

        self._tree.bind("<<TreeviewSelect>>", self._on_row_select)
        self._tree.bind("<Double-1>", self._on_double_click)

        # Контекстное меню по ПКМ
        self._context_menu = tk.Menu(self._frame, tearoff=0)
        self._context_menu.add_command(label="Изменить приоритеты...", command=self._on_edit_reference)
        self._context_menu.add_separator()
        self._context_menu.add_command(label="Текущий: Высокий", command=lambda: self._quick_set_current("высокий"))
        self._context_menu.add_command(label="Текущий: Средний", command=lambda: self._quick_set_current("средний"))
        self._context_menu.add_command(label="Текущий: Низкий", command=lambda: self._quick_set_current("низкий"))
        self._context_menu.add_command(label="Откатить текущий к эталону", command=self._on_reset_one)
        self._context_menu.add_separator()
        self._context_menu.add_command(label="Эталон: Высокий", command=lambda: self._quick_set_ref("высокий"))
        self._context_menu.add_command(label="Эталон: Средний", command=lambda: self._quick_set_ref("средний"))
        self._context_menu.add_command(label="Эталон: Низкий", command=lambda: self._quick_set_ref("низкий"))
        self._context_menu.add_command(label="Сбросить эталон к «Средний»", command=self._on_reset_ref_to_default)

        self._tree.bind("<Button-3>", self._show_context_menu)

        # ── Нижняя панель действий ──
        action_panel = tk.Frame(
            f, bg=Theme.BG_PANEL,
            highlightthickness=1, highlightbackground=Theme.BORDER
        )
        action_panel.pack(fill="x", padx=14, pady=(4, 6))

        self._sel_label = tk.Label(
            action_panel,
            text="Выберите микронавык в списке для редактирования",
            bg=Theme.BG_PANEL, fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 11), anchor="w",
        )
        self._sel_label.pack(side="left", padx=14, pady=11, fill="x", expand=True)

        self._edit_ref_btn = tk.Button(
            action_panel,
            text="Изменить приоритеты...",
            command=self._on_edit_reference,
            state="disabled",
            bg=Theme.PRIMARY, fg="white",
            activebackground=Theme.PRIMARY_HOVER, activeforeground="white",
            disabledforeground=Theme.TEXT_DISABLED,
            relief="flat", bd=0, cursor="hand2",
            padx=18, pady=8,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
        )
        self._edit_ref_btn.pack(side="right", padx=(4, 12), pady=8)

        self._reset_one_btn = tk.Button(
            action_panel,
            text="Откатить текущий к эталону",
            command=self._on_reset_one,
            state="disabled",
            bg="#F3F4F6", fg=Theme.TEXT_PRIMARY,
            activebackground="#E5E7EB", activeforeground=Theme.TEXT_PRIMARY,
            disabledforeground=Theme.TEXT_DISABLED,
            relief="solid", bd=1, cursor="hand2",
            padx=16, pady=7,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self._reset_one_btn.pack(side="right", padx=4, pady=8)

        # ── Строка состояния ──
        self._stats_bar = tk.Frame(
            f, bg="#F8FAFC", height=36,
            highlightthickness=1, highlightbackground=Theme.BORDER,
        )
        self._stats_bar.pack(fill="x", side="bottom")
        self._stats_bar.pack_propagate(False)

        self._stats_label = tk.Label(
            self._stats_bar, text="",
            bg="#F8FAFC", fg=Theme.TEXT_SECONDARY,
            font=(Theme.FONT_FAMILY_UI, 10), anchor="w", padx=18,
        )
        self._stats_label.pack(side="left", fill="x", expand=True, pady=6)

    def _create_stat_badge(self, parent: tk.Frame, title: str, val: str, color: str):
        badge = tk.Frame(
            parent, bg=Theme.BG_PANEL, padx=16, pady=8,
            highlightthickness=1, highlightbackground=Theme.BORDER
        )
        badge.pack(side="left", padx=4)
        lbl_title = tk.Label(
            badge, text=title, bg=Theme.BG_PANEL, fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
        )
        lbl_title.pack(anchor="w")
        lbl_val = tk.Label(
            badge, text=val, bg=Theme.BG_PANEL, fg=color,
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        )
        lbl_val.pack(anchor="w")
        return lbl_val

    def _refresh_task_filter_values(self) -> None:
        types = sorted({s["task_type"] for s in self._skills})
        self._task_combo["values"] = ["Все"] + [str(t) for t in types]

    def _filtered_skills(self) -> list[dict]:
        query = self._filter_var.get().strip().lower()
        task_f = self._task_filter_var.get()
        changed_only = self._changed_only_var.get()
        result = []
        for s in self._skills:
            if task_f != "Все" and str(s["task_type"]) != task_f:
                continue
            if query and query not in s["skill_name"].lower():
                continue
            if changed_only and not s["changed"]:
                continue
            result.append(s)
        return result

    def _refresh_tree(self) -> None:
        self._tree.delete(*self._tree.get_children())
        for s in self._filtered_skills():
            status = "Отклонение" if s["changed"] else "Эталон"
            tag = "changed" if s["changed"] else "ok"
            self._tree.insert(
                "", "end",
                iid=str(s["skill_id"]),
                values=(
                    f"Задание {s['task_type']}",
                    s["skill_name"],
                    s["priority"].capitalize(),
                    s["reference_priority"].capitalize(),
                    s["usage"],
                    status,
                ),
                tags=(tag,),
            )
        self._update_stats_bar()
        self._deselect()

    def _update_stats_bar(self) -> None:
        total = len(self._skills)
        changed = sum(1 for s in self._skills if s["changed"])
        high = sum(1 for s in self._skills if s["reference_priority"] == "высокий")
        mid = sum(1 for s in self._skills if s["reference_priority"] == "средний")
        low = sum(1 for s in self._skills if s["reference_priority"] == "низкий")

        self.card_total.config(text=str(total))
        self.card_changed.config(text=str(changed))
        self.card_high.config(text=str(high))
        self.card_mid.config(text=str(mid))
        self.card_low.config(text=str(low))

        shown = len(self._filtered_skills())
        self._stats_label.config(
            text=(
                f"Всего навыков: {total}   |   "
                f"Отображается: {shown}   |   "
                f"С отклонением от эталона: {changed}"
            )
        )
        self._reset_all_btn.config(state="normal" if changed > 0 else "disabled")

    def _deselect(self) -> None:
        self._sel_label.config(
            text="Выберите микронавык в списке для редактирования",
            fg=Theme.TEXT_MUTED,
        )
        self._edit_ref_btn.config(state="disabled")
        self._reset_one_btn.config(state="disabled")

    def _selected_skill(self) -> dict | None:
        sel = self._tree.selection()
        if not sel:
            return None
        skill_id = int(sel[0])
        return next((s for s in self._skills if s["skill_id"] == skill_id), None)

    def _sort_by(self, col: str) -> None:
        key_map = {
            "task_type":        lambda s: s["task_type"],
            "skill_name":       lambda s: s["skill_name"].lower(),
            "current_priority": lambda s: ["низкий", "средний", "высокий"].index(s["priority"]),
            "ref_priority":     lambda s: ["низкий", "средний", "высокий"].index(s["reference_priority"]),
            "usage":            lambda s: s["usage"],
            "diff_status":      lambda s: int(s["changed"]),
        }
        self._skills.sort(key=key_map.get(col, lambda s: s["skill_name"].lower()))
        self._refresh_tree()

    def _reset_filters(self) -> None:
        self._filter_var.set("")
        self._task_filter_var.set("Все")
        self._changed_only_var.set(False)
        self._refresh_tree()

    def _show_context_menu(self, event) -> None:
        row_id = self._tree.identify_row(event.y)
        if row_id:
            self._tree.selection_set(row_id)
            self._on_row_select()
            self._context_menu.post(event.x_root, event.y_root)

    def _on_row_select(self, _event=None) -> None:
        skill = self._selected_skill()
        if skill is None:
            self._deselect()
            return
        diff_info = (
            f"  (Текущий: {skill['priority']} ≠ Эталон: {skill['reference_priority']})"
            if skill["changed"] else f"  (Эталон: {skill['reference_priority']})"
        )
        self._sel_label.config(
            text=f"Выбран: #{skill['skill_id']} [Задание {skill['task_type']}] «{skill['skill_name']}»{diff_info}",
            fg=Theme.WARNING if skill["changed"] else Theme.TEXT_PRIMARY,
        )
        self._edit_ref_btn.config(state="normal")
        self._reset_one_btn.config(state="normal" if skill["changed"] else "disabled")

    def _on_double_click(self, _event=None) -> None:
        skill = self._selected_skill()
        if skill:
            self._open_edit_dialog(skill)

    def _on_edit_reference(self) -> None:
        skill = self._selected_skill()
        if skill:
            self._open_edit_dialog(skill)

    def _quick_set_current(self, new_prio: str) -> None:
        skill = self._selected_skill()
        if not skill:
            return
        try:
            set_current_priority(self._conn, skill["skill_id"], new_prio)
            self._load_data()
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self._frame)

    def _quick_set_ref(self, new_ref: str) -> None:
        skill = self._selected_skill()
        if not skill:
            return
        try:
            set_reference_priority(self._conn, skill["skill_id"], new_ref)
            self._load_data()
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self._frame)

    def _on_reset_ref_to_default(self) -> None:
        skill = self._selected_skill()
        if not skill:
            return
        if not messagebox.askyesno(
            "Сброс эталона",
            f"Сбросить эталонный приоритет навыка\n«{skill['skill_name']}»\nк стандартному значению «средний»?",
            parent=self._frame
        ):
            return
        try:
            reset_reference_to_default(self._conn, skill["skill_id"])
            self._load_data()
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self._frame)

    def _on_reset_one(self) -> None:
        skill = self._selected_skill()
        if skill is None:
            return
        if not messagebox.askyesno(
            "Откат приоритета",
            f"Вернуть текущий приоритет навыка\n«{skill['skill_name']}»\n"
            f"с «{skill['priority']}» к эталонному «{skill['reference_priority']}»?",
            parent=self._frame,
        ):
            return
        try:
            reset_to_reference(self._conn, skill["skill_id"])
            self._load_data()
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self._frame)

    def _on_reset_all(self) -> None:
        changed = [s for s in self._skills if s["changed"]]
        if not changed:
            messagebox.showinfo("Информация", "Все навыки уже соответствуют своим эталонам.", parent=self._frame)
            return
        if not messagebox.askyesno(
            "Откат всех приоритетов к эталону",
            f"Откатить текущие приоритеты {len(changed)} навыков к их эталонным значениям?",
            parent=self._frame,
        ):
            return
        try:
            n = reset_all_to_reference(self._conn)
            self._load_data()
            messagebox.showinfo("Готово", f"Откачено к эталону навыков: {n}", parent=self._frame)
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self._frame)

    def _on_reload(self) -> None:
        if self._conn:
            self._load_data()

    def _open_edit_dialog(self, skill: dict) -> None:
        dlg = tk.Toplevel(self._frame)
        dlg.title("Настройка приоритетов микронавыка")
        dlg.geometry("520x465")
        dlg.resizable(False, False)
        dlg.transient(self._frame.winfo_toplevel())
        dlg.grab_set()

        # Шапка диалога
        hdr = tk.Frame(dlg, bg=Theme.BG_PANEL, height=50, highlightthickness=1, highlightbackground=Theme.BORDER)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        tk.Frame(hdr, bg=Theme.PRIMARY, width=4).pack(side="left", fill="y")
        tk.Label(
            hdr,
            text="Настройка приоритетов микронавыка",
            bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        ).pack(side="left", padx=14, pady=10)

        body = tk.Frame(dlg, bg=Theme.BG_PANEL)
        body.pack(fill="both", expand=True, padx=20, pady=12)

        # Название навыка в рамке
        skill_card = tk.Frame(body, bg=Theme.BG_SUBTLE, padx=12, pady=8, highlightthickness=1, highlightbackground=Theme.BORDER)
        skill_card.pack(fill="x", pady=(0, 12))

        tk.Label(
            skill_card,
            text=f"Задание № {skill['task_type']}",
            bg=Theme.BG_SUBTLE, fg=Theme.PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        ).pack(anchor="w")

        tk.Label(
            skill_card,
            text=skill["skill_name"],
            bg=Theme.BG_SUBTLE, fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            wraplength=450, justify="left",
        ).pack(anchor="w", pady=(2, 0))

        # ── 1. Секция: Текущий приоритет ──
        cur_frame = tk.LabelFrame(
            body, text="Текущий приоритет",
            bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            padx=12, pady=8,
        )
        cur_frame.pack(fill="x", pady=(0, 10))

        new_cur_var = tk.StringVar(value=skill["priority"])
        cur_btns: dict[str, tk.Button] = {}

        def _update_cur_styles():
            for p, btn in cur_btns.items():
                bg, fg, label = PRIORITY_COLORS[p]
                if new_cur_var.get() == p:
                    btn.config(bg=bg, fg=fg, relief="solid", bd=2)
                else:
                    btn.config(bg="#F3F4F6", fg=Theme.TEXT_SECONDARY, relief="flat", bd=0)

        cur_row = tk.Frame(cur_frame, bg=Theme.BG_PANEL)
        cur_row.pack(fill="x")
        for p in PRIORITY_VALUES:
            b = tk.Button(
                cur_row,
                text=p.capitalize(),
                command=lambda val=p: (new_cur_var.set(val), _update_cur_styles()),
                cursor="hand2", padx=16, pady=5,
                font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            )
            b.pack(side="left", padx=4)
            cur_btns[p] = b
        _update_cur_styles()

        cur_actions = tk.Frame(cur_frame, bg=Theme.BG_PANEL)
        cur_actions.pack(fill="x", pady=(6, 0))

        ttk.Button(
            cur_actions,
            text="Сделать равным эталону",
            command=lambda: (new_cur_var.set(new_ref_var.get()), _update_cur_styles()),
        ).pack(side="left", padx=4)

        # ── 2. Секция: Эталонный приоритет ──
        ref_frame = tk.LabelFrame(
            body, text="Эталонный приоритет",
            bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            padx=12, pady=8,
        )
        ref_frame.pack(fill="x", pady=(0, 10))

        new_ref_var = tk.StringVar(value=skill["reference_priority"])
        ref_btns: dict[str, tk.Button] = {}

        def _update_ref_styles():
            for p, btn in ref_btns.items():
                bg, fg, label = PRIORITY_COLORS[p]
                if new_ref_var.get() == p:
                    btn.config(bg=bg, fg=fg, relief="solid", bd=2)
                else:
                    btn.config(bg="#F3F4F6", fg=Theme.TEXT_SECONDARY, relief="flat", bd=0)

        ref_row = tk.Frame(ref_frame, bg=Theme.BG_PANEL)
        ref_row.pack(fill="x")
        for p in PRIORITY_VALUES:
            b = tk.Button(
                ref_row,
                text=p.capitalize(),
                command=lambda val=p: (new_ref_var.set(val), _update_ref_styles()),
                cursor="hand2", padx=16, pady=5,
                font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            )
            b.pack(side="left", padx=4)
            ref_btns[p] = b
        _update_ref_styles()

        ref_actions = tk.Frame(ref_frame, bg=Theme.BG_PANEL)
        ref_actions.pack(fill="x", pady=(6, 0))

        ttk.Button(
            ref_actions,
            text="Сделать равным текущему",
            command=lambda: (new_ref_var.set(new_cur_var.get()), _update_ref_styles()),
        ).pack(side="left", padx=4)

        ttk.Button(
            ref_actions,
            text="Сбросить эталон к «Средний»",
            command=lambda: (new_ref_var.set("средний"), _update_ref_styles()),
        ).pack(side="left", padx=4)

        # Нижняя панель диалога
        foot = tk.Frame(dlg, bg=Theme.BG_BASE, height=54, highlightthickness=1, highlightbackground=Theme.BORDER)
        foot.pack(fill="x", side="bottom")
        foot.pack_propagate(False)

        def _save():
            new_cur = new_cur_var.get()
            new_ref = new_ref_var.get()
            try:
                set_current_priority(self._conn, skill["skill_id"], new_cur)
                set_reference_priority(self._conn, skill["skill_id"], new_ref)
                dlg.destroy()
                self._load_data()
            except Exception as exc:
                messagebox.showerror("Ошибка", str(exc), parent=dlg)

        tk.Button(
            foot,
            text="Сохранить",
            command=_save,
            bg=Theme.PRIMARY, fg="white",
            activebackground=Theme.PRIMARY_HOVER, activeforeground="white",
            relief="flat", bd=0, cursor="hand2",
            padx=18, pady=6,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side="right", padx=(6, 16), pady=10)

        tk.Button(
            foot,
            text="Отмена",
            command=dlg.destroy,
            bg=Theme.BG_HOVER, fg=Theme.TEXT_SECONDARY,
            activebackground=Theme.BG_ACTIVE,
            relief="solid", bd=1, cursor="hand2",
            padx=14, pady=5,
            font=(Theme.FONT_FAMILY_UI, 10),
        ).pack(side="right", padx=4, pady=10)

        dlg.bind("<Return>", lambda _: _save())
        dlg.bind("<Escape>", lambda _: dlg.destroy())

    def _show_error(self, text: str) -> None:
        tk.Label(
            self._frame, text="Ошибка", bg="white", fg=Theme.DANGER,
            font=(Theme.FONT_FAMILY_UI, 14, "bold"),
        ).pack(pady=(40, 8))
        tk.Label(
            self._frame, text=text, bg="white", fg=Theme.TEXT_SECONDARY,
            font=(Theme.FONT_FAMILY_UI, 11), wraplength=520, justify="left",
        ).pack()
