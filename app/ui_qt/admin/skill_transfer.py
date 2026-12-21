"""Раздел «Перенос навыков» панели администратора.

Наглядный разведочный анализ по истории тестов за выбранный учебный год:
- восстановление траектории микронавыков по ``test_history``;
- кросс-секционные корреляции между навыками (сырые и частичные) и
  совместная встречаемость навыков в заданиях;
- продольная проверка пар без общих заданий (линейная вероятностная модель
  с фиксированными эффектами ученика и задания, кластерные ошибки, BH FDR).

Раздел только читает базу. Расчёт долгий, поэтому выполняется в фоне;
результаты кэшируются в памяти на время сеанса. Отчёт можно сохранить в
папку (те же файлы, что делает ``tools/research_skill_transfer.py``).
"""

from __future__ import annotations

import html
import math
import os
import threading
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QImage, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.stats.data import skill_transfer as transfer_data
from app.ui_qt.admin.skill_transfer_explain import build_teacher_report
from app.ui_qt.design.charts import (
    ChartCard,
    make_figure,
    polish_axes,
    show_empty,
)
from app.ui_qt.design.flow import FlowLayout
from app.ui_qt.design.widgets import (
    Card,
    build_filter_card,
    build_header,
    filter_label,
    make_button,
    page_background,
    summary_chip,
)
from app.ui_qt.stats.common import (
    combo_style,
    db_path,
    stats_table,
)
from app.ui_qt.stats.single_flight import SingleFlightLoader
from app.ui_qt.theme import Theme


# ---------------------------------------------------------------------------
# Кэш результатов в памяти (на время сеанса)
# ---------------------------------------------------------------------------

_RESULT_CACHE: dict[tuple, dict] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_LIMIT = 3


def _db_signature(db_file: str) -> tuple[int, int]:
    try:
        stat = os.stat(db_file)
        return (int(stat.st_mtime_ns), int(stat.st_size))
    except OSError:
        return (0, 0)


def _cache_key(db_file: str, year: str, params: tuple) -> tuple:
    return (
        os.path.normcase(os.path.abspath(db_file)),
        *_db_signature(db_file),
        year,
        params,
    )


def _get_cached(key: tuple) -> dict | None:
    with _CACHE_LOCK:
        return _RESULT_CACHE.get(key)


def _put_cached(key: tuple, result: dict) -> None:
    with _CACHE_LOCK:
        _RESULT_CACHE[key] = result
        while len(_RESULT_CACHE) > _CACHE_LIMIT:
            oldest = next(iter(_RESULT_CACHE))
            _RESULT_CACHE.pop(oldest, None)


def _drop_cached(key: tuple) -> None:
    with _CACHE_LOCK:
        _RESULT_CACHE.pop(key, None)


# ---------------------------------------------------------------------------
# Форматирование
# ---------------------------------------------------------------------------


def _fmt(value, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    text = f"{number:+.{digits}f}" if signed else f"{number:.{digits}f}"
    return text.replace(".", ",").replace("-", "−")


def _fmt_prob(value) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    if number < 0.001:
        return "<0,001"
    return f"{number:.3f}".replace(".", ",")


def _short(text: str, limit: int = 34) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


def _search_style() -> str:
    return (
        f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
        f" border: 1px solid {Theme.BORDER}; border-radius: 8px;"
        f" padding: 4px 12px; font-size: 13px; color: {Theme.TEXT_PRIMARY}; }}"
        f" QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
    )


def _r_color(value) -> str:
    if value is None:
        return Theme.TEXT_TERTIARY
    try:
        number = float(value)
    except (TypeError, ValueError):
        return Theme.TEXT_TERTIARY
    if number >= 0.5:
        return Theme.PRIMARY
    if number <= -0.5:
        return Theme.DANGER
    return Theme.TEXT_PRIMARY


def _pair_status(row: dict) -> tuple[str, str]:
    if row["cooc_tasks"] == 0:
        return "кандидат", Theme.PRIMARY
    if row["cooc_overlap"] >= 0.8:
        return "механич.", Theme.WARNING
    return "общие задания", Theme.TEXT_SECONDARY


def _alpha_decimal(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


# ---------------------------------------------------------------------------
# Текстовый вывод для вкладки «Обзор»
# ---------------------------------------------------------------------------


def _conclusion_html(result: dict) -> str:
    data = result["data"]
    cross = result["cross"]
    stats = cross["stats"]
    reconstruction = result["reconstruction"]
    longitudinal = result["longitudinal"]
    year = html.escape(str(result["year"]))
    tests = sum(data.tests_count.values())
    attempts = sum(data.attempts_total.values())
    solved = sum(data.solved_total.values())
    solved_share = solved / attempts if attempts else 0.0
    mechanical = sum(
        1 for row in cross["pair_rows"] if row["cooc_overlap"] >= 0.8
    )
    valid = [row for row in longitudinal if row.get("p_a") is not None]
    nominal = [row for row in valid if row["p_a"] < 0.05]
    fdr = [
        row
        for row in valid
        if row.get("q_a") is not None and row["q_a"] < 0.10
    ]
    lines: list[str] = []

    lines.append(
        "<p style='margin:0 0 3px 0;'>• "
        f"<b>Данные {year}:</b> тестов — {tests}, активных учеников — "
        f"{stats['active_students']}, навыков в анализе — "
        f"{stats['included_skills']}, пар навыков — {stats['pairs']} "
        f"(из них без общих заданий — {stats['novel_pairs']}). "
        f"Доля решённых заданий — {_alpha_decimal(solved_share * 100, 1)}%; "
        f"доля ненулевых значений навыков на потолке 1,0 — "
        f"{_alpha_decimal((stats.get('ceiling_share') or 0) * 100, 1)}%."
        "</p>"
    )
    if reconstruction.get("compared_students"):
        lines.append(
            "<p style='margin:0 0 3px 0;'>• "
            f"<b>Сверка навыков:</b> восстановление по истории совпало с "
            f"сохранёнными значениями точно в "
            f"{_alpha_decimal((reconstruction.get('exact_share') or 0) * 100, 1)}% "
            f"случаев, в пределах 0,05 — в "
            f"{_alpha_decimal((reconstruction.get('close_share') or 0) * 100, 1)}%."
            "</p>"
        )
    lines.append(
        "<p style='margin:0 0 3px 0;'>• "
        f"<b>Корреляции:</b> сырые r в среднем "
        f"{_fmt(stats.get('raw_mean'), 2, True)}, после поправки на общую "
        f"долю решённых — {_fmt(stats.get('partial_mean'), 2, True)}. "
        f"Пар с совместностью ≥80% (механическая связь через общие задания): "
        f"{mechanical}. Корреляция доли решённых со <i>students.avg</i> — "
        f"{_fmt(stats.get('rate_avg_corr'), 2, True)}."
        "</p>"
    )
    expected_false = 0.05 * len(valid)
    lines.append(
        "<p style='margin:0 0 3px 0;'>• "
        f"<b>Продольная проверка:</b> оценено направлений — {len(valid)} "
        f"из {len(longitudinal)}; номинально p&lt;0,05 — {len(nominal)}; "
        f"после BH FDR q&lt;0,10 — {len(fdr)}. "
        f"При {len(valid)} проверках около {_alpha_decimal(expected_false, 1)} "
        "ложных срабатываний на уровне p&lt;0,05 ожидаемы случайно."
        "</p>"
    )
    if nominal:
        best = min(nominal, key=lambda row: row["p_a"])
        beta = best.get("beta_a")
        beta_text = (
            f"{_fmt(beta * 100, 2, True)} п.п."
            if beta is not None
            else "—"
        )
        lines.append(
            "<p style='margin:0 0 3px 0;'>• "
            f"<b>Лучшее номинальное направление:</b> "
            f"{best['skill_a']} → {best['skill_b']} "
            f"({html.escape(_short(best['name_a'], 28))} → "
            f"{html.escape(_short(best['name_b'], 28))}): "
            f"β = {beta_text}, p = {_fmt_prob(best.get('p_a'))}, "
            f"q = {_fmt_prob(best.get('q_a'))}"
            + (
                " — после поправки на множественные сравнения не значимо."
                if (best.get("q_a") or 1.0) >= 0.10
                else "."
            )
            + "</p>"
        )
    else:
        lines.append(
            "<p style='margin:0 0 3px 0;'>• "
            "<b>Продольная проверка:</b> ни одно направление не достигло "
            "номинального p&lt;0,05 — уверенного переноса не видно."
            "</p>"
        )

    leader_pairs = sorted(
        result["candidates"],
        key=lambda row: abs(row.get("partial_r") or 0.0),
        reverse=True,
    )[:3]
    if leader_pairs:
        parts: list[str] = []
        by_direction = {
            (row["skill_a"], row["skill_b"]): row for row in longitudinal
        }
        for pair in leader_pairs:
            left, right = pair["skill_a"], pair["skill_b"]
            left_row = by_direction.get((left, right), {})
            right_row = by_direction.get((right, left), {})
            left_p = left_row.get("p_a")
            right_p = right_row.get("p_a")
            parts.append(
                f"{left} ↔ {right} "
                f"(p = {_fmt_prob(left_p)} / {_fmt_prob(right_p)}, "
                f"частичная r = {_fmt(pair.get('partial_r'), 2, True)})"
            )
        lines.append(
            "<p style='margin:0 0 3px 0;'>• "
            "<b>Лидеры кросс-секции в продольной модели:</b> "
            + html.escape("; ".join(parts))
            + ".</p>"
        )

    lines.append(
        "<p style='margin:4px 0 0 0; font-size:11px;"
        f" color:{Theme.TEXT_TERTIARY};'>"
        "Это разведочный анализ: <i>students.skills</i> — накопительный счётчик решённых "
        "заданий, поэтому общий рост, потолок 1,0 и совместные задания сами "
        "создают корреляции; продольные оценки зависят от адаптивного отбора "
        "заданий. p и q — ориентиры для отбора гипотез, а не доказательство "
        "причинного влияния.</p>"
    )
    return "".join(lines)


# ---------------------------------------------------------------------------
# Страница
# ---------------------------------------------------------------------------

PAIR_HEADERS = [
    "Навык A",
    "Навык B",
    "Типы",
    "Общих задач",
    "Совместность",
    "Сырая r",
    "Частичная r",
    "r по avg",
    "Статус",
]

LONG_HEADERS = [
    "Направление",
    "Типы",
    "Навыки",
    "n",
    "Учеников",
    "β, п.п.",
    "SE",
    "p",
    "q",
    "Статус",
]


class SkillTransferPage(QWidget):
    """Наглядный разведочный анализ переноса микронавыков."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.db_file = db_path()
        self._years: list[tuple[str, int]] = []
        self._result: dict | None = None
        self._loading = False
        self._force_nonce = 0
        self._progress_state: dict[str, str] = {"text": ""}
        self._loader = SingleFlightLoader(self)

        self._build_ui()

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(150)
        self._progress_timer.timeout.connect(self._poll_progress)

        self._pair_search_timer = QTimer(self)
        self._pair_search_timer.setSingleShot(True)
        self._pair_search_timer.setInterval(250)
        self._pair_search_timer.timeout.connect(self._fill_pair_table)

        self._long_search_timer = QTimer(self)
        self._long_search_timer.setSingleShot(True)
        self._long_search_timer.setInterval(250)
        self._long_search_timer.timeout.connect(self._fill_long_table)

        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.setInterval(1600)
        self._copy_timer.timeout.connect(self._reset_copy_button)

        self._load_years()
        if self._years:
            self._start_analysis(force=False)
        else:
            self._set_status("Нет данных test_history", error=True)
            self.conclusion_label.setText(
                "В базе нет записей test_history с учебным годом — "
                "раздел нечего считать."
            )
            self._set_explain_message(
                "В базе нет записей test_history с учебным годом — "
                "раздел нечего считать."
            )

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Перенос навыков",
            "Связи между микронавыками за учебный год: корреляции, общие "
            "задания и продольная проверка. База только читается.",
            "fa5s.project-diagram",
        )
        self.refresh_btn = make_button(
            "Пересчитать", "secondary", "fa5s.sync-alt"
        )
        self.refresh_btn.clicked.connect(self._recalculate)
        header.layout().addWidget(self.refresh_btn)
        self.export_btn = make_button(
            "Сохранить отчёт…", "secondary", "fa5s.file-export"
        )
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._export_report)
        header.layout().addWidget(self.export_btn)
        layout.addWidget(header)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Учебный год:"))
        self.year_combo = QComboBox()
        self.year_combo.setStyleSheet(combo_style())
        self.year_combo.setFixedHeight(34)
        self.year_combo.setMinimumWidth(190)
        self.year_combo.currentIndexChanged.connect(self._on_year_changed)
        filters.addWidget(self.year_combo)

        filters.addSpacing(10)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        filters.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedSize(110, 8)
        self.progress_bar.setVisible(False)
        filters.addWidget(self.progress_bar)

        filters.addSpacing(8)
        thresholds_hint = _hint(
            "Порог: ≥5 попыток, ≥20 учеников, 40 пар-кандидатов."
        )
        thresholds_hint.setWordWrap(False)
        filters.addWidget(thresholds_hint)
        layout.addWidget(filter_card)

        self.chips_widget = QWidget()
        self.chips_widget.setStyleSheet("background: transparent;")
        chips_flow = FlowLayout(h_spacing=8, v_spacing=8)
        chips_flow.setContentsMargins(0, 0, 0, 0)
        self.chips_widget.setLayout(chips_flow)
        policy = self.chips_widget.sizePolicy()
        policy.setHeightForWidth(True)
        self.chips_widget.setSizePolicy(policy)
        self._chips_flow = chips_flow

        self.chip_tests, self.chip_tests_val = summary_chip("Тестов", "—")
        self.chip_students, self.chip_students_val = summary_chip(
            "Учеников", "—"
        )
        self.chip_skills, self.chip_skills_val = summary_chip("Навыков", "—")
        self.chip_pairs, self.chip_pairs_val = summary_chip("Пар", "—")
        self.chip_novel, self.chip_novel_val = summary_chip(
            "Без общих", "—", Theme.INFO
        )
        self.chip_raw, self.chip_raw_val = summary_chip(
            "Сырые r", "—", Theme.PRIMARY
        )
        self.chip_partial, self.chip_partial_val = summary_chip(
            "Частичные r", "—", Theme.PRIMARY
        )
        self.chip_p, self.chip_p_val = summary_chip(
            "p < 0,05", "—", Theme.WARNING
        )
        self.chip_q, self.chip_q_val = summary_chip(
            "q < 0,10 (FDR)", "—", Theme.SUCCESS
        )
        for chip in (
            self.chip_tests,
            self.chip_students,
            self.chip_skills,
            self.chip_pairs,
            self.chip_novel,
            self.chip_raw,
            self.chip_partial,
            self.chip_p,
            self.chip_q,
        ):
            chips_flow.addWidget(chip)
        layout.addWidget(self.chips_widget)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_teacher_tab(), "Разбор для учителя")
        self.tabs.addTab(self._build_overview_tab(), "Обзор")
        self.tabs.addTab(self._build_cross_tab(), "Кросс-секция")
        self.tabs.addTab(self._build_longitudinal_tab(), "Продольная проверка")
        layout.addWidget(self.tabs, 1)

    def _build_teacher_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(_section_title("Что означают результаты"))
        controls.addStretch(1)
        self.copy_explain_btn = make_button(
            "Скопировать разбор", "secondary", "fa5s.copy"
        )
        self.copy_explain_btn.clicked.connect(self._copy_explanation)
        controls.addWidget(self.copy_explain_btn)
        layout.addLayout(controls)
        layout.addWidget(
            _hint(
                "Подробная расшифровка простым языком: что означают цифры, "
                "примеры из данных, выводы, графики и мини-словарь."
            )
        )

        card = Card(margins=(0, 0, 0, 0), spacing=0)
        self.explain_browser = QTextBrowser()
        self.explain_browser.setObjectName("teacherExplain")
        self.explain_browser.setOpenLinks(False)
        self.explain_browser.setFrameShape(QFrame.NoFrame)
        self.explain_browser.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        self.explain_browser.setStyleSheet(
            f"QTextBrowser#teacherExplain {{ background: transparent;"
            f" border: none; padding: 6px 16px; color: {Theme.TEXT_PRIMARY};"
            f" font-family: '{Theme.FONT_FAMILY}'; font-size: 13px; }}"
            "QTextBrowser#teacherExplain QScrollBar:vertical {"
            f" background: transparent; width: 8px; }}"
        )
        self.explain_browser.viewport().setStyleSheet(
            "background: transparent;"
        )
        card.body.addWidget(self.explain_browser)
        layout.addWidget(card, 1)
        self._set_explain_message("Идёт расчёт…")
        return widget

    def _set_explain_message(self, text: str) -> None:
        self.explain_browser.setHtml(
            f"<p style='margin:18px 4px; font-size:13px;"
            f" color:{Theme.TEXT_TERTIARY};'>{html.escape(text)}</p>"
        )

    def _copy_explanation(self) -> None:
        text = self.explain_browser.toPlainText().strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.copy_explain_btn.setText("Скопировано")
        self._copy_timer.start()

    def _reset_copy_button(self) -> None:
        if self.copy_explain_btn is not None:
            self.copy_explain_btn.setText("Скопировать разбор")

    def _render_explanation(self, result: dict) -> None:
        try:
            body, images = build_teacher_report(result, image_width=860)
        except Exception as exc:  # noqa: BLE001 — не ломаем остальную страницу
            self._set_explain_message(
                f"Не удалось построить подробный разбор: {exc}"
            )
            return
        document = self.explain_browser.document()
        document.clear()
        for name, png in images.items():
            image = QImage()
            if image.loadFromData(png, "PNG"):
                document.addResource(
                    QTextDocument.ImageResource, QUrl(name), image
                )
        self.explain_browser.setHtml(body)
        self.explain_browser.verticalScrollBar().setValue(0)

    def _init_chart(
        self,
        title: str,
        icon: str,
        *,
        height: int,
        empty_text: str = "Идёт расчёт…",
    ) -> tuple[ChartCard, object]:
        fig, canvas = make_figure(dpi=100)
        canvas.setFixedHeight(height)
        ax = fig.add_subplot(111)
        show_empty(ax, empty_text)
        fig.subplots_adjust(left=0.08, right=0.98, top=0.96, bottom=0.12)
        canvas.draw_idle()
        card = ChartCard(title, icon)
        card.addWidget(canvas)
        return card, canvas

    def _build_overview_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        self.conclusion_card = Card(margins=(16, 12, 16, 12), spacing=6)
        self.conclusion_card.body.addWidget(_section_title("Что показывают данные"))
        self.conclusion_label = QLabel("Идёт расчёт…")
        self.conclusion_label.setWordWrap(True)
        self.conclusion_label.setTextFormat(Qt.RichText)
        self.conclusion_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        self.conclusion_card.body.addWidget(self.conclusion_label)
        layout.addWidget(self.conclusion_card)

        self.scatter_card, self.scatter_canvas = self._init_chart(
            "Сырая и частичная корреляция",
            "fa5s.chart-scatter",
            height=290,
        )
        layout.addWidget(self.scatter_card)
        layout.addWidget(
            _hint(
                "Каждая точка — пара навыков: по горизонтали сырая r, по "
                "вертикали — частичная r (поправка на общую долю решённых). "
                "Пунктир — линия y = x: чем ниже точка, тем сильнее связь "
                "объясняется общим ростом."
            )
        )

        self.top_pairs_card, self.top_pairs_canvas = self._init_chart(
            "Топ-12 пар без общих заданий",
            "fa5s.layer-group",
            height=340,
        )
        layout.addWidget(self.top_pairs_card)
        layout.addWidget(
            _hint(
                "Пары-кандидаты без общих заданий в банке, отсортированные "
                "по |частичной r|; серые столбцы — сырая r, синие — "
                "частичная r."
            )
        )
        layout.addStretch(1)

        scroll.setWidget(content)
        return scroll

    def _build_cross_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(filter_label("Показать:"))
        self.pair_mode_combo = QComboBox()
        self.pair_mode_combo.setStyleSheet(combo_style())
        self.pair_mode_combo.setFixedHeight(34)
        self.pair_mode_combo.addItem("Все пары", "all")
        self.pair_mode_combo.addItem("Без общих заданий", "novel")
        self.pair_mode_combo.addItem("С общими заданиями", "shared")
        self.pair_mode_combo.currentIndexChanged.connect(
            lambda _i: self._fill_pair_table()
        )
        controls.addWidget(self.pair_mode_combo)

        controls.addWidget(filter_label("Сортировка:"))
        self.pair_sort_combo = QComboBox()
        self.pair_sort_combo.setStyleSheet(combo_style())
        self.pair_sort_combo.setFixedHeight(34)
        self.pair_sort_combo.addItem("|частичная r|", "partial")
        self.pair_sort_combo.addItem("|сырая r|", "raw")
        self.pair_sort_combo.addItem("совместность", "cooc")
        self.pair_sort_combo.currentIndexChanged.connect(
            lambda _i: self._fill_pair_table()
        )
        controls.addWidget(self.pair_sort_combo)

        self.pair_search = QLineEdit()
        self.pair_search.setPlaceholderText(
            "Поиск по номеру или названию навыка…"
        )
        self.pair_search.setClearButtonEnabled(True)
        self.pair_search.setFixedHeight(34)
        self.pair_search.setMinimumWidth(220)
        self.pair_search.setStyleSheet(_search_style())
        self.pair_search.textChanged.connect(
            lambda _t: self._pair_search_timer.start()
        )
        controls.addWidget(self.pair_search, 1)

        self.pair_count_label = QLabel("0")
        self.pair_count_label.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        controls.addWidget(self.pair_count_label)
        layout.addLayout(controls)

        layout.addWidget(
            _hint(
                "Совместность — доля заданий банка с навыком A, которые "
                "содержат и B (нормировка на меньшее множество заданий). "
                "Статус «кандидат» — у пары нет общих заданий; «механич.» — "
                "совместность ≥80%, связь возникает просто из общего задания."
            )
        )

        self.pair_table = stats_table(PAIR_HEADERS)
        self._setup_pair_columns()
        layout.addWidget(self.pair_table, 1)
        return widget

    def _setup_pair_columns(self) -> None:
        header = self.pair_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for column in range(2, len(PAIR_HEADERS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)

    def _build_longitudinal_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(filter_label("Показать:"))
        self.long_filter_combo = QComboBox()
        self.long_filter_combo.setStyleSheet(combo_style())
        self.long_filter_combo.setFixedHeight(34)
        self.long_filter_combo.addItem("Все направления", "all")
        self.long_filter_combo.addItem("Только оценённые", "valid")
        self.long_filter_combo.addItem("p < 0,05 (номинально)", "p05")
        self.long_filter_combo.addItem("q < 0,10 (FDR)", "q10")
        self.long_filter_combo.addItem(
            "Лидеры кросс-секции (топ-5 пар)", "leaders"
        )
        self.long_filter_combo.currentIndexChanged.connect(
            lambda _i: self._fill_long_table()
        )
        controls.addWidget(self.long_filter_combo)

        self.long_search = QLineEdit()
        self.long_search.setPlaceholderText(
            "Поиск по номеру или названию навыка…"
        )
        self.long_search.setClearButtonEnabled(True)
        self.long_search.setFixedHeight(34)
        self.long_search.setMinimumWidth(220)
        self.long_search.setStyleSheet(_search_style())
        self.long_search.textChanged.connect(
            lambda _t: self._long_search_timer.start()
        )
        controls.addWidget(self.long_search, 1)

        self.long_count_label = QLabel("0")
        self.long_count_label.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        controls.addWidget(self.long_count_label)
        layout.addLayout(controls)

        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background-color: {Theme.BG_BASE}; height: 6px; }}"
        )

        self.forest_card, self.forest_canvas = self._init_chart(
            "Продольная проверка: эффект A → B",
            "fa5s.project-diagram",
            height=330,
        )
        splitter.addWidget(self.forest_card)

        table_holder = QWidget()
        table_layout = QVBoxLayout(table_holder)
        table_layout.setContentsMargins(0, 4, 0, 0)
        table_layout.setSpacing(4)
        table_layout.addWidget(
            _hint(
                "Топ-15 направлений по p; β — прирост вероятности решить "
                "задание на B (в п.п., 95% ДИ) за одно ранее решённое "
                "задание на A без B. Оранжевый — p<0,05, зелёный — q<0,10, "
                "синий — остальные."
            )
        )
        table_layout.addWidget(
            _hint(
                "Модель: вероятность решить задание на B (без A) = "
                "фиксированные эффекты ученика и задания + β·(ранее решённые "
                "задания на A без B) + контроль попыток/решённых на A, B и "
                "всего; ошибки кластеризованы по ученику. β > 0 — больше "
                "сформированный A связан с более высоким шансом решить B."
            )
        )
        self.long_table = stats_table(LONG_HEADERS)
        self._setup_long_columns()
        table_layout.addWidget(self.long_table, 1)
        splitter.addWidget(table_holder)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([330, 280])
        layout.addWidget(splitter, 1)
        return widget

    def _setup_long_columns(self) -> None:
        header = self.long_table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        for column in (0, 1, 3, 4, 5, 6, 7, 8, 9):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)

    # -------------------------------------------------------------- данные
    def _load_years(self) -> None:
        try:
            self._years = transfer_data.available_years(self.db_file)
        except Exception as exc:  # noqa: BLE001 — ошибку покажет страница
            self._years = []
            self._set_status(f"Не удалось прочитать годы: {exc}", error=True)
        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        for year, tests in self._years:
            self.year_combo.addItem(f"{year} · тестов: {tests}", year)
        if self._years:
            best = max(
                range(len(self._years)), key=lambda i: self._years[i][1]
            )
            self.year_combo.setCurrentIndex(best)
        self.year_combo.blockSignals(False)

    def _current_year(self) -> str:
        value = self.year_combo.currentData()
        return str(value or "").strip()

    def _on_year_changed(self, _index: int) -> None:
        if not self._years:
            return
        self._start_analysis(force=False)

    def _recalculate(self) -> None:
        if not self._years:
            self._load_years()
            if not self._years:
                return
        self._force_nonce += 1
        self._start_analysis(force=True)

    def _params(self) -> tuple[int, int, int, int, int]:
        return (
            transfer_data.DEFAULT_MIN_ATTEMPTS,
            transfer_data.DEFAULT_MIN_STUDENTS,
            transfer_data.DEFAULT_MAX_PAIRS,
            transfer_data.DEFAULT_MIN_OBS,
            transfer_data.DEFAULT_MIN_MODEL_STUDENTS,
        )

    def _start_analysis(self, *, force: bool) -> None:
        year = self._current_year()
        if not year:
            return
        params = self._params()
        cache_key = _cache_key(self.db_file, year, params)
        if not force:
            cached = _get_cached(cache_key)
            if cached is not None:
                self._show_result(cached, from_cache=True)
                return

        if force:
            _drop_cached(cache_key)
        db_file = self.db_file
        progress_state = self._progress_state
        progress_state["text"] = "Загрузка истории тестов…"

        def loader() -> dict:
            _db_file = db_file
            _year = year
            _params = params
            _key = cache_key

            def progress(text: str) -> None:
                progress_state["text"] = str(text)

            cached_result = None if force else _get_cached(_key)
            if cached_result is not None:
                return cached_result
            result = transfer_data.run_analysis(
                _db_file,
                _year,
                min_attempts=_params[0],
                min_students=_params[1],
                max_pairs=_params[2],
                min_obs=_params[3],
                min_model_students=_params[4],
                progress=progress,
            )
            _put_cached(_key, result)
            return result

        self._loading = True
        self.tabs.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self._set_status("Загрузка истории тестов…")
        self._set_explain_message(f"Идёт расчёт за {year} год…")
        self._progress_timer.start()
        request_key = (year, self._force_nonce, force)
        self._loader.submit(
            request_key,
            loader,
            self._on_analysis_ready,
            self._on_analysis_failed,
        )

    def _poll_progress(self) -> None:
        if not self._loading:
            return
        text = self._progress_state.get("text") or "Идёт расчёт…"
        self._set_status(text)

    def _show_result(self, result: dict, *, from_cache: bool = False) -> None:
        self._loading = False
        self._progress_timer.stop()
        self.progress_bar.setVisible(False)
        self.refresh_btn.setEnabled(True)
        self.tabs.setEnabled(True)
        self._result = result
        self._render_result()
        suffix = " · из кэша" if from_cache else ""
        self._set_status(f"Готово · {result['year']}{suffix}")

    def _on_analysis_ready(self, result: object) -> None:
        if not isinstance(result, dict):
            self._on_analysis_failed(RuntimeError("Пустой результат расчёта"))
            return
        self._show_result(result, from_cache=False)

    def _on_analysis_failed(self, error: Exception) -> None:
        self._loading = False
        self._progress_timer.stop()
        self.progress_bar.setVisible(False)
        self.refresh_btn.setEnabled(True)
        self.tabs.setEnabled(True)
        self._set_status(f"Ошибка расчёта: {error}", error=True)
        self.conclusion_label.setText(
            "<p style='margin:0; color:"
            f"{Theme.DANGER};'><b>Не удалось выполнить расчёт:</b> "
            f"{html.escape(str(error))}</p>"
        )
        self._set_explain_message(
            f"Не удалось выполнить расчёт: {error}"
        )
        if self._result is not None:
            self.export_btn.setEnabled(True)

    def _set_status(self, text: str, *, error: bool = False) -> None:
        color = Theme.DANGER if error else Theme.TEXT_SECONDARY
        self.status_label.setStyleSheet(
            f"font-size: 12px; color: {color}; background: transparent;"
        )
        self.status_label.setText(text)

    # ---------------------------------------------------------- отрисовка
    def _render_result(self) -> None:
        result = self._result
        if result is None:
            return
        self._update_chips(result)
        self.conclusion_label.setText(_conclusion_html(result))
        self._render_scatter(result)
        self._render_top_pairs(result)
        self._render_forest(result)
        self._fill_pair_table()
        self._fill_long_table()
        self._render_explanation(result)
        self.export_btn.setEnabled(True)

    def _update_chips(self, result: dict) -> None:
        data = result["data"]
        cross = result["cross"]
        stats = cross["stats"]
        longitudinal = result["longitudinal"]
        valid = [row for row in longitudinal if row.get("p_a") is not None]
        nominal = [row for row in valid if row["p_a"] < 0.05]
        fdr = [
            row
            for row in valid
            if row.get("q_a") is not None and row["q_a"] < 0.10
        ]

        self.chip_tests_val.setText(str(sum(data.tests_count.values())))
        self.chip_students_val.setText(str(stats["active_students"]))
        self.chip_students.setToolTip(
            f"Учеников с тестами за год: {len(data.timeline)}; "
            f"активных (≥{self._params()[0]} попыток): "
            f"{stats['active_students']}"
        )
        self.chip_skills_val.setText(str(stats["included_skills"]))
        self.chip_skills.setToolTip(
            f"В справочнике навыков: {len(data.skills)}; "
            f"в анализ включено (≥{self._params()[1]} учеников с ненулевым "
            f"навыком): {stats['included_skills']}"
        )
        self.chip_pairs_val.setText(str(stats["pairs"]))
        self.chip_pairs.setToolTip(
            f"Всего пар включённых навыков: {stats['pairs']}"
        )
        self.chip_novel_val.setText(str(stats["novel_pairs"]))
        self.chip_novel.setToolTip(
            "Пары навыков, которые не встречаются вместе ни в одном задании"
        )
        self.chip_raw_val.setText(_fmt(stats.get("raw_mean"), 2, True))
        self.chip_raw.setToolTip(
            f"Среднее сырой r по всем парам; медиана — "
            f"{_fmt(stats.get('raw_median'), 2, True)}"
        )
        self.chip_partial_val.setText(_fmt(stats.get("partial_mean"), 2, True))
        self.chip_partial.setToolTip(
            f"Среднее частичной r (поправка на общую долю решённых); "
            f"медиана — {_fmt(stats.get('partial_median'), 2, True)}"
        )
        self.chip_p_val.setText(str(len(nominal)))
        self.chip_p.setToolTip(
            f"Направлений с номинальным p<0,05: {len(nominal)} из "
            f"{len(valid)} оценённых"
        )
        self.chip_q_val.setText(str(len(fdr)))
        self.chip_q.setToolTip(
            f"Направлений с q<0,10 после поправки Benjamini–Hochberg: "
            f"{len(fdr)} из {len(valid)}"
        )

    def _draw_empty(self, canvas, text: str) -> None:
        fig = canvas.figure
        fig.clear()
        ax = fig.add_subplot(111)
        show_empty(ax, text)
        fig.subplots_adjust(left=0.08, right=0.98, top=0.96, bottom=0.12)
        canvas.draw_idle()

    def _render_scatter(self, result: dict) -> None:
        rows = [
            row
            for row in result["cross"]["pair_rows"]
            if row.get("partial_r") is not None
        ]
        if not rows:
            self._draw_empty(self.scatter_canvas, "Нет пар для графика")
            return
        raw = np.array([float(row["raw_r"]) for row in rows], dtype=float)
        partial = np.array(
            [float(row["partial_r"]) for row in rows], dtype=float
        )
        shared = np.array(
            [row["cooc_tasks"] > 0 for row in rows], dtype=bool
        )
        novel = ~shared

        fig = self.scatter_canvas.figure
        fig.clear()
        ax = fig.add_subplot(111)
        ax.plot(
            [-1.05, 1.05],
            [-1.05, 1.05],
            color=Theme.TEXT_MUTED,
            linestyle="--",
            linewidth=1.0,
            label="y = x",
            zorder=1,
        )
        ax.axhline(0, color=Theme.DIVIDER, linewidth=0.8, zorder=1)
        ax.axvline(0, color=Theme.DIVIDER, linewidth=0.8, zorder=1)
        if np.any(shared):
            ax.scatter(
                raw[shared],
                partial[shared],
                s=14,
                color=Theme.TEXT_MUTED,
                alpha=0.45,
                edgecolors="none",
                label=f"есть общие задания ({int(shared.sum())})",
                zorder=2,
            )
        if np.any(novel):
            ax.scatter(
                raw[novel],
                partial[novel],
                s=16,
                color=Theme.PRIMARY,
                alpha=0.55,
                edgecolors="none",
                label=f"без общих заданий ({int(novel.sum())})",
                zorder=3,
            )
        ax.set_xlim(-1.05, 1.05)
        ax.set_ylim(-1.05, 1.05)
        ax.set_xlabel("Сырая корреляция r")
        ax.set_ylabel("Частичная r (поправка на долю решённых)")
        polish_axes(ax, grid_axis="both", labelsize=8)
        legend = ax.legend(
            loc="upper left",
            frameon=False,
            fontsize=8,
            handletextpad=0.4,
        )
        for text in legend.get_texts():
            text.set_color(Theme.TEXT_SECONDARY)
        fig.subplots_adjust(left=0.10, right=0.98, top=0.97, bottom=0.18)
        self.scatter_canvas.draw_idle()

    def _render_top_pairs(self, result: dict) -> None:
        rows = [
            row
            for row in result["candidates"]
            if row.get("partial_r") is not None
        ]
        rows = sorted(
            rows, key=lambda row: abs(row["partial_r"]), reverse=True
        )[:12]
        if not rows:
            self._draw_empty(self.top_pairs_canvas, "Нет пар-кандидатов")
            return
        labels = [
            f"{row['skill_a']}–{row['skill_b']}: "
            f"{_short(row['name_a'], 18)} ↔ {_short(row['name_b'], 18)}"
            for row in rows
        ]
        raw = np.array([float(row["raw_r"]) for row in rows], dtype=float)
        partial = np.array(
            [float(row["partial_r"]) for row in rows], dtype=float
        )
        y = np.arange(len(rows), dtype=float)
        height = 0.36

        fig = self.top_pairs_canvas.figure
        fig.clear()
        ax = fig.add_subplot(111)
        ax.barh(
            y - height / 2,
            raw,
            height=height,
            color=Theme.TEXT_MUTED,
            alpha=0.8,
            label="сырая r",
            zorder=2,
        )
        ax.barh(
            y + height / 2,
            partial,
            height=height,
            color=Theme.PRIMARY,
            alpha=0.9,
            label="частичная r",
            zorder=2,
        )
        low = min(0.0, float(min(raw.min(), partial.min())))
        high = max(0.0, float(max(raw.max(), partial.max())))
        span = max(high - low, 0.2)
        ax.set_xlim(low - 0.12 * span, high + 0.18 * span)
        ax.axvline(0, color=Theme.TEXT_MUTED, linewidth=0.8, zorder=1)
        for index, value in enumerate(partial):
            offset = 0.015 * span
            ax.text(
                value + (offset if value >= 0 else -offset),
                y[index] + height / 2,
                _fmt(value, 2, True),
                va="center",
                ha="left" if value >= 0 else "right",
                fontsize=7,
                color=Theme.TEXT_SECONDARY,
            )
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel("r")
        polish_axes(ax, grid_axis="x", labelsize=8)
        fig.subplots_adjust(left=0.39, right=0.98, top=0.97, bottom=0.15)
        self.top_pairs_canvas.draw_idle()

    def _render_forest(self, result: dict) -> None:
        rows = [
            row
            for row in result["longitudinal"]
            if row.get("p_a") is not None and row.get("beta_a") is not None
        ]
        rows = sorted(rows, key=lambda row: row["p_a"])[:15]
        if not rows:
            self._draw_empty(
                self.forest_canvas, "Нет оценённых продольных моделей"
            )
            return
        labels = [
            f"{row['skill_a']}→{row['skill_b']}: "
            f"{_short(row['name_a'], 17)} → {_short(row['name_b'], 17)}"
            for row in rows
        ]
        beta = np.array(
            [float(row["beta_a"]) * 100.0 for row in rows], dtype=float
        )
        se = np.array(
            [float(row.get("se_a") or 0.0) * 100.0 for row in rows],
            dtype=float,
        )
        colors = []
        for row in rows:
            q = row.get("q_a")
            p = row.get("p_a")
            if q is not None and q < 0.10:
                colors.append(Theme.SUCCESS)
            elif p is not None and p < 0.05:
                colors.append(Theme.WARNING)
            else:
                colors.append(Theme.PRIMARY)
        y = np.arange(len(rows), dtype=float)

        fig = self.forest_canvas.figure
        fig.clear()
        ax = fig.add_subplot(111)
        ax.axvline(0, color=Theme.TEXT_MUTED, linestyle="--", linewidth=1.0)
        ax.errorbar(
            beta,
            y,
            xerr=1.96 * se,
            fmt="none",
            ecolor=Theme.TEXT_MUTED,
            elinewidth=1.3,
            capsize=2.5,
            zorder=2,
        )
        ax.scatter(
            beta,
            y,
            c=colors,
            s=28,
            edgecolors=Theme.BG_PANEL,
            linewidths=0.5,
            zorder=3,
        )
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel("β, п.п. за одно решённое задание A (95% ДИ)")
        polish_axes(ax, grid_axis="x", labelsize=8)
        fig.subplots_adjust(left=0.44, right=0.98, top=0.97, bottom=0.20)
        self.forest_canvas.draw_idle()

    # ------------------------------------------------------------- таблицы
    def _fill_pair_table(self) -> None:
        result = self._result
        if result is None:
            return
        rows = list(result["cross"]["pair_rows"])
        total = len(rows)
        mode = self.pair_mode_combo.currentData()
        if mode == "novel":
            rows = [row for row in rows if row["cooc_tasks"] == 0]
        elif mode == "shared":
            rows = [row for row in rows if row["cooc_tasks"] > 0]

        tokens = [
            token
            for token in self.pair_search.text().lower().replace("–", " ").split()
            if token
        ]
        if tokens:

            def matches(row: dict) -> bool:
                haystack = (
                    f"{row['skill_a']} {row['skill_b']} "
                    f"{row['name_a']} {row['name_b']} "
                    f"t{row['type_a']} t{row['type_b']}"
                ).lower()
                return all(token in haystack for token in tokens)

            rows = [row for row in rows if matches(row)]

        sort_mode = self.pair_sort_combo.currentData()
        if sort_mode == "raw":
            rows.sort(key=lambda row: abs(row["raw_r"] or 0.0), reverse=True)
        elif sort_mode == "cooc":
            rows.sort(
                key=lambda row: (
                    row["cooc_overlap"],
                    abs(row["raw_r"] or 0.0),
                ),
                reverse=True,
            )
        else:
            rows.sort(
                key=lambda row: abs(row.get("partial_r") or 0.0),
                reverse=True,
            )

        self.pair_count_label.setText(f"Показано {len(rows)} из {total}")
        table = self.pair_table
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(rows))
            for index, row in enumerate(rows):
                name_a = f"{row['skill_a']} · {row['name_a']}"
                name_b = f"{row['skill_b']} · {row['name_b']}"
                status, status_color = _pair_status(row)
                values = [
                    name_a,
                    name_b,
                    f"T{row['type_a']}–T{row['type_b']}",
                    str(row["cooc_tasks"]),
                    f"{row['cooc_overlap']:.0%}",
                    _fmt(row.get("raw_r"), 2, True),
                    _fmt(row.get("partial_r"), 2, True),
                    _fmt(row.get("partial_r_avg"), 2, True),
                    status,
                ]
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(
                        Qt.AlignLeft | Qt.AlignVCenter
                        if column in (0, 1)
                        else Qt.AlignCenter
                    )
                    if column == 0:
                        item.setForeground(QColor(_r_color(row.get("raw_r"))))
                        item.setToolTip(
                            f"Навык {row['skill_a']} (тип {row['type_a']}): "
                            f"{row['name_a']}"
                        )
                    elif column == 1:
                        item.setForeground(
                            QColor(_r_color(row.get("partial_r")))
                        )
                        item.setToolTip(
                            f"Навык {row['skill_b']} (тип {row['type_b']}): "
                            f"{row['name_b']}"
                        )
                    elif column == 4:
                        item.setToolTip(
                            "Доля заданий банка с навыком, которые содержат "
                            "и второй навык (по меньшему множеству)"
                        )
                    elif column in (5, 6, 7):
                        key = (
                            "raw_r"
                            if column == 5
                            else "partial_r"
                            if column == 6
                            else "partial_r_avg"
                        )
                        item.setForeground(QColor(_r_color(row.get(key))))
                    elif column == 8:
                        item.setForeground(QColor(status_color))
                    table.setItem(index, column, item)
        finally:
            table.setUpdatesEnabled(True)

    def _fill_long_table(self) -> None:
        result = self._result
        if result is None:
            return
        rows = list(result["longitudinal"])
        total = len(rows)
        mode = self.long_filter_combo.currentData()
        if mode == "valid":
            rows = [row for row in rows if row.get("p_a") is not None]
        elif mode == "p05":
            rows = [
                row
                for row in rows
                if row.get("p_a") is not None and row["p_a"] < 0.05
            ]
        elif mode == "q10":
            rows = [
                row
                for row in rows
                if row.get("q_a") is not None and row["q_a"] < 0.10
            ]
        elif mode == "leaders":
            leader_pairs = {
                frozenset((row["skill_a"], row["skill_b"]))
                for row in result["candidates"][:5]
            }
            rows = [
                row
                for row in rows
                if frozenset((row["skill_a"], row["skill_b"])) in leader_pairs
            ]

        tokens = [
            token
            for token in self.long_search.text()
            .lower()
            .replace("→", " ")
            .replace("–", " ")
            .split()
            if token
        ]
        if tokens:

            def matches(row: dict) -> bool:
                haystack = (
                    f"{row.get('skill_a')} {row.get('skill_b')} "
                    f"{row.get('name_a')} {row.get('name_b')} "
                    f"t{row.get('type_a')} t{row.get('type_b')} "
                    f"{row.get('status')}"
                ).lower()
                return all(token in haystack for token in tokens)

            rows = [row for row in rows if matches(row)]

        self.long_count_label.setText(f"Показано {len(rows)} из {total}")
        table = self.long_table
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(rows))
            for index, row in enumerate(rows):
                beta = row.get("beta_a")
                se = row.get("se_a")
                p = row.get("p_a")
                q = row.get("q_a")
                status = str(row.get("status") or "—")
                status_text = "оценено" if status == "ok" else status
                values = [
                    f"{row.get('skill_a')} → {row.get('skill_b')}",
                    f"T{row.get('type_a')}→T{row.get('type_b')}",
                    f"{row.get('name_a')} → {row.get('name_b')}",
                    str(row.get("n_obs", "—")),
                    str(row.get("n_students", "—")),
                    _fmt(beta * 100.0, 2, True)
                    if beta is not None
                    else "—",
                    _fmt(se * 100.0, 2) if se is not None else "—",
                    _fmt_prob(p),
                    _fmt_prob(q),
                    status_text,
                ]
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(
                        Qt.AlignLeft | Qt.AlignVCenter
                        if column == 2
                        else Qt.AlignCenter
                    )
                    if column == 2:
                        item.setToolTip(
                            f"{row.get('name_a')} → {row.get('name_b')}"
                        )
                    elif column == 0:
                        item.setToolTip(
                            f"{row.get('name_a')} → {row.get('name_b')}"
                        )
                    elif column == 7 and p is not None:
                        item.setForeground(
                            QColor(
                                Theme.WARNING
                                if p < 0.05
                                else Theme.TEXT_PRIMARY
                            )
                        )
                    elif column == 8 and q is not None:
                        item.setForeground(
                            QColor(
                                Theme.SUCCESS
                                if q < 0.10
                                else Theme.TEXT_PRIMARY
                            )
                        )
                    elif column == 9:
                        item.setForeground(
                            QColor(
                                Theme.TEXT_TERTIARY
                                if beta is None
                                else Theme.TEXT_SECONDARY
                            )
                        )
                    table.setItem(index, column, item)
        finally:
            table.setUpdatesEnabled(True)

    # -------------------------------------------------------------- экспорт
    def _export_report(self) -> None:
        result = self._result
        if result is None:
            return
        start_dir = os.path.join(os.path.expanduser("~"), "Documents")
        if not os.path.isdir(start_dir):
            start_dir = str(Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self, "Куда сохранить отчёт", start_dir
        )
        if not chosen:
            return
        out_dir = Path(chosen) / f"skill_transfer_{result['year']}"
        try:
            written = transfer_data.write_artifacts(result, out_dir)
        except Exception as exc:  # noqa: BLE001 — сообщим пользователю
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось сохранить отчёт:\n{exc}",
            )
            return
        QMessageBox.information(
            self,
            "Отчёт сохранён",
            "Файлы отчёта записаны в папку:\n" + str(written),
        )


__all__ = ["SkillTransferPage"]
