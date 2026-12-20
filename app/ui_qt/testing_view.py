from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QDateEdit, QMessageBox
)

from app import _state
from app.core import eggs as egg_registry, pending_sessions
from app.core import test_history_repo
from app.core.action_log import log_action
from app.core.db_pool import open_read_connection
from app.core.error_log import log_ui_error
from app.core.offline_exchange import import_test_from_file, PACKAGE_EXTENSION
from app.core.student_profile_repo import load_quick_stats
from app.core.utils import Utils
from app.testing.adaptive_variant import build_adaptive_variant
from app.ui_qt import new_year as ui_new_year
from app.ui_qt.eggs_ui import EggToast
from app.ui_qt.design.widgets import (
    Card,
    build_header,
    filter_label,
    make_button,
    page_background,
)
from app.ui_qt.help.links import help_button
from app.ui_qt.stats.common import combo_style
from app.ui_qt.student.selector import StudentSelector
from app.ui_qt.theme import Theme
from app.ui_qt.testing.common import ask_yes_no as _ask_yes_no
from app.ui_qt.testing.prep_worker import TestPrepWorker


class DbBusyError(RuntimeError):
    """База занята другой копией программы или недоступна для чтения."""


def _answered_count(saved: dict) -> int:
    """Сколько заданий в сохранённой попытке имеют непустой ответ.

    Черновик без единого ответа продолжать незачем: ученик увидел задания
    и закрыл окно, ничего не вписав.
    """
    answers = saved.get("answers")
    if not isinstance(answers, (list, tuple)):
        return 0
    return sum(1 for answer in answers if str(answer or "").strip())


def _decode_skills(raw) -> dict:
    """Навыки ученика из JSON-колонки ``students.skills``."""
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return {}


class TestingView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._test_window = None
        self._prep_worker: TestPrepWorker | None = None
        self._preparing = False
        #: Кэш счётчика «тесты · навыки»: один SELECT на ученика, а не на
        #: каждое переключение полноты выбора.
        self._stats_cache: dict[int, dict] = {}
        self._build_ui()
        self._build_santa()

    def _build_ui(self):
        page_background(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        header = build_header(
            "Тестирование",
            "Выберите ученика и дату — программа подберёт адаптивный вариант",
            "fa5s.play-circle",
        )
        header.layout().addWidget(
            help_button(
                "testing",
                "Справка: как запустить тест",
                parent=self,
            )
        )
        outer.addWidget(header)
        outer.addStretch(1)

        center = QHBoxLayout()
        center.setContentsMargins(0, 0, 0, 0)
        center.addStretch(1)

        card = Card(margins=(24, 20, 24, 20), spacing=16)
        card.setMinimumWidth(460)
        card.setMaximumWidth(640)
        #: К верхнему правому углу этой карточки «сядет» Дед Мороз.
        self._card = card

        title = QLabel("Данные ученика")
        title.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        card.body.addWidget(title)

        self.selector = StudentSelector()
        self.class_combo = self.selector.class_combo
        self.surname_combo = self.selector.surname_combo
        self.name_combo = self.selector.name_combo
        self.patronymic_combo = self.selector.patronymic_combo
        self.selector.changed.connect(self._check_ready)
        card.body.addWidget(self.selector)

        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.setSpacing(12)
        date_row.addWidget(filter_label("Дата теста"))
        self.date_edit = QDateEdit()
        self.date_edit.setDate(datetime.now())
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.date_edit.setMinimumWidth(140)
        self.date_edit.setStyleSheet(combo_style())
        date_row.addWidget(self.date_edit)
        date_row.addStretch()
        card.body.addLayout(date_row)

        hint = QLabel("* — ученик сдаёт ОГЭ")
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        card.body.addWidget(hint)

        #: Компактный счётчик прогресса выбранного ученика: тесты и доля
        #: освоенных микронавыков. Скрыт, пока выбор неполный.
        self.student_stats_label = QLabel("")
        self.student_stats_label.setWordWrap(True)
        self.student_stats_label.setVisible(False)
        self.student_stats_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.PRIMARY};"
            "background: transparent; font-weight: 600;"
        )
        card.body.addWidget(self.student_stats_label)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 0)
        buttons.setSpacing(10)
        self.back_btn = make_button("На главную", "ghost", "fa5s.arrow-left")
        self.back_btn.clicked.connect(self._go_home)
        buttons.addWidget(self.back_btn)
        buttons.addStretch()
        self.start_btn = make_button(
            "Приступить к тесту",
            "primary",
            "fa5s.play",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.start_btn.setMinimumWidth(200)
        self.start_btn.setEnabled(False)
        self.start_btn.clicked.connect(self._on_start)
        buttons.addWidget(self.start_btn)

        self.import_test_btn = make_button(
            "Импортировать тест от учителя",
            "secondary",
            "fa5s.file-import",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.import_test_btn.setMinimumWidth(200)
        self.import_test_btn.clicked.connect(self._on_import_test)
        buttons.addWidget(self.import_test_btn)
        card.body.addLayout(buttons)

        center.addWidget(card)
        center.addStretch(1)
        outer.addLayout(center)
        outer.addStretch(1)

        self._load_classes()

    # ----------------------------------------------- новогоднее украшение
    def _build_santa(self) -> None:
        """Дед Мороз на верхнем углу карточки ученика (можно отключить)."""
        self._santa = ui_new_year.CornerSantaOverlay(
            self,
            enabled=ui_new_year.load_santa(getattr(_state, "filepath", "")),
            anchor=getattr(self, "_card", None),
            egg_enabled=egg_registry.load_enabled(_state.filepath, "santa"),
        )
        self._santa.egg_found.connect(self._on_santa_egg)
        self._santa.place()
        self._santa.set_ready(self.selector.is_complete())
        # Раскладка страницы готова не сразу: ставим фигуру ещё раз, когда
        # карточка получила настоящие координаты.
        QTimer.singleShot(0, self._sync_santa)
        try:
            from app.ui_qt.bridge import app_bridge

            app_bridge.effects_changed.connect(self._reload_santa)
        except Exception:  # noqa: BLE001 — украшение не важнее запуска
            pass

    def _sync_santa(self) -> None:
        overlay = getattr(self, "_santa", None)
        if overlay is not None:
            overlay.place()

    def _reload_santa(self) -> None:
        """Администратор переключил режим — применяем без перезапуска."""
        overlay = getattr(self, "_santa", None)
        if overlay is None:
            return
        overlay.set_enabled(
            ui_new_year.load_santa(getattr(_state, "filepath", ""))
        )
        overlay.set_egg_enabled(
            egg_registry.load_enabled(_state.filepath, "santa")
        )

    def _on_santa_egg(self) -> None:
        """Пасхалка: щелчок по Деду Морозу в углу страницы."""
        student = self.selector.current_student()
        try:
            student_id = int((student or {}).get("id") or 0)
        except (TypeError, ValueError):
            student_id = 0
        egg = egg_registry.EGG_BY_KEY.get("santa")
        if student_id <= 0 or egg is None:
            return
        if egg_registry.mark_found(_state.filepath, student_id, "santa"):
            toast = getattr(self, "_egg_toast", None)
            if toast is None:
                toast = EggToast(self)
                self._egg_toast = toast
            toast.show_message(
                f"Пасхалка найдена: «{egg.title}»",
                "Достижение уже в кабинете «Мой прогресс».",
            )

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_santa()
        toast = getattr(self, "_egg_toast", None)
        if toast is not None and toast.isVisible():
            toast.reposition()
            toast.raise_()
        # Раскладка могла ещё не пересчитать карточку — повторим после неё.
        QTimer.singleShot(0, self._sync_santa)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_santa()
        QTimer.singleShot(0, self._sync_santa)
        self.selector.refresh_recent()
        # После теста или тренировки цифры могли измениться: счётчик
        # перечитываем при возврате на страницу.
        self._stats_cache.clear()
        self._refresh_student_stats()

    def _load_classes(self):
        # Селектор только что прочитал учеников в конструкторе: повторное
        # чтение при построении экрана — лишний запрос по сетевой папке.
        self.selector.reload(force=False)
        self._check_ready()

    def _check_ready(self):
        ready = self.selector.is_complete()
        self.start_btn.setEnabled(not self._preparing and ready)
        overlay = getattr(self, "_santa", None)
        if overlay is not None:
            overlay.set_ready(ready)
        self._refresh_student_stats()

    def _refresh_student_stats(self) -> None:
        """Показывает «Тестов: N · Навыки: X%» для выбранного ученика.

        Чтение лёгкое и кэшируется: счётчик не должен грузить сетевую базу
        при каждом изменении любого поля выбора.
        """
        label = getattr(self, "student_stats_label", None)
        if label is None:
            return
        student = self.selector.current_student() if self.selector.is_complete() else None
        if student is None:
            label.setVisible(False)
            return
        try:
            student_id = int(student.get("id") or 0)
        except (TypeError, ValueError):
            student_id = 0
        if student_id <= 0:
            label.setVisible(False)
            return

        stats = self._stats_cache.get(student_id)
        if stats is None:
            stats = load_quick_stats(student_id, _state.filepath)
            self._stats_cache[student_id] = stats
        label.setText(
            f"Тестов: {int(stats.get('tests', 0))} · "
            f"Навыки: {int(stats.get('skills_percent', 0))}%"
        )
        label.setToolTip(
            "Освоено микронавыков: "
            f"{int(stats.get('skills_mastered', 0))} из "
            f"{int(stats.get('skills_total', 0))}"
        )
        label.setVisible(True)

    def _set_preparing(self, preparing: bool) -> None:
        self._preparing = bool(preparing)
        self.start_btn.setText(
            "Подготовка…" if self._preparing else "Приступить к тесту"
        )
        self.selector.setEnabled(not self._preparing)
        self.date_edit.setEnabled(not self._preparing)
        self.import_test_btn.setEnabled(not self._preparing)
        self._check_ready()

    def _cancel_preparation(self) -> None:
        # Не запускаем второй подбор поверх ещё выполняющегося первого:
        # отменяем только применение результата, а кнопку вернём после
        # фактического завершения worker. Иначе уход со страницы и повторный
        # клик удвоили бы SQL/SMB-нагрузку.
        worker = self._prep_worker
        if worker is not None:
            worker.cancel()

    def select_student(self, student: dict | None) -> bool:
        """Подставляет ученика (например, из кабинета). Тест сам не запускает."""
        selected = self.selector.select_student(student)
        self._check_ready()
        return selected

    def current_student(self) -> dict | None:
        return self.selector.current_student()

    def _on_start(self):
        if self._preparing:
            return
        cn, sn, fn, pt = self.selector.current_fio()
        student = self.selector.current_student()
        if student is None:
            QMessageBox.warning(
                self,
                "Выберите ученика",
                "Проверьте класс и ФИО: такого ученика нет в базе.",
            )
            return
        from app.core.recent_students import remember_student

        remember_student(student)
        self.selector.refresh_recent()
        date_str = self.date_edit.date().toString("yyyy-MM-dd")

        _state.pending_test_data = None
        worker = TestPrepWorker(
            lambda current: self._prepare_in_worker(
                current, cn, sn, fn, pt, date_str
            )
        )
        self._prep_worker = worker
        worker.completed.connect(
            self._on_prep_completed, Qt.ConnectionType.QueuedConnection
        )
        worker.draftRequested.connect(
            self._on_draft_requested, Qt.ConnectionType.QueuedConnection
        )
        worker.draftProblem.connect(
            self._on_draft_problem, Qt.ConnectionType.QueuedConnection
        )
        self._set_preparing(True)
        try:
            worker.start()
        except Exception as ex:
            self._prep_worker = None
            self._set_preparing(False)
            QMessageBox.critical(
                self, "Не удалось начать тест", f"Ошибка запуска подготовки:\n{ex}"
            )

    def _prepare_in_worker(
        self, worker: TestPrepWorker, cn, sn, fn, pt, date_str: str
    ) -> dict | None:
        # Порядок и число обращений совпадают с прежним синхронным запуском:
        # один снимок used_ids, одна проверка черновика, один подбор варианта.
        used_ids = self._used_variant_ids()
        if worker.cancelled:
            return None
        variant_number = self._generate_variant_number(used_ids)
        if worker.cancelled:
            return None
        student_key = f"{cn}_{sn}_{fn}_{pt}"
        try:
            utils = _state.utils or Utils(_state.filepath)
            saved = self._resume_state(student_key, used_ids=used_ids)
            if worker.cancelled:
                return None
            if saved:
                answered_count = _answered_count(saved)
                if answered_count == 0:
                    if not worker.cancelled:
                        pending_sessions.delete_session_anywhere(
                            _state.filepath, student_key
                        )
                else:
                    resume = worker.ask_draft(saved, answered_count)
                    if worker.cancelled:
                        # Отмена во время вопроса — не выбор «начать заново»:
                        # черновик и автосейв должны остаться на месте.
                        return None
                    if resume:
                        utils.filelog(
                            f"Возобновлён отложенный тест: {sn} {fn} ({cn}), "
                            f"вариант №{saved['variant']}"
                        )
                        resumed = {
                            "student": [
                                cn,
                                sn,
                                fn,
                                pt,
                                str(saved["variant"]),
                                str(saved["date"]),
                            ],
                            "images": list(saved["images"]),
                        }
                        # Личный вариант учителя: сохраняем его метаданные,
                        # иначе после «Продолжить» результат стал бы обычным
                        # тестом — без письма учителю и без отметки о сдаче.
                        for key in ("teacher_test_id", "teacher_test_title"):
                            value = str(saved.get(key) or "")
                            if value:
                                resumed[key] = value
                        return resumed
                    pending_sessions.delete_session_anywhere(
                        _state.filepath, student_key
                    )
        except Exception as ex:
            worker.report_draft_problem(ex)
        if worker.cancelled:
            return None
        return self._build_test_data(
            cn, sn, fn, pt, variant_number, date_str, used_ids=used_ids
        )

    def _on_draft_requested(
        self, worker: TestPrepWorker, saved: dict, answered_count: int
    ) -> None:
        if worker is not self._prep_worker or worker.cancelled:
            worker.answer_draft(False)
            return
        try:
            resume = _ask_yes_no(
                self,
                "Найден черновик",
                f"Продолжить с теми же заданиями ({answered_count} отвечено) / "
                "Начать заново (новый набор)?",
                yes_text="Продолжить с теми же заданиями",
                no_text="Начать заново (новый набор)",
            )
        except Exception as ex:
            worker.report_draft_problem(ex)
            resume = False
        worker.answer_draft(resume)

    def _on_draft_problem(self, worker: TestPrepWorker, error: Exception) -> None:
        if worker is not self._prep_worker:
            return
        message = log_ui_error(
            "Не удалось проверить черновик ученика", error, show=False
        )
        self._notify_problem(message)

    def _on_prep_completed(self, worker: TestPrepWorker, result: dict) -> None:
        if worker is not self._prep_worker:
            return
        self._prep_worker = None
        self._set_preparing(False)
        if worker.cancelled:
            return
        error = result.get("error")
        if isinstance(error, DbBusyError):
            QMessageBox.warning(
                self,
                "База занята",
                "Не удалось подготовить тест: база сейчас занята другой копией "
                f"программы или недоступна.\n\n{error}\n\n"
                "Подождите несколько секунд и нажмите кнопку ещё раз. "
                "Если не помогает — «Админка → Здоровье базы» → "
                "«Проверить блокировку».",
            )
            return
        if error is not None:
            QMessageBox.critical(
                self, "Не удалось начать тест", f"Ошибка подготовки теста:\n{error}"
            )
            return
        _state.pending_test_data = result.get("data")
        self._open_prepared_test(_state.pending_test_data)

    def _open_prepared_test(self, data: dict | None) -> None:
        # Словарь уже подготовлен worker, поэтому проверяем фактическое число
        # подобранных заданий, а не только наличие словаря.
        data = data or {}
        images = list(data.get("images") or [])
        task_count = 0
        profile = getattr(_state, "subject_profile", None)
        if profile is not None:
            task_count = int(getattr(profile, "task_count", 0) or 0)
        if not images or (task_count and len(images) < task_count):
            _state.pending_test_data = None
            QMessageBox.warning(
                self,
                "Не удалось подобрать задания",
                "Не удалось подобрать задания для варианта: найдено "
                f"{len(images)} из {task_count or len(images)}. Проверьте, что "
                "ученик есть в базе и для его уровня доступны задания, а папки "
                "с заданиями на месте.",
            )
            return

        from app.ui_qt.testing.test_window import TestWindow

        try:
            window = TestWindow()
        except ValueError as ex:
            _state.pending_test_data = None
            QMessageBox.warning(
                self,
                "Не удалось подобрать задания",
                "Не удалось подобрать задания для варианта. Проверьте, что "
                f"задания на месте и база доступна.\n\n{ex}",
            )
            return
        except Exception as ex:  # noqa: BLE001 — показываем ученику причину
            _state.pending_test_data = None
            QMessageBox.critical(
                self, "Не удалось начать тест", f"Ошибка запуска теста:\n{ex}"
            )
            return

        self._test_window = window
        window.closed.connect(lambda: self._on_test_closed(window))
        self._show_test_window(window)

    def _show_test_window(self, window):
        """Открывает тест внутри главного окна, если это возможно."""
        main = self.window()
        embed = getattr(main, "embed_test_window", None)
        if main is not None and main is not self and callable(embed):
            embed(window)
            return
        if main is not None and main is not self:
            main.hide()
        window.showMaximized()
        window.raise_()
        window.activateWindow()

    def _on_test_closed(self, window):
        if self._test_window is window:
            self._test_window = None
        main = self.window()
        release = getattr(main, "release_test_window", None)
        if main is not None and callable(release):
            release(window)
            return
        if main is not None:
            main.showMaximized()
            try:
                main.chart_panel.refresh()
            except Exception as exc:
                log_ui_error("Не удалось обновить графики после теста", exc)
        self._go_home()

    def _on_import_test(self) -> None:
        """Импортирует .oge-файл с тестом от учителя и запускает его."""
        from PySide6.QtWidgets import QFileDialog
        from app.ui_qt.testing.test_window import TestWindow

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл теста от учителя",
            "",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        try:
            pending = import_test_from_file(path, _state.filepath)
            _state.pending_test_data = pending
            window = TestWindow(pending)
            self._test_window = window
            window.closed.connect(lambda: self._on_test_closed(window))
            self._show_test_window(window)
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка импорта", str(ex))

    def _generate_variant_number(self, used_ids=None):
        db_path = os.path.join(_state.filepath, "database.db")
        if used_ids is None:
            try:
                used_ids = test_history_repo.used_variant_ids(db_path)
            except sqlite3.Error as exc:
                raise DbBusyError(str(exc)) from exc
        while True:
            new_number = random.randint(1000000, 9999999)
            if new_number not in used_ids:
                return new_number

    def _used_variant_ids(self) -> set:
        """Занятые номера вариантов одним чтением на весь запуск теста."""
        db_path = os.path.join(_state.filepath, "database.db")
        try:
            return test_history_repo.used_variant_ids(db_path)
        except sqlite3.Error as exc:
            raise DbBusyError(str(exc)) from exc

    def _notify_problem(self, text: str) -> None:
        """Немодальное сообщение о нефатальном сбое.

        Учитель уже нажал «Приступить»: модальное окно сбивало бы запуск,
        поэтому уведомление уходит во всплывашку главного окна, а при её
        отсутствии — в обычное предупреждение.
        """
        main = self.window()
        toast = getattr(main, "show_toast", None)
        if callable(toast):
            try:
                toast(text, 8000)
                return
            except Exception:  # noqa: BLE001 — всплывашка не критична
                pass
        QMessageBox.warning(self, "Предупреждение", text)

    def _resume_state(self, student_key: str, *, used_ids=None) -> dict | None:
        """Самая свежая копия черновика: локальный автосейв или общая папка.

        Автосохранение пишет на диск этого компьютера, а общая папка получает
        файл только при «Отложить» и при сдаче. Поэтому если локальная копия
        новее — продолжаем с неё: в сетевом файле ответы на несколько минут
        старее.
        """
        shared = pending_sessions.load_session(_state.filepath, student_key)
        try:
            shared_at = pending_sessions.session_saved_at(
                _state.filepath, student_key
            )
        except Exception:
            shared_at = 0.0
        try:
            local_at = pending_sessions.autosave_saved_at(student_key)
        except Exception:
            local_at = 0.0

        if local_at and (not shared or local_at > shared_at):
            local = pending_sessions.load_autosave(student_key)
            if local:
                state = local
            else:
                state = shared
        else:
            state = shared
        if state and self._variant_submitted(state.get("variant"), used_ids=used_ids):
            # Работу уже сдали (возможно, с другого компьютера): локальный
            # автосейв не должен воскрешать закрытый вариант.
            pending_sessions.delete_session_anywhere(
                _state.filepath, student_key
            )
            return None
        return state

    def _variant_submitted(self, variant, *, used_ids=None) -> bool:
        """True, если вариант уже есть в журнале результатов."""
        try:
            variant_id = int(str(variant).strip())
        except (TypeError, ValueError):
            return False
        # Снимок занятых номеров сделан в том же обработчике нажатия, что и
        # проверка черновика: свежее чтение всей таблицы ничего не добавит.
        if used_ids is not None:
            return variant_id in used_ids
        db_path = os.path.join(_state.filepath, "database.db")
        try:
            return test_history_repo.is_variant_used(db_path, variant_id)
        except Exception:  # noqa: BLE001 — база занята, черновик не трогаем
            return False

    def _build_test_data(
        self, cn, sn, fn, pt, variant_number, date_str, *, used_ids=None
    ) -> dict | None:
        """Подбор варианта без обращений к виджетам и ``pending_test_data``."""
        db_path = os.path.join(_state.filepath, "database.db")
        data = None

        # Одно соединение только для чтения на весь подбор варианта: раньше
        # ученик, его навыки, задания и навыки заданий читались отдельными
        # подключениями (каждое — открытие файла базы по сети). Короткий
        # таймаут нужен, чтобы занятая база не морозила окно на минуту.
        try:
            connection = open_read_connection(db_path)
        except sqlite3.Error as exc:
            raise DbBusyError(str(exc)) from exc

        try:
            uch_level, student_id, skills_raw = self._find_uch_record(
                (cn, sn, fn, pt), connection=connection
            )

            student_skills = _decode_skills(skills_raw)

            if uch_level is not None:
                # Антиповтор: задания из последних трёх попыток ученика
                # исключаются из подбора (мягко, с откатом).
                recent = frozenset()
                if student_id is not None:
                    try:
                        recent = test_history_repo.recent_task_filenames(
                            db_path, student_id, connection=connection
                        )
                    except sqlite3.Error:
                        recent = frozenset()
                selected_images = build_adaptive_variant(
                    base_path=_state.filepath,
                    level=uch_level,
                    student_skills=student_skills,
                    db_path=db_path,
                    task_count=_state.subject_profile.task_count
                    if getattr(_state, "subject_profile", None)
                    else None,
                    connection=connection,
                    recent=recent,
                )
                data = {
                    "student": [cn, sn, fn, pt, str(variant_number), date_str],
                    "images": selected_images,
                }
                fio = " ".join(part for part in (sn, fn, pt) if part).strip()
                log_action(
                    f"Формирую вариант №{variant_number} для ученика {fio} "
                    f"({cn}), заданий: {len(selected_images)}"
                )
                profile = getattr(_state, "subject_profile", None)
                expected = int(getattr(profile, "task_count", 0) or 0)
                if expected and len(selected_images) < expected:
                    # Оценку и предупреждение ученику считает вызывающий код:
                    # здесь только фиксируем, что вариант собрался короче.
                    log_action(
                        f"Вариант №{variant_number} собран не полностью: "
                        f"{len(selected_images)} из {expected} заданий"
                    )
        except sqlite3.Error as exc:
            raise DbBusyError(str(exc)) from exc
        finally:
            connection.close()
        return data

    def _find_uch_record(self, uch_info, db_path=None, *, connection=None):
        """Уровень, id и JSON навыков ученика одной строкой.

        ``skills`` берётся здесь же: второй SELECT по тому же ``id`` ради
        одного и того же поля — лишнее обращение к сетевой базе.
        """
        own_connection = connection is None
        if own_connection:
            if not db_path or not os.path.exists(db_path):
                return None, None, None
            from app.core.db_pool import open_read_connection

            conn = open_read_connection(db_path, timeout=5)
        else:
            conn = connection
        try:
            row = conn.execute(
                "SELECT level, id, skills FROM students "
                "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                "AND COALESCE(och, '') = ? LIMIT 1",
                uch_info,
            ).fetchone()
            return row if row else (None, None, None)
        finally:
            if own_connection:
                conn.close()

    def _load_students(self):
        current_class = self.class_combo.combo.currentText().strip()
        self.selector.reload()
        if current_class:
            self.class_combo.combo.setCurrentText(current_class)
        self.surname_combo.combo.setCurrentIndex(0)
        self.name_combo.combo.setCurrentIndex(0)
        self.patronymic_combo.combo.setCurrentIndex(0)
        self._check_ready()

    def hideEvent(self, event) -> None:  # noqa: N802
        # Уход со страницы отменяет применение результата: тест не должен
        # неожиданно открыться поверх другого раздела после фоновой подготовки.
        self._cancel_preparation()
        super().hideEvent(event)

    def _go_home(self):
        parent_w = self.window()
        if parent_w and hasattr(parent_w, 'stacked'):
            parent_w.stacked.setCurrentWidget(parent_w.chart_panel)
