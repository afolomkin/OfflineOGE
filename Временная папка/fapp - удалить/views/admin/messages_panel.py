"""Admin messaging panel — Flet port of TeacherMessagesPanel."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sqlite3
from datetime import datetime
from typing import Any, Callable

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.admin import skills_common as ui



# ---------------------------------------------------------------------------
# Lightweight MessageManager (avoids tkinter dep from app.core.messaging)
# ---------------------------------------------------------------------------

class _MessageManager:

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c

    def send_message(
        self,
        student_id: int,
        sender_type: str,
        message_text: str,
        sender_id: int | None = None,
        task_images: list[str] | None = None,
        reply_to_message_id: int | None = None,
    ) -> int:
        conn = self._conn()
        try:
            cur = conn.cursor()
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cur.execute("PRAGMA table_info(messages)")
            cols = [c[1] for c in cur.fetchall()]
            if "reply_to_message_id" not in cols:
                cur.execute("ALTER TABLE messages ADD COLUMN reply_to_message_id INTEGER")
                conn.commit()
            task_image_str = json.dumps(task_images, ensure_ascii=False) if task_images else None
            cur.execute(
                "INSERT INTO messages (sender_type,sender_id,student_id,message_text,timestamp,is_read,task_image,reply_to_message_id) VALUES (?,?,?,?,?,0,?,?)",
                (sender_type, sender_id, student_id, message_text, ts, task_image_str, reply_to_message_id),
            )
            conn.commit()
            mid = cur.lastrowid
            return mid  # type: ignore[return-value]
        finally:
            conn.close()

    def get_messages(self, student_id: int, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(messages)")
            cols = [c[1] for c in cur.fetchall()]
            if "reply_to_message_id" in cols:
                cur.execute(
                    "SELECT m.message_id, m.sender_type, m.sender_id, m.student_id, m.message_text, m.timestamp, m.is_read, m.task_image, m.reply_to_message_id, "
                    "r.message_text as reply_to_text, r.sender_type as reply_to_sender_type, r.task_image as reply_to_task_image "
                    "FROM messages m LEFT JOIN messages r ON m.reply_to_message_id = r.message_id WHERE m.student_id = ? ORDER BY m.timestamp ASC LIMIT ?",
                    (student_id, limit),
                )
            else:
                cur.execute(
                    "SELECT message_id, sender_type, sender_id, student_id, message_text, timestamp, is_read, task_image FROM messages WHERE student_id = ? ORDER BY timestamp ASC LIMIT ?",
                    (student_id, limit),
                )
            rows = [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()
        for row in rows:
            raw = row.get("task_image")
            if raw:
                try:
                    row["task_images"] = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    row["task_images"] = [raw]
            else:
                row["task_images"] = []
        return rows

    def get_unread_count(self, student_id: int, for_student: bool = True) -> int:
        conn = self._conn()
        try:
            cur = conn.cursor()
            st = "teacher" if for_student else "student"
            cur.execute("SELECT COUNT(*) FROM messages WHERE student_id=? AND sender_type=? AND is_read=0", (student_id, st))
            n = cur.fetchone()[0]
            return n
        finally:
            conn.close()

    def mark_as_read(self, message_id: int) -> None:
        conn = self._conn()
        try:
            conn.execute("UPDATE messages SET is_read=1 WHERE message_id=?", (message_id,))
            conn.commit()
        finally:
            conn.close()

    def mark_all_as_read(self, student_id: int, reader_type: str = "student") -> None:
        conn = self._conn()
        try:
            st = "teacher" if reader_type == "student" else "student"
            conn.execute("UPDATE messages SET is_read=1 WHERE student_id=? AND sender_type=? AND is_read=0", (student_id, st))
            conn.commit()
        finally:
            conn.close()

    def get_all_student_ids_with_messages(self) -> list[int]:
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT student_id FROM messages ORDER BY student_id")
            ids = [r[0] for r in cur.fetchall()]
            return ids
        finally:
            conn.close()

    def get_chat_summary(self, student_id: int) -> dict[str, Any]:
        conn = self._conn()
        try:
            cur = conn.cursor()
            cur.execute("SELECT message_text, timestamp, sender_type FROM messages WHERE student_id=? ORDER BY timestamp DESC LIMIT 1", (student_id,))
            last = cur.fetchone()
            unread = self.get_unread_count(student_id, for_student=False)
            cur.execute("SELECT COUNT(*) FROM messages WHERE student_id=?", (student_id,))
            total = cur.fetchone()[0]
        finally:
            conn.close()
        return {
            "student_id": student_id,
            "last_message": last["message_text"] if last else "",
            "last_timestamp": last["timestamp"] if last else "",
            "last_sender_type": last["sender_type"] if last else "",
            "unread_count": unread,
            "total_messages": total,
        }

    def delete_message(self, message_id: int) -> None:
        conn = self._conn()
        try:
            conn.execute("DELETE FROM messages WHERE message_id=?", (message_id,))
            conn.commit()
        finally:
            conn.close()


def _read_students(db_path: str) -> list[dict[str, Any]]:
    if not os.path.exists(db_path):
        return []
    try:
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT COALESCE(klass,''), lname, fname, COALESCE(och,''), COALESCE(avg,0.0), COALESCE(level,0), id "
                "FROM students ORDER BY klass, lname, fname"
            )
            rows = cur.fetchall()
        finally:
            conn.close()
    except Exception:
        return []
    return [{"klass": r[0] or "", "lname": r[1] or "", "fname": r[2] or "", "och": r[3] or "", "avg": float(r[4]) if r[4] is not None else 0.0, "level": int(r[5]) if r[5] is not None else 0, "id": int(r[6])} for r in rows]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_student_cache(db_path: str) -> dict[int, dict[str, str]]:
    cache: dict[int, dict[str, str]] = {}
    try:
        for s in _read_students(db_path):
            cache[int(s["id"])] = {
                "class": s["klass"],
                "lname": s["lname"],
                "fname": s["fname"],
                "och": s["och"],
            }
    except Exception:
        pass
    return cache


def _fio_short(info: dict[str, str]) -> str:
    f = info.get("fname", "")
    o = info.get("och", "")
    return f"{info['lname']} {f[0]}. {o[0]}." if f and o else info["lname"]


def _fio_full(info: dict[str, str]) -> str:
    return f"{info['lname']} {info['fname']} {info['och']} ({info['class']})"


def _time_str(ts: str) -> str:
    try:
        return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").strftime("%H:%M")
    except Exception:
        return ts


def _image_to_b64(filepath: str, task_image: str, max_w: int = 300) -> str | None:
    try:
        from PIL import Image
        from io import BytesIO
        path = os.path.join(filepath, task_image)
        if not os.path.exists(path):
            return None
        img = Image.open(path)
        img.thumbnail((max_w, max_w), Image.Resampling.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def _load_student_tests(db_path: str, filepath: str, student_id: int) -> list[dict[str, Any]]:
    """Load test history for a student, returning list of test dicts sorted newest first."""
    tests: list[dict[str, Any]] = []
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute(
            "SELECT COALESCE(klass,''), lname, fname, COALESCE(och,'') "
            "FROM students WHERE id=? LIMIT 1",
            (student_id,),
        )
        row = cur.fetchone()
        conn.close()
    except Exception:
        row = None
    if not row:
        return tests
    si = {"class": row[0].strip(), "lname": row[1].strip(), "fname": row[2].strip(), "och": (row[3] or "").strip()}
    try:
        from app.core import test_history_repo
        for line in test_history_repo.iter_legacy_lines(db_path):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|")
            if len(parts) < 49:
                continue
            if (parts[3].strip() == si["class"] and parts[4].strip() == si["lname"]
                    and parts[5].strip() == si["fname"] and parts[6].strip() == si["och"]):
                variant = parts[0].strip()
                td: dict[str, Any] = {"variant": variant, "date": parts[2].strip(), "task_files": [], "answers": [], "scores": []}
                for i in range(10):
                    td["task_files"].append(parts[7 + i].strip() if len(parts) > 7 + i else "")
                    td["answers"].append(parts[17 + i].strip() if len(parts) > 17 + i else "")
                    try:
                        td["scores"].append(int(parts[27 + i].strip()) if len(parts) > 27 + i else 1)
                    except ValueError:
                        td["scores"].append(1)
                tests.append(td)
    except Exception:
        pass
    tests.sort(key=lambda t: t["date"], reverse=True)
    return tests


def _load_correct_answers(filepath: str) -> dict[str, str]:
    try:
        from app.core.tasks_repository import get_answer_map
        return get_answer_map(filepath)
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Student picker dialog
# ---------------------------------------------------------------------------

def _open_student_picker(
    page: ft.Page, db_path: str, cache: dict[int, dict[str, str]], callback: Callable[[int], None],
) -> None:
    students = list(cache.items())
    classes = sorted({info["class"] for _, info in students})

    search_tf = ft.TextField(
        label="Поиск по ФИО",
        width=300,
        text_size=Theme.SIZE_NORMAL,
        border_radius=10,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
    )
    class_dd = ui.dropdown(
        "Класс", width=160, value="Все",
        options=[ui.option("Все")] + [ui.option(c) for c in classes],
    )
    list_col = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=4)

    def _render(_e: Any = None) -> None:
        kl = class_dd.value or "Все"
        q = (search_tf.value or "").lower()
        list_col.controls.clear()
        for sid, info in students:
            if kl != "Все" and info["class"] != kl:
                continue
            fio = f"{info['lname']} {info['fname']} {info['och']}"
            if q and q not in fio.lower() and q not in info["class"].lower():
                continue
            list_col.controls.append(
                ft.ListTile(
                    title=ft.Text(fio, color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
                    subtitle=ft.Text(info["class"], color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL),
                    on_click=lambda _e, s=sid: _pick(s),
                )
            )
        if not list_col.controls:
            list_col.controls.append(
                ft.Text("Ничего не найдено", color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER),
            )
        page.update()

    def _pick(sid: int) -> None:
        close_dialog(page, dlg)
        callback(sid)

    search_tf.on_change = _render
    class_dd.on_select = _render

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("Выберите ученика", color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
        content=ft.Container(
            width=600, height=500,
            content=ft.Column([
                ft.Row([class_dd, search_tf], spacing=8),
                ft.Divider(color=Theme.DIVIDER),
                list_col,
            ], spacing=8, expand=True),
        ),
        actions=[ft.TextButton("Отмена", on_click=lambda _e: close_dialog(page, dlg))],
        bgcolor=Theme.BG_PANEL,
        shape=ft.RoundedRectangleBorder(radius=12),
    )
    dlg.on_dismiss = lambda _e: close_dialog(page, dlg)
    _render()
    open_dialog(page, dlg)


# ---------------------------------------------------------------------------
# Image selector dialog (two-column: tests ↔ tasks with thumbnails)
# ---------------------------------------------------------------------------

def _open_image_selector(
    page: ft.Page, filepath: str, student_id: int, callback: Callable[[str], None],
) -> None:
    db_path = os.path.join(filepath, "database.db")
    tests = _load_student_tests(db_path, filepath, student_id)
    answers_map = _load_correct_answers(filepath)

    tests_col = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=4)
    tasks_col = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=6)
    tasks_title = ft.Text("Выберите тест слева", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)

    dlg: ft.AlertDialog | None = None

    def _close_selector() -> None:
        dlg.open = False
        page.dialog = dlg
        page.update()

    def _cancel(_e: Any = None) -> None:
        _close_selector()

    def _pick(rel_path: str) -> None:
        _close_selector()
        callback(rel_path)

    def _show_tasks(test: dict[str, Any]) -> None:
        tasks_col.controls.clear()
        tasks_title.value = f"Задания варианта {test['variant']}"
        for i in range(10):
            tf = test["task_files"][i]
            if not tf:
                continue
            score = test["scores"][i]
            student_ans = test["answers"][i]
            correct_ans = answers_map.get(tf, "")
            rel_path = f"{i + 1}/{tf}"
            border_color = Theme.DANGER if score == 0 else Theme.BORDER

            thumb_b64 = _image_to_b64(filepath, rel_path, max_w=200)
            thumb_widget: ft.Control
            if thumb_b64:
                thumb_widget = ft.Container(
                    content=ft.Image(src="data:image/png;base64," + thumb_b64, fit=ft.BoxFit.CONTAIN, width=180, height=140),
                    border=ft.border.all(2, border_color),
                    border_radius=6,
                    ink=True,
                    on_click=lambda _e, rp=rel_path: _pick(rp),
                    tooltip="Нажмите для выбора",
                )
            else:
                thumb_widget = ft.Container(
                    content=ft.Text("Нет изображения", color=Theme.TEXT_MUTED, size=Theme.SIZE_SMALL),
                    width=180, height=80, alignment=ft.alignment.center,
                    border=ft.border.all(1, Theme.BORDER), border_radius=6,
                )

            ans_color = Theme.DANGER if score == 0 else Theme.SUCCESS
            info_controls: list[ft.Control] = [
                ft.Text(f"Задание {i + 1}", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
                ft.Text(tf, size=Theme.SIZE_SMALL, color=Theme.TEXT_MUTED),
            ]
            if student_ans:
                info_controls.append(ft.Text(f"Ответ: {student_ans}", size=Theme.SIZE_SMALL, color=ans_color, weight=ft.FontWeight.W_600))
            if correct_ans:
                info_controls.append(ft.Text(f"Верно: {correct_ans}", size=Theme.SIZE_SMALL, color=Theme.PRIMARY))
            info_controls.append(
                ft.TextButton("Выбрать", on_click=lambda _e, rp=rel_path: _pick(rp)),
            )

            card = ft.Container(
                content=ft.Row([
                    ft.Column(info_controls, spacing=2, width=180),
                    thumb_widget,
                ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START),
                padding=10,
                border=ft.border.all(2 if score == 0 else 1, border_color),
                border_radius=8,
                bgcolor=Theme.BG_CARD if hasattr(Theme, "BG_CARD") else Theme.BG_PANEL,
            )
            tasks_col.controls.append(card)
        if not tasks_col.controls:
            tasks_col.controls.append(ft.Text("Нет заданий", color=Theme.TEXT_MUTED))
        page.update()

    if not tests:
        tests_col.controls.append(
            ft.Text("У ученика пока нет пройденных тестов", color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER),
        )
    else:
        for test in tests:
            tests_col.controls.append(
                ft.Container(
                    content=ft.Column([
                        ft.Text(f"Вариант {test['variant']}", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
                        ft.Text(test["date"] or "Дата неизвестна", size=Theme.SIZE_SMALL, color=Theme.TEXT_MUTED),
                    ], spacing=2),
                    padding=ft.padding.symmetric(horizontal=12, vertical=8),
                    border_radius=8,
                    ink=True,
                    on_click=lambda _e, t=test: _show_tasks(t),
                    bgcolor=Theme.BG_PANEL,
                )
            )

    left_panel = ft.Container(
        width=260,
        content=ft.Column([
            ft.Text("Тесты ученика", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
            tests_col,
        ], spacing=8, expand=True),
        padding=10,
    )
    right_panel = ft.Container(
        expand=True,
        content=ft.Column([
            tasks_title,
            tasks_col,
            ft.Container(
                content=ft.Row([
                    ft.Container(expand=True),
                    ft.TextButton("Отмена", on_click=_cancel, style=ft.ButtonStyle(color=Theme.TEXT_SECONDARY)),
                ]),
                padding=ft.padding.only(top=8),
            ),
        ], spacing=8, expand=True),
        padding=10,
    )

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("Выберите задание из тестов ученика", color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
        content=ft.Container(
            width=900, height=600,
            content=ft.Row([left_panel, ft.VerticalDivider(color=Theme.DIVIDER), right_panel], expand=True, spacing=0),
        ),
        on_dismiss=_close_selector,
        bgcolor=Theme.BG_PANEL,
        shape=ft.RoundedRectangleBorder(radius=12),
    )
    open_dialog(page, dlg)


# ---------------------------------------------------------------------------
# Image viewer dialog
# ---------------------------------------------------------------------------

def _open_image_viewer(page: ft.Page, filepath: str, task_image: str) -> None:
    b64 = _image_to_b64(filepath, task_image, max_w=900)
    if not b64:
        show_snackbar(page, "Изображение не найдено", bgcolor=Theme.WARNING)
        return
    dlg = ft.AlertDialog(
        modal=False,
        content=ft.Container(
            width=920, height=700,
            content=ft.Image(
                src="data:image/png;base64," + b64,
                fit=ft.BoxFit.CONTAIN,
            ),
        ),
        actions=[ft.TextButton("Закрыть", on_click=lambda _e: close_dialog(page, dlg))],
        bgcolor=Theme.BG_PANEL,
        shape=ft.RoundedRectangleBorder(radius=12),
    )
    dlg.on_dismiss = lambda _e: close_dialog(page, dlg)
    open_dialog(page, dlg)


# ---------------------------------------------------------------------------
# Main builder
# ---------------------------------------------------------------------------

def build_messages_panel(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    filepath = state.filepath or ""
    mgr = _MessageManager(db_path)
    cache = _load_student_cache(db_path)

    selected: dict[str, int | None] = {"student_id": None}
    loaded_ids: set[int] = set()
    selected_images: list[str] = []
    auto_refresh_running: dict[str, bool] = {"active": True}

    # ---- Left panel controls ----
    unread_badge = ft.Container(
        content=ft.Text("", size=11, weight=ft.FontWeight.BOLD, color=Theme.TEXT_ON_PRIMARY),
        bgcolor=Theme.DANGER,
        border_radius=12,
        padding=ft.padding.symmetric(horizontal=8, vertical=2),
        visible=False,
    )
    search_tf = ft.TextField(
        hint_text="Поиск по ФИО, классу…",
        text_size=Theme.SIZE_NORMAL,
        border_radius=10,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        height=40,
        content_padding=ft.padding.symmetric(horizontal=12, vertical=0),
        on_change=lambda _e: _filter_chats(),
    )
    classes = sorted({info["class"] for info in cache.values()})
    class_dd = ui.dropdown(
        "Класс", width=140, value="Все",
        options=[ui.option("Все")] + [ui.option(c) for c in classes],
        on_select=lambda _e: _filter_chats(),
    )
    chat_list_col = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=0)
    all_chats: list[dict[str, Any]] = []

    # ---- Right panel controls ----
    chat_title = ft.Text("Выберите чат", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_ON_PRIMARY)
    messages_col = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=4)
    input_tf = ft.TextField(
        hint_text="Введите сообщение…",
        text_size=Theme.SIZE_NORMAL,
        border_radius=10,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        multiline=True,
        min_lines=1,
        max_lines=4,
        expand=True,
        on_submit=lambda _e: _send_message(),
    )
    attachment_preview = ft.Container(visible=False)

    # ---- Functions ----
    def _update_badge(total: int) -> None:
        if total > 0:
            unread_badge.content.value = str(total)  # type: ignore[union-attr]
            unread_badge.visible = True
        else:
            unread_badge.visible = False

    def _load_chats() -> None:
        all_chats.clear()
        student_ids = mgr.get_all_student_ids_with_messages()
        total_unread = 0
        for sid in student_ids:
            info = cache.get(sid)
            if not info:
                continue
            summary = mgr.get_chat_summary(sid)
            all_chats.append({
                "student_id": sid,
                "class": info["class"],
                "lname": info["lname"],
                "fname": info["fname"],
                "och": info["och"],
                "last_message": summary["last_message"],
                "last_timestamp": summary["last_timestamp"],
                "unread_count": summary["unread_count"],
            })
            total_unread += summary["unread_count"]
        all_chats.sort(key=lambda x: x["last_timestamp"], reverse=True)
        _update_badge(total_unread)
        _filter_chats()

    def _filter_chats() -> None:
        chat_list_col.controls.clear()
        kl = class_dd.value or "Все"
        q = (search_tf.value or "").lower()
        for chat in all_chats:
            if kl != "Все" and chat["class"] != kl:
                continue
            if q:
                fio = f"{chat['lname']} {chat['fname']} {chat['och']}".lower()
                if q not in fio and q not in chat["class"].lower():
                    continue
            chat_list_col.controls.append(_chat_item(chat))
            chat_list_col.controls.append(ft.Divider(height=1, color=Theme.BORDER))
        if not chat_list_col.controls:
            chat_list_col.controls.append(
                ft.Container(
                    content=ft.Text("Нет чатов", color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER),
                    padding=40, alignment=ft.Alignment.CENTER,
                )
            )
        page.update()

    def _chat_item(chat: dict[str, Any]) -> ft.Control:
        sid = chat["student_id"]
        is_selected = selected["student_id"] == sid
        unread = chat["unread_count"]
        preview = chat["last_message"][:40] + "…" if len(chat["last_message"]) > 40 else chat["last_message"]

        badge = ft.Container(
            content=ft.Text(str(unread), size=10, weight=ft.FontWeight.BOLD, color=Theme.TEXT_ON_PRIMARY),
            bgcolor=Theme.DANGER,
            border_radius=12,
            padding=ft.padding.symmetric(horizontal=6, vertical=2),
            visible=unread > 0,
        )

        return ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text(
                        _fio_short(chat),
                        weight=ft.FontWeight.BOLD if unread > 0 else ft.FontWeight.NORMAL,
                        color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL,
                    ),
                    ft.Container(expand=True),
                    ft.Text(_time_str(chat["last_timestamp"]), size=Theme.SIZE_SMALL, color=Theme.TEXT_MUTED),
                ], spacing=4),
                ft.Row([
                    ft.Text(chat["class"], size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                ]),
                ft.Row([
                    ft.Text(preview, size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY, expand=True),
                    badge,
                ], spacing=4),
            ], spacing=2, tight=True),
            padding=ft.padding.symmetric(horizontal=14, vertical=10),
            bgcolor=Theme.PRIMARY_LIGHT if is_selected else Theme.BG_PANEL,
            on_click=lambda _e, s=sid: _open_chat(s),
            ink=True,
        )

    def _open_chat(sid: int) -> None:
        selected["student_id"] = sid
        info = cache.get(sid)
        if info:
            chat_title.value = _fio_full(info)
        mgr.mark_all_as_read(sid, reader_type="teacher")
        _load_messages()
        _load_chats()

    def _load_messages() -> None:
        messages_col.controls.clear()
        loaded_ids.clear()
        sid = selected["student_id"]
        if not sid:
            messages_col.controls.append(
                ft.Container(
                    content=ft.Text("Выберите чат из списка слева", color=Theme.TEXT_MUTED, size=Theme.SIZE_LARGE),
                    padding=80, alignment=ft.Alignment.CENTER, expand=True,
                )
            )
            page.update()
            return
        msgs = mgr.get_messages(sid)
        if not msgs:
            messages_col.controls.append(
                ft.Container(
                    content=ft.Text("Нет сообщений\nНапишите первое сообщение!", color=Theme.TEXT_MUTED),
                    padding=80, alignment=ft.Alignment.CENTER, expand=True,
                )
            )
            page.update()
            return
        for msg in msgs:
            messages_col.controls.append(_message_bubble(msg, is_admin=True))
            loaded_ids.add(msg["message_id"])
        page.update()

    def _message_bubble(msg: dict[str, Any], *, is_admin: bool) -> ft.Control:
        is_teacher = msg["sender_type"] == "teacher"
        if is_admin:
            bubble_bg = Theme.PRIMARY if is_teacher else Theme.BG_PANEL
            text_color = Theme.TEXT_ON_PRIMARY if is_teacher else Theme.TEXT_PRIMARY
            align = ft.MainAxisAlignment.END if is_teacher else ft.MainAxisAlignment.START
        else:
            bubble_bg = Theme.PRIMARY if not is_teacher else Theme.BG_PANEL
            text_color = Theme.TEXT_ON_PRIMARY if not is_teacher else Theme.TEXT_PRIMARY
            align = ft.MainAxisAlignment.END if not is_teacher else ft.MainAxisAlignment.START

        bubble_items: list[ft.Control] = []

        if msg.get("reply_to_message_id") and msg.get("reply_to_text"):
            sender_label = "Учитель" if msg.get("reply_to_sender_type") == "teacher" else "Ученик"
            reply_text = msg["reply_to_text"][:100] + "…" if len(msg.get("reply_to_text", "")) > 100 else msg.get("reply_to_text", "")
            bubble_items.append(
                ft.Container(
                    content=ft.Column([
                        ft.Text(sender_label, size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD, color=Theme.TEXT_TERTIARY),
                        ft.Text(reply_text, size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                    ], spacing=2, tight=True),
                    bgcolor=Theme.BG_HOVER,
                    border=ft.border.only(left=ft.BorderSide(3, Theme.PRIMARY)),
                    border_radius=6,
                    padding=ft.padding.symmetric(horizontal=10, vertical=6),
                    margin=ft.margin.only(bottom=4),
                )
            )

        if msg.get("task_images"):
            for ti in msg["task_images"]:
                b64 = _image_to_b64(filepath, ti, max_w=300)
                if b64:
                    bubble_items.append(
                        ft.GestureDetector(
                            content=ft.Image(
                                src="data:image/png;base64," + b64,
                                fit=ft.BoxFit.CONTAIN,
                                width=300,
                                border_radius=ft.border_radius.all(8),
                            ),
                            on_tap=lambda _e, img=ti: _open_image_viewer(page, filepath, img),
                        )
                    )

        if msg["message_text"]:
            bubble_items.append(
                ft.Text(msg["message_text"], color=text_color, size=Theme.SIZE_NORMAL, selectable=True),
            )

        time_row_items: list[ft.Control] = [
            ft.Text(_time_str(msg["timestamp"]), size=9, color=text_color if is_teacher else Theme.TEXT_MUTED),
        ]
        if is_admin:
            time_row_items.append(
                ft.IconButton(
                    icon=icons.DELETE_OUTLINE,
                    icon_size=14,
                    icon_color=text_color if is_teacher else Theme.TEXT_MUTED,
                    tooltip="Удалить",
                    on_click=lambda _e, mid=msg["message_id"]: _delete_message(mid),
                    style=ft.ButtonStyle(padding=ft.padding.all(0)),
                    width=24, height=24,
                )
            )
        bubble_items.append(ft.Row(time_row_items, spacing=4, alignment=ft.MainAxisAlignment.END))

        border_style = ft.border.all(1, Theme.PRIMARY if is_teacher else Theme.BORDER)

        return ft.Row(
            [
                ft.Container(
                    content=ft.Column(bubble_items, spacing=4, tight=True),
                    bgcolor=bubble_bg,
                    border=border_style,
                    border_radius=15,
                    padding=ft.padding.symmetric(horizontal=14, vertical=10),
                    width=420,
                ),
            ],
            alignment=align,
        )

    def _delete_message(mid: int) -> None:
        try:
            mgr.delete_message(mid)
            _load_messages()
            _load_chats()
        except Exception as exc:
            show_snackbar(page, f"Ошибка удаления: {exc}", bgcolor=Theme.DANGER)

    def _send_message(_e: Any = None) -> None:
        sid = selected["student_id"]
        if not sid:
            show_snackbar(page, "Выберите чат", bgcolor=Theme.WARNING)
            return
        text = (input_tf.value or "").strip()
        task_imgs = selected_images.copy() if selected_images else None
        if not text and not task_imgs:
            return
        try:
            mgr.send_message(
                student_id=sid,
                sender_type="teacher",
                message_text=text,
                sender_id=None,
                task_images=task_imgs,
            )
            input_tf.value = ""
            selected_images.clear()
            attachment_preview.visible = False
            _load_messages()
            _load_chats()
        except Exception as exc:
            show_snackbar(page, f"Ошибка отправки: {exc}", bgcolor=Theme.DANGER)

    def _on_attach(_e: Any = None) -> None:
        sid = selected["student_id"]
        if not sid:
            show_snackbar(page, "Сначала выберите чат", bgcolor=Theme.WARNING)
            return
        _open_image_selector(page, filepath, sid, _on_image_selected)

    def _on_image_selected(rel_path: str) -> None:
        if rel_path not in selected_images:
            selected_images.append(rel_path)
        _update_attachment_preview()

    def _update_attachment_preview() -> None:
        if not selected_images:
            attachment_preview.visible = False
            page.update()
            return
        items: list[ft.Control] = []
        for img_path in selected_images:
            thumb_b64 = _image_to_b64(filepath, img_path, max_w=120)
            row_items: list[ft.Control] = []
            if thumb_b64:
                row_items.append(
                    ft.Image(src="data:image/png;base64," + thumb_b64, width=60, height=45, fit=ft.BoxFit.CONTAIN),
                )
            row_items.append(ft.Text(os.path.basename(img_path), size=Theme.SIZE_SMALL, color=Theme.TEXT_PRIMARY, expand=True))
            row_items.append(ft.IconButton(
                icon=icons.CLOSE, icon_size=14, icon_color=Theme.DANGER,
                on_click=lambda _e, p=img_path: _remove_attachment(p), width=24, height=24,
            ))
            items.append(
                ft.Container(
                    content=ft.Row(row_items, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    border=ft.border.all(1, Theme.BORDER),
                    border_radius=8,
                    padding=4,
                )
            )
        attachment_preview.content = ft.Row(items, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, scroll=ft.ScrollMode.AUTO)
        attachment_preview.visible = True
        page.update()

    def _remove_attachment(img_path: str | None = None) -> None:
        if img_path:
            selected_images.remove(img_path)
        else:
            selected_images.clear()
        _update_attachment_preview()

    def _new_chat(_e: Any = None) -> None:
        _open_student_picker(page, db_path, cache, _on_student_picked)

    def _on_student_picked(sid: int) -> None:
        _open_chat(sid)

    async def _auto_refresh() -> None:
        while auto_refresh_running["active"]:
            await asyncio.sleep(5)
            try:
                if not auto_refresh_running["active"]:
                    break
                old_ids = set(loaded_ids)
                sid = selected["student_id"]
                if sid:
                    msgs = mgr.get_messages(sid)
                    new_msgs = [m for m in msgs if m["message_id"] not in old_ids]
                    if new_msgs:
                        for m in new_msgs:
                            messages_col.controls.append(_message_bubble(m, is_admin=True))
                            loaded_ids.add(m["message_id"])
                student_ids = mgr.get_all_student_ids_with_messages()
                total_unread = 0
                changed = len(student_ids) != len(all_chats)
                for old_chat in all_chats:
                    s = mgr.get_chat_summary(old_chat["student_id"])
                    if s["unread_count"] != old_chat.get("unread_count", 0):
                        changed = True
                    total_unread += s["unread_count"]
                _update_badge(total_unread)
                if changed:
                    _load_chats()
                page.update()
            except Exception:
                pass

    # Start auto-refresh
    _load_chats()
    page.run_task(_auto_refresh)

    # ---- Layout ----
    left_panel = ft.Container(
        width=320,
        bgcolor=Theme.BG_HOVER,
        content=ft.Column([
            ft.Container(
                content=ft.Row([
                    ft.Text("Переписка", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                    unread_badge,
                    ft.Container(expand=True),
                    ft.IconButton(
                        icon=icons.REFRESH, icon_size=20, icon_color=Theme.TEXT_SECONDARY,
                        tooltip="Обновить", on_click=lambda _e: _load_chats(),
                    ),
                    ft.IconButton(
                        icon=icons.ADD, icon_size=20, icon_color=Theme.SUCCESS,
                        tooltip="Новый чат", on_click=_new_chat,
                    ),
                ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                padding=ft.padding.symmetric(horizontal=12, vertical=8),
                bgcolor=Theme.BG_PANEL,
            ),
            ft.Container(
                content=ft.Column([search_tf, class_dd], spacing=8),
                padding=ft.padding.symmetric(horizontal=10, vertical=8),
            ),
            chat_list_col,
        ], spacing=0, expand=True),
    )

    right_panel = ft.Container(
        expand=True,
        content=ft.Column([
            ft.Container(
                content=ft.Row([
                    chat_title,
                    ft.Container(expand=True),
                    ft.IconButton(
                        icon=icons.REFRESH, icon_size=20, icon_color=Theme.TEXT_ON_PRIMARY,
                        tooltip="Обновить чат", on_click=lambda _e: _load_messages(),
                    ),
                ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                bgcolor=Theme.PRIMARY,
                padding=ft.padding.symmetric(horizontal=16, vertical=10),
            ),
            messages_col,
            attachment_preview,
            ft.Container(
                content=ft.Row([
                    ft.FilledTonalButton(
                        content=ft.Text("📎 Прикрепить"),
                        on_click=_on_attach,
                        style=ft.ButtonStyle(
                            shape=ft.RoundedRectangleBorder(radius=10),
                        ),
                    ),
                    input_tf,
                    ft.FilledButton(
                        content=ft.Text("Отправить", color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600),
                        on_click=_send_message,
                        style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, shape=ft.RoundedRectangleBorder(radius=10)),
                    ),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                padding=ft.padding.symmetric(horizontal=12, vertical=8),
                bgcolor=Theme.BG_PANEL,
            ),
        ], spacing=0, expand=True),
    )

    return ft.Container(
        content=ft.Row([left_panel, ft.VerticalDivider(width=1, color=Theme.BORDER), right_panel], spacing=0, expand=True),
        expand=True,
        bgcolor=Theme.BG_PANEL,
    )
