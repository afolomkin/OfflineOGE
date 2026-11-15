"""Просмотрщик заданий на чистом Tkinter — без сторонних библиотек.

Запасной вариант, когда PySide6 не установлен: список заданий, фильтры по
номеру и уровню, поиск, картинка задания, ответ по кнопке и навыки.

Запуск::

    python viewer_tk.py
    python viewer_tk.py --db tasks_generated.db --images images
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

BASE = Path(__file__).resolve().parent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Просмотр заданий (Tkinter)")
    parser.add_argument(
        "--db", default=str(BASE / "tasks_generated.db"),
        help="путь к базе заданий",
    )
    parser.add_argument(
        "--images", default=str(BASE / "images"),
        help="папка с картинками",
    )
    return parser.parse_args(argv)


class Store:
    """Чтение заданий из базы (только чтение, без блокировок)."""

    def __init__(self, db_path: Path):
        self.db_path = db_path

    def load(self) -> list[dict]:
        if not self.db_path.is_file():
            raise FileNotFoundError(self.db_path)
        uri = "file:" + str(self.db_path) + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=3.0)
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(
                "SELECT id, task_num, image_path, answer, level, family, "
                "family_title, statement FROM tasks ORDER BY task_num, id"
            ).fetchall()
            skills: dict[str, list[str]] = {}
            for row in connection.execute(
                "SELECT ts.task_id, ts.weight, s.skill_name FROM task_skills ts "
                "LEFT JOIN skills s ON s.skill_id = ts.skill_id "
                "ORDER BY ts.weight DESC"
            ):
                name = row["skill_name"] or "навык без названия"
                skills.setdefault(str(row["task_id"]), []).append(
                    f"{name} — {float(row['weight'] or 0):.2f}"
                )
        finally:
            connection.close()

        tasks: list[dict] = []
        for row in rows:
            key = str(row["image_path"])
            tasks.append(
                {
                    "id": int(row["id"] or 0),
                    "task_num": int(row["task_num"] or 0),
                    "image_path": key,
                    "answer": str(row["answer"] or ""),
                    "level": int(row["level"] or 0),
                    "family": str(row["family_title"] or row["family"] or ""),
                    "statement": str(row["statement"] or ""),
                    "skills": skills.get(key, []),
                }
            )
        return tasks


def filter_tasks(tasks: list[dict], task_num: int | None,
                 level: int | None, needle: str) -> list[dict]:
    """Отбирает задания по номеру, уровню и подстроке в тексте/ответе."""
    query = needle.strip().lower()
    return [
        task
        for task in tasks
        if (task_num is None or task["task_num"] == task_num)
        and (level is None or task["level"] == level)
        and (
            not query
            or query in task["statement"].lower()
            or query in task["answer"].lower()
        )
    ]


class App:
    """Окно просмотра: список слева, бланк и карточка справа."""

    def __init__(self, root: tk.Tk, db_path: Path, images: Path):
        self.root = root
        self.images = images
        self.tasks = Store(db_path).load()
        self.shown: list[dict] = []
        self.answer_visible = False
        self.photo: tk.PhotoImage | None = None

        root.title("Просмотр заданий — OfflineOGE")
        root.geometry("1280x860")

        filters = ttk.Frame(root, padding=6)
        filters.pack(side="top", fill="x")

        ttk.Label(filters, text="Задание:").pack(side="left")
        self.task_box = ttk.Combobox(
            filters, width=10, state="readonly",
            values=["все"] + [f"№{num}" for num in range(1, 11)],
        )
        self.task_box.current(0)
        self.task_box.pack(side="left", padx=(4, 12))
        self.task_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())

        ttk.Label(filters, text="Уровень:").pack(side="left")
        self.level_box = ttk.Combobox(
            filters, width=6, state="readonly", values=["все", "0", "1", "2"],
        )
        self.level_box.current(0)
        self.level_box.pack(side="left", padx=(4, 12))
        self.level_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())

        ttk.Label(filters, text="Поиск:").pack(side="left")
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(filters, textvariable=self.query, width=32).pack(
            side="left", padx=4
        )

        self.counter = ttk.Label(filters, text="")
        self.counter.pack(side="right")

        body = ttk.Panedwindow(root, orient="horizontal")
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body, padding=(6, 0, 6, 6))
        self.listbox = tk.Listbox(left, activestyle="none", exportselection=False)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", lambda _event: self.show_selected())
        body.add(left, weight=0)

        right = ttk.Frame(body, padding=6)
        self.canvas = tk.Canvas(right, background="#f5f7f8", highlightthickness=0)
        vbar = ttk.Scrollbar(right, orient="vertical", command=self.canvas.yview)
        hbar = ttk.Scrollbar(right, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        self.info = tk.Text(right, height=10, wrap="word")
        self.info.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.info.configure(state="disabled")
        body.add(right, weight=1)

        self.answer_button = ttk.Button(
            root, text="Показать ответ (Space)", command=self.toggle_answer
        )
        self.answer_button.pack(side="bottom", fill="x", padx=6, pady=6)

        root.bind("<space>", lambda _event: self.toggle_answer())
        root.bind("<Escape>", lambda _event: root.destroy())

        self.refresh()

    def refresh(self) -> None:
        """Перечитывает фильтры и перестраивает список."""
        chosen = self.task_box.get()
        task_num = None if chosen == "все" else int(chosen.lstrip("№"))
        level_text = self.level_box.get()
        level = None if level_text == "все" else int(level_text)
        needle = self.query.get().strip().lower()

        self.shown = filter_tasks(self.tasks, task_num, level, needle)
        self.listbox.delete(0, tk.END)
        for task in self.shown:
            self.listbox.insert(
                tk.END,
                f"№{task['task_num']} · ур.{task['level']} · {task['family']}",
            )
        self.counter.configure(text=f"{len(self.shown)} из {len(self.tasks)}")
        if self.shown:
            self.listbox.selection_clear(0, tk.END)
            self.listbox.selection_set(0)
            self.show_selected()

    def current(self) -> dict | None:
        selection = self.listbox.curselection()
        if not selection:
            return None
        index = int(selection[0])
        if index >= len(self.shown):
            return None
        return self.shown[index]

    def show_selected(self) -> None:
        """Рисует картинку задания и карточку с данными."""
        task = self.current()
        if task is None:
            return
        path = self.images / task["image_path"]
        self.canvas.delete("all")
        self.photo = None
        if path.is_file():
            try:
                self.photo = tk.PhotoImage(file=str(path))
            except tk.TclError:
                self.photo = None
        if self.photo is not None:
            self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
            self.canvas.configure(scrollregion=(0, 0, self.photo.width(),
                                                self.photo.height()))
        else:
            self.canvas.create_text(
                20, 20, anchor="nw", text=f"Картинка не найдена:\n{path}"
            )
            self.canvas.configure(scrollregion=(0, 0, 480, 120))

        answer = task["answer"] if self.answer_visible else "скрыт"
        lines = [
            f"Задание №{task['task_num']}",
            f"Уровень: {task['level']}",
            f"Семейство: {task['family']}",
            f"Файл: {path}",
            f"Ответ: {answer}",
            "",
            "Навыки:",
        ]
        lines += [f"  • {item}" for item in task["skills"]] or ["  • нет"]
        lines += ["", "Текст задания:", task["statement"]]
        self.info.configure(state="normal")
        self.info.delete("1.0", tk.END)
        self.info.insert("1.0", "\n".join(lines))
        self.info.configure(state="disabled")

    def toggle_answer(self) -> None:
        self.answer_visible = not self.answer_visible
        self.answer_button.configure(
            text="Скрыть ответ (Space)" if self.answer_visible
            else "Показать ответ (Space)"
        )
        self.show_selected()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = tk.Tk()
    try:
        App(root, Path(args.db), Path(args.images))
    except FileNotFoundError as error:
        print(f"не найдена база заданий: {error}")
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
