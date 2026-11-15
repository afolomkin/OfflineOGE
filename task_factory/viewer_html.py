"""Экспорт банка заданий в статичный HTML — работает без библиотек.

Создаёт папку ``html`` рядом с базой: ``html/index.html`` и подключает
картинки из ``images``. Открывается в любом браузере, интернет не нужен,
фильтры и ответы работают на месте.

Запуск::

    python viewer_html.py
    python viewer_html.py --out /tmp/задания_html
"""

from __future__ import annotations

import argparse
import html
import sqlite3
import sys
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent

PAGE_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0; padding: 24px 28px 60px;
  font: 15px/1.5 "DejaVu Sans", "Segoe UI", Arial, sans-serif;
  background: #f5f7f8; color: #263238;
}
h1 { font-size: 22px; margin: 0 0 4px; }
.sub { color: #607d8b; margin-bottom: 18px; }
.panel {
  position: sticky; top: 0; z-index: 5; display: flex; gap: 12px;
  flex-wrap: wrap; align-items: center; padding: 12px 0 16px;
  background: linear-gradient(#f5f7f8 70%, rgba(245,247,248,0));
}
label { font-size: 13px; color: #455a64; display: flex; gap: 6px; align-items: center; }
select, input {
  font: inherit; padding: 5px 8px; border: 1px solid #b0bec5;
  border-radius: 6px; background: #fff; color: inherit;
}
input { min-width: 240px; }
.counter { margin-left: auto; color: #607d8b; font-size: 13px; }
.card {
  background: #fff; border: 1px solid #cfd8dc; border-radius: 10px;
  padding: 14px 16px 10px; margin-bottom: 18px;
  box-shadow: 0 1px 2px rgba(38,50,56,.06);
}
.card img { width: 100%; max-width: 940px; display: block; margin: 6px 0 10px; }
.meta { font-size: 13px; color: #546e7a; }
.meta b { color: #263238; }
.title { font-weight: 600; margin-bottom: 2px; }
details { margin-top: 6px; }
summary { cursor: pointer; color: #37474f; font-size: 14px; }
.answer {
  display: inline-block; margin-top: 8px; padding: 6px 12px;
  background: #e8f5e9; border: 1px solid #a5d6a7; border-radius: 6px;
  font-weight: 600;
}
ul.skills { margin: 8px 0 0; padding-left: 20px; font-size: 13px; color: #4a5c66; }
"""

PAGE_SCRIPT = """
const taskSelect = document.getElementById('task');
const levelSelect = document.getElementById('level');
const queryInput = document.getElementById('query');
const cards = Array.from(document.querySelectorAll('.card'));
const counter = document.getElementById('counter');

function apply() {
  const task = taskSelect.value;
  const level = levelSelect.value;
  const needle = queryInput.value.trim().toLowerCase();
  let shown = 0;
  for (const card of cards) {
    const okTask = !task || card.dataset.task === task;
    const okLevel = !level || card.dataset.level === level;
    const okQuery = !needle || card.dataset.text.includes(needle);
    const visible = okTask && okLevel && okQuery;
    card.hidden = !visible;
    if (visible) shown += 1;
  }
  counter.textContent = `${shown} из ${cards.length}`;
}

taskSelect.addEventListener('change', apply);
levelSelect.addEventListener('change', apply);
queryInput.addEventListener('input', apply);
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') { queryInput.value = ''; apply(); }
});
apply();
"""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Экспорт заданий в HTML")
    parser.add_argument(
        "--db", default=str(BASE / "tasks_generated.db"), help="база заданий"
    )
    parser.add_argument(
        "--images", default=str(BASE / "images"), help="папка с картинками"
    )
    parser.add_argument(
        "--out", default=str(BASE / "html"), help="куда положить index.html"
    )
    parser.add_argument(
        "--open", action="store_true", help="открыть браузер после экспорта"
    )
    return parser.parse_args(argv)


def read_tasks(db_path: Path) -> list[dict]:
    if not db_path.is_file():
        raise FileNotFoundError(db_path)
    uri = "file:" + str(db_path) + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=3.0)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "SELECT task_num, image_path, answer, level, family, "
            "family_title, statement FROM tasks ORDER BY task_num, id"
        ).fetchall()
        skills: dict[str, list[tuple[str, float]]] = {}
        for row in connection.execute(
            "SELECT ts.task_id, ts.weight, s.skill_name FROM task_skills ts "
            "LEFT JOIN skills s ON s.skill_id = ts.skill_id "
            "ORDER BY ts.weight DESC"
        ):
            name = row["skill_name"] or "навык без названия"
            skills.setdefault(str(row["task_id"]), []).append(
                (name, float(row["weight"] or 0))
            )
    finally:
        connection.close()

    tasks = []
    for row in rows:
        key = str(row["image_path"])
        tasks.append(
            {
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


def render_card(task: dict, images_prefix: str) -> str:
    """Одна карточка: бланк, карточка данных, скрытый ответ и навыки."""
    skills = "".join(
        f"<li>{html.escape(name)} — {weight:.2f}</li>"
        for name, weight in task["skills"]
    ) or "<li>навыки не указаны</li>"
    text = (
        f"{task['statement']} {task['answer']} {task['family']}"
    ).lower().replace('"', " ")
    return f"""<article class="card" data-task="{task['task_num']}"
  data-level="{task['level']}" data-text="{html.escape(text, quote=True)}">
  <div class="title">Задание №{task['task_num']} — {html.escape(task['family'])}</div>
  <div class="meta">уровень {task['level']} · {html.escape(task['image_path'])}</div>
  <img src="{images_prefix}/{html.escape(task['image_path'])}"
       alt="Задание №{task['task_num']}" loading="lazy">
  <details>
    <summary>Ответ и навыки</summary>
    <div class="answer">{html.escape(task['answer'])}</div>
    <ul class="skills">{skills}</ul>
  </details>
</article>"""


def build(db_path: Path, images: Path, out_dir: Path) -> Path:
    """Собирает index.html и возвращает путь к нему."""
    tasks = read_tasks(db_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        images_prefix = Path(
            __import__("os").path.relpath(images, out_dir)
        ).as_posix()
    except ValueError:
        images_prefix = images.as_uri()

    cards = "\n".join(render_card(task, images_prefix) for task in tasks)
    counts: dict[int, int] = {}
    for task in tasks:
        counts[task["task_num"]] = counts.get(task["task_num"], 0) + 1
    summary = ", ".join(f"№{num}: {total}" for num, total in sorted(counts.items()))

    page = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Банк заданий ОГЭ — просмотр</title>
<style>{PAGE_STYLE}</style>
</head>
<body>
<h1>Банк заданий ОГЭ</h1>
<div class="sub">Всего {len(tasks)} заданий · {html.escape(summary)}</div>
<div class="panel">
  <label>Задание
    <select id="task">
      <option value="">все</option>
      {"".join(f'<option value="{num}">№{num}</option>' for num in sorted(counts))}
    </select>
  </label>
  <label>Уровень
    <select id="level">
      <option value="">все</option>
      <option value="0">0</option>
      <option value="1">1</option>
      <option value="2">2</option>
    </select>
  </label>
  <label>Поиск
    <input id="query" type="search" placeholder="слово из условия или ответ">
  </label>
  <span class="counter" id="counter"></span>
</div>
{cards}
<script>{PAGE_SCRIPT}</script>
</body>
</html>
"""
    index = out_dir / "index.html"
    index.write_text(page, encoding="utf-8")
    return index


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        index = build(Path(args.db), Path(args.images), Path(args.out))
    except FileNotFoundError as error:
        print(f"не найдена база заданий: {error}")
        return 1
    print(f"готово: {index}")
    if args.open:
        webbrowser.open(index.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())