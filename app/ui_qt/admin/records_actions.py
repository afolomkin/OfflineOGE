"""Операции изменения, сохранения и обмена раздела «Записи»."""

from __future__ import annotations

import colorsys
import json
import os
from datetime import datetime

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor, QShortcut, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QTableView,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from PIL import Image

from app import _state
from app.core import anti_cheat, drafts_repo
from app.core import computer_names
from app.core import db_retry, db_write
from app.core import test_history_repo
from app.core.action_log import log_action
from app.core.db_pool import SCREEN_TIMEOUT, get_connection, read_connection
from app.core.messaging import MessageManager
from app.core.offline_exchange import (
    PACKAGE_EXTENSION,
    export_test_to_file,
    import_result_from_file,
)
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_answer_map
from app.ui_qt.common import (
    ScaledImageLabel,
    ask_yes_no,
    pil_to_pixmap,
)
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.widgets import (
    Card,
    apply_card,
    apply_table_style,
    filter_label,
    fit_table_columns,
    make_button,
    make_table,
    remove_window_close_button,
)
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    db_path,
    empty_state,
    page_background,
)
from app.ui_qt.theme import Theme



from app.ui_qt.admin.records_model import (
    CascadeDialog,
    FIELD_DESCRIPTIONS,
    PAGE_SIZE,
    TABLE_HEADERS,
    _DARK_ROW_TINT,
    _ROW_BLOCKED,
    _ROW_NORMAL,
    _ROW_PROBLEM,
    _RecordsModel,
    _cached_computer_names,
    _computer_background,
    _record_label,
    _record_student,
    _row_background,
    metric_chip,
)


class _RecordsActionsMixin:
    """Миксин действий и сохранения для :class:`RecordsPage`."""

    def toggle_block(self) -> None:
        if self.current_record_index == -1:
            return
        record = self.records[self.current_record_index]
        label = _record_label(record)
        if record[0].startswith("#"):
            record[0] = record[0].lstrip("#")
            self._pending_actions.append(f"Запись разблокирована: {label}")
            QMessageBox.information(self, "Инфо", "Запись разблокирована")
        else:
            record[0] = "#" + record[0]
            self._pending_actions.append(f"Запись заблокирована: {label}")
            QMessageBox.information(
                self, "Инфо", "Запись заблокирована (не учитывается в статистике)"
            )
        self.edited = True
        self.save_btn.setEnabled(True)
        self._session_cache.clear()
        record_id = self._plain_id(record)
        if record_id is not None:
            self._edited[record_id] = record
        self.update_display()
        self._reselect_current_record()

    def delete_record(self) -> None:
        if self.current_record_index == -1:
            return
        record = self.records[self.current_record_index]
        label = _record_label(record)
        # Удаление строки журнала одним кликом слишком легко нажать случайно.
        if not ask_yes_no(
            self,
            "Удалить запись",
            f"Удалить запись {label}?\n\n"
            "Действие применится после сохранения.",
            yes_text="Удалить",
        ):
            return
        record_id = self._plain_id(record)
        if record_id is not None:
            self._deleted_ids.add(record_id)
            self._edited.pop(record_id, None)
        del self.records[self.current_record_index]
        if self.current_record_index < len(self._record_finished):
            del self._record_finished[self.current_record_index]
        self.edited = True
        self.current_record_index = -1
        self.save_btn.setEnabled(True)
        self.delete_btn.setEnabled(False)
        self.block_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.export_test_btn.setEnabled(False)
        self._clear_details()
        # Остаёмся на текущей странице: пересчитываем только её.
        self._total_filtered = max(0, self._total_filtered - 1)
        self._render_page()
        self._pending_actions.append(f"Удалена запись: {label}")
        # Удаление можно отменить, даже если страница опустела: «Отмена»
        # должна быть доступна, пока есть несохранённые изменения.
        self.cancel_btn.setEnabled(self._has_unsaved_changes())

    def export_test_for_student(self) -> None:
        """Экспортирует выбранную запись в .oge-файл для передачи ученику."""
        if self.current_record_index == -1:
            return
        info = self._build_session_info(self.records[self.current_record_index])
        # Логические пути вида "3/3_1.jpg": в пакет нельзя писать абсолютные
        # пути, у ученика каталог данных другой.
        images = [
            f"{task_num}/{os.path.basename(str(t.get('image_path') or t.get('image') or ''))}"
            for task_num, t in (info.get("tasks") or {}).items()
            if (t.get("image_path") or t.get("image"))
        ]
        student = [
            info.get("klass", ""),
            info.get("student_name", "").split(" ")[0] if info.get("student_name") else "",
            info.get("student_name", "").split(" ")[1] if len(info.get("student_name", "").split(" ")) > 1 else "",
            info.get("student_name", "").split(" ")[2] if len(info.get("student_name", "").split(" ")) > 2 else "",
        ]
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить тест для ученика",
            f"тест_{info.get('variant_num', 'variant')}.oge",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        if not path.endswith(PACKAGE_EXTENSION):
            path += PACKAGE_EXTENSION
        try:
            export_test_to_file(
                self.filepath,
                student,
                str(info.get("variant_num", "")),
                info.get("test_date", ""),
                images,
                path,
            )
            log_action(
                f"Экспортирован тест ученика {info.get('student_name', '—')} "
                f"({info.get('klass', '—')}), вариант №{info.get('variant_num', '')}"
            )
            QMessageBox.information(
                self, "Готово", f"Тест сохранён в файл:\n{path}"
            )
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка экспорта", str(ex))

    def import_result_from_student(self) -> None:
        """Импортирует .oge-файл с результатом от ученика в общую базу."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл результата ученика",
            "",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        try:
            result = import_result_from_file(path, self.filepath)
            if result.get("already_imported"):
                # Пакет уже загружали раньше: вторую запись не создаём,
                # иначе в журнале появится дубль с тем же вариантом.
                QMessageBox.information(
                    self,
                    "Уже импортировано",
                    f"Ученик: {result['student_fio']}\n"
                    f"Вариант: {result['variant']}\n\n"
                    "Этот результат уже есть в журнале — вторая запись "
                    "не создана.",
                )
                self._select_imported_record(result.get("test_id"))
                return
            log_action(
                f"Импортирован результат ученика {result['student_fio']}, "
                f"вариант №{result['variant']}: {result['total_score']} "
                f"из {result['total_tasks']}, оценка {result['grade']}"
            )
            QMessageBox.information(
                self,
                "Результат импортирован",
                f"Ученик: {result['student_fio']}\n"
                f"Вариант: {result['variant']}\n"
                f"Оценка: {result['grade']}\n"
                f"Балл: {result['total_score']} из {result['total_tasks']}",
            )
            self._select_imported_record(result.get("test_id"))
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка импорта", str(ex))

    def _select_imported_record(self, test_id) -> None:
        """Перечитывает записи из БД и выделяет только что импортированную.

        После импорта нужен именно ``refresh()`` — новая строка должна
        появиться из БД, а не искаться среди уже загруженной страницы.
        """
        self.refresh()
        if test_id is None:
            return
        target = str(test_id)
        index = next(
            (
                i
                for i, record in enumerate(self.records)
                if str(record[0]).lstrip("#") == target
            ),
            -1,
        )
        if index < 0:
            # Свежая запись не должна теряться за активными фильтрами.
            self.search_entry.clear()
            self.class_filter.setCurrentText("Все")
            self.year_filter.setCurrentText("Все")
            self.problem_check.setChecked(False)
            self.refresh()
            index = next(
                (
                    i
                    for i, record in enumerate(self.records)
                    if str(record[0]).lstrip("#") == target
                ),
                -1,
            )
        if index < 0:
            return
        self.current_record_index = index
        self._render_page()

    def cancel_changes(self) -> None:
        """Настоящая отмена: правки, блокировки и удаления уходят из памяти.

        Раньше сбрасывались только кнопки, а ``record[0]``, ``_edited``,
        ``_deleted_ids`` и ``_pending_actions`` оставались — и при следующем
        сохранении отменённое всё равно применялось.
        """
        self._edited.clear()
        self._deleted_ids.clear()
        self._pending_actions.clear()
        self.edited = False
        self._session_cache.clear()
        self._reset_edited_marker()
        self.save_btn.setEnabled(False)
        # Строки возвращаем из БД: в self.records не должно остаться ни
        # правок, ни вырезанных записей.
        self._reload_page()
        self._reselect_current_record()

    def _collect_field_changes(self) -> list[dict]:
        """Синхронизирует поля заданий в запись и возвращает правки баллов.

        Решение владельца (2026-10-24): правки файлов/ответов/баллов/времени
        (поля 8–48) сохраняются с каскадом; ФИО/класс/дата и прочие
        служебные поля не применяются — они живут в таблице students
        (student_id ищется по ФИО, правка оторвала бы запись от ученика).
        """
        if self.current_record_index == -1:
            return []
        record = self.records[self.current_record_index]
        if not self.field_entries:
            self._recalculate_single_row(record)
            return []
        record_id = self._plain_id(record)
        # «Старое» значение берём из БД: сам record мог быть перезаписан
        # правкой ещё при вводе (_capture_current_edit), и по нему каскад
        # уже не отличить.
        base = self._db_records.get(record_id) if record_id is not None else None
        if base is None:
            base = record
        changes_for_cascade = []
        for idx in range(27, 37):
            old_score = base[idx] if idx < len(base) else "0"
            new_score = self.field_entries[idx].text()
            if old_score != new_score:
                changes_for_cascade.append(
                    {
                        "task_idx": idx,
                        "task_num": idx - 26,
                        "image": self.field_entries[idx - 20].text(),
                        "answer": self.field_entries[idx - 10].text(),
                        "new_score": new_score,
                    }
                )
        self._write_task_fields(record)
        changes_for_cascade.extend(self._sync_extra_fields(record))
        self._recalculate_single_row(record)
        return changes_for_cascade

    def _collect_records_to_save(self) -> list[list[str]] | None:
        """Полный набор записей для ``save_legacy_lines``.

        На руках лишь текущая страница, а ``save_legacy_lines`` удаляет
        строки, которых нет в наборе: остальную историю читаем из БД и
        накладываем несохранённые правки по id варианта. Если полный набор
        прочитать не удалось — возвращаем ``None``: сохранять суженный набор
        нельзя, иначе остальная история будет стёрта.
        """
        by_id: dict[int, list[str]] = {}
        try:
            for fields, _finished in test_history_repo.iter_editor_rows(
                self.db_path, include_blocked=True
            ):
                record = [field.strip() for field in fields]
                record_id = self._plain_id(record)
                if record_id is not None:
                    by_id[record_id] = record
        except Exception:
            return None
        # Сначала правки с уже покинутых страниц, затем записи текущей
        # страницы (они свежее и могли быть изменены только что).
        for record_id, record in self._edited.items():
            by_id[record_id] = record
        for record in self.records:
            record_id = self._plain_id(record)
            if record_id is not None:
                by_id[record_id] = record
        for record_id in self._deleted_ids:
            by_id.pop(record_id, None)
        return list(by_id.values())

    def save_to_file(self) -> None:
        if not self.records and not self._edited and not self._deleted_ids:
            return
        current = (
            self.records[self.current_record_index]
            if 0 <= self.current_record_index < len(self.records)
            else None
        )
        label = _record_label(current) if current is not None else ""
        was_edited = self.edited
        changes_for_cascade = self._collect_field_changes()
        records = self._collect_records_to_save()
        if records is None:
            # Полный набор не прочитан: сохранение сузилось бы до текущей
            # страницы и стёрло бы остальную историю. Правки оставляем в памяти.
            QMessageBox.critical(
                self,
                "Ошибка",
                "Не удалось прочитать всю историю записей — сохранение "
                "отменено, изменения остались в памяти.",
            )
            return

        if changes_for_cascade:
            affected = []
            for r in records:
                if r is current:
                    continue
                student_changes = []
                for c in changes_for_cascade:
                    if c.get("extra"):
                        extra = self._extra_tasks_from_record(r)
                        slot = extra.get(str(c["task_num"]))
                        if not isinstance(slot, dict):
                            continue
                        r_image = str(slot.get("image") or slot.get("image_path") or "")
                        r_answer = str(slot.get("answer") or "")
                        if r_image != c["image"] or r_answer != c["answer"]:
                            continue
                        try:
                            old_score = str(
                                int(slot.get("is_solved", slot.get("score", 0)) or 0)
                            )
                        except (TypeError, ValueError):
                            old_score = "0"
                        if old_score != c["new_score"]:
                            student_changes.append(
                                {
                                    "extra": True,
                                    "task_num": c["task_num"],
                                    "val": c["new_score"],
                                    "num": c["task_num"],
                                    "old": old_score,
                                }
                            )
                        continue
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
                                "old": r[c["task_idx"]],
                            }
                        )
                if student_changes:
                    affected.append(
                        {
                            "record": r,
                            "name": f"{r[4] if len(r) > 4 else ''} {r[5] if len(r) > 5 else ''}",
                            "class": r[3] if len(r) > 3 else "",
                            "date": r[2] if len(r) > 2 else "",
                            "changes": student_changes,
                        }
                    )
            if affected:
                dialog = CascadeDialog(affected, self)
                if dialog.exec() == QDialog.Accepted:
                    for data in affected:
                        for change in data["changes"]:
                            if change.get("extra"):
                                self._set_extra_score(
                                    data["record"], change["task_num"], change["val"]
                                )
                            else:
                                data["record"][change["idx"]] = change["val"]
                        self._recalculate_single_row(data["record"])
                    self._pending_actions.append(
                        f"Каскадно обновлены баллы: {len(affected)} записей"
                    )
                    QMessageBox.information(
                        self, "Каскад", f"Обновлено записей: {len(affected)}"
                    )

        try:
            # Сохранение переписывает записи по одной, и на школьной шаре
            # commit такого объёма ждёт сервер десятки секунд. В фоне окно
            # остаётся живым, а если база занята — придёт имя держателя.
            ok, result = run_db_write(
                self,
                "Сохранение записей в базу…",
                lambda: test_history_repo.save_legacy_lines(self.db_path, records),
                base_path=self.filepath,
                title="Сохранение записей",
            )
            if not ok:
                QMessageBox.critical(
                    self,
                    "Ошибка",
                    "Не удалось сохранить записи: "
                    + db_write.explain(result, self.filepath),
                )
                return
            try:
                drafts_repo.cleanup_orphan_drafts(self.filepath)
            except Exception:
                pass
            self.edited = False
            self.save_btn.setEnabled(False)
            self._reset_edited_marker()
            self._session_cache.clear()
            self._edited.clear()
            self._deleted_ids.clear()
            if changes_for_cascade and label:
                self._pending_actions.append(
                    f"Изменена запись: {label}; "
                    f"изменено заданий: {len(changes_for_cascade)}"
                )
            elif was_edited and label:
                self._pending_actions.append(f"Изменена запись: {label}")
            for action in self._pending_actions:
                log_action(action)
            self._pending_actions.clear()
            QMessageBox.information(self, "Сохранение", "Записи успешно сохранены")
            # Сохранение не должно сбрасывать список на первую страницу.
            self._reload_page()
            self._reselect_current_record()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Ошибка",
                "Не удалось сохранить записи: " + db_write.explain(exc, self.filepath),
            )

    def _reselect_current_record(self) -> None:
        index = self.current_record_index
        if index is None or index < 0 or index >= len(self.records):
            return
        row = self._records_model.row_for_record(index)
        if row < 0:
            return
        self.table.selectRow(row)
        self.table.scrollTo(self._records_model.index(row, 0))

    def _recalculate_averages(self) -> None:
        try:
            if _state.utils is None:
                from app.core.utils import Utils
                utils = Utils(_state.filepath)
            else:
                utils = _state.utils
            utils.refresh_student_progress()
            log_action("Пересчитаны средние баллы и уровни всех учеников")
        except Exception as exc:
            self._show_notification(f"Ошибка: {exc}", is_error=True)
            return
        self._show_notification("Средний балл и уровни учеников пересчитаны")

    def _show_notification(self, msg: str, is_error: bool = False) -> None:
        self.notif_label.setText(msg)
        self.notif_label.setStyleSheet(
            f"border-radius: 8px; padding: 8px; font-weight: bold; font-size: 12px;"
            f" color: white; background-color: {Theme.DANGER if is_error else Theme.SUCCESS};"
        )
        self.notif_label.show()
        self._notif_timer.start()

    # ------------------------------------------------- отправка изображения
    def _send_current_image_to_student(self) -> None:
        if self.current_record_index == -1 or not self._current_image_path:
            return
        record = self.records[self.current_record_index]
        if len(record) < 7:
            return
        class_name = record[3].strip()
        lname = record[4].strip()
        fname = record[5].strip()
        och = record[6].strip()

        student_id = None
        try:
            # Поиск ученика для отправки картинки: короткий экранный таймаут.
            with read_connection(self.db_path, timeout=SCREEN_TIMEOUT) as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT id FROM students WHERE COALESCE(klass, '') = ? AND lname = ?"
                    " AND fname = ? AND COALESCE(och, '') = ? LIMIT 1",
                    (class_name, lname, fname, och),
                )
                row = cur.fetchone()
            if row:
                student_id = int(row[0])
        except Exception as exc:
            print(f"Ошибка поиска student_id: {exc}")

        if student_id is None:
            QMessageBox.warning(
                self, "Отправка", "Ученик не найден в базе. Проверьте класс и ФИО."
            )
            return

        try:
            relative_path = os.path.relpath(self._current_image_path, self.filepath).replace("\\", "/")
        except ValueError:
            relative_path = (
                f"{self._current_task_number}/{os.path.basename(self._current_image_path)}"
            )

        try:
            msg_manager = MessageManager(self.db_path)
            msg_manager.send_message(
                student_id=student_id,
                sender_type="teacher",
                message_text=f"Задание {self._current_task_number}",
                task_image=relative_path,
            )
            msg_manager.send_message(
                student_id=student_id,
                sender_type="teacher",
                message_text=(
                    f"Здравствуй, {fname}. Перерешай это задание и отправь мне "
                    "письмо с новым ответом."
                ),
                task_image=None,
            )
            self._show_notification(f"Изображение отправлено: {lname} {fname}")
        except Exception as exc:
            print(f"Ошибка отправки изображения: {exc}")
            self._show_notification(f"Ошибка отправки: {exc}", is_error=True)

    # ------------------------------------------------------------- hotkeys
    def _hotkey_save(self) -> None:
        if self.save_btn.isEnabled():
            self.save_to_file()

    def _hotkey_search(self) -> None:
        self.search_entry.setFocus()
        self.search_entry.selectAll()

    def _has_unsaved_changes(self) -> bool:
        return bool(
            self.edited
            or self._edited
            or self._deleted_ids
            or self._pending_actions
        )

    def _hotkey_refresh(self) -> None:
        # F5 не должен молча терять несохранённое: спрашиваем и только потом
        # грузим заново (загрузка сбрасывает всё состояние, включая пометки).
        if self._has_unsaved_changes() and not ask_yes_no(
            self,
            "Обновить",
            "Есть несохранённые изменения.\n\n"
            "Обновить и отменить их?",
            yes_text="Обновить",
        ):
            return
        self._load_records()
