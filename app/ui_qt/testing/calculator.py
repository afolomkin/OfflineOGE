"""Встроенный калькулятор программиста в стиле Windows с палитрой приложения.

Поддерживает системы счисления HEX / DEC / OCT / BIN, разрядности QWORD /
DWORD / WORD / BYTE, побитовые операции, скобки и таблицу степеней двойки.
Открывается как дочернее окно ``TestWindow``, поэтому не вызывает потерю
фокуса приложения и не срабатывает античит.
"""

from __future__ import annotations

from typing import Callable

import qtawesome as qta
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import make_button, tint
from app.ui_qt.theme import Theme

# Разрядности (имя, число бит) — переключение как в Windows Calculator.
_WORD_SIZES: tuple[tuple[str, int], ...] = (
    ("QWORD", 64),
    ("DWORD", 32),
    ("WORD", 16),
    ("BYTE", 8),
)

_BASES: tuple[tuple[str, int], ...] = (
    ("HEX", 16),
    ("DEC", 10),
    ("OCT", 8),
    ("BIN", 2),
)

_HEX_DIGITS = "0123456789ABCDEF"

# Приоритеты бинарных операторов (как в режиме программиста).
_PRECEDENCE: dict[str, int] = {
    "Or": 1,
    "Xor": 2,
    "And": 3,
    "Lsh": 4,
    "Rsh": 4,
    "+": 5,
    "−": 5,
    "×": 6,
    "÷": 6,
    "Mod": 6,
}

_POWER_HINTS: dict[int, str] = {
    10: "1 К",
    20: "1 М",
}


def _mask_bits(value: int, bits: int) -> int:
    """Приводит целое к знаковому числу указанной разрядности (two's complement)."""
    mask = (1 << bits) - 1
    unsigned = value & mask
    sign_bit = 1 << (bits - 1)
    if unsigned >= sign_bit:
        return unsigned - (1 << bits)
    return unsigned


def _to_unsigned(value: int, bits: int) -> int:
    return value & ((1 << bits) - 1)


def _group_digits(text: str, group: int) -> str:
    if not text:
        return "0"
    neg = text.startswith("-")
    body = text[1:] if neg else text
    parts: list[str] = []
    while body:
        parts.append(body[-group:])
        body = body[:-group]
    grouped = " ".join(reversed(parts))
    return f"-{grouped}" if neg else grouped


def _format_value(value: int, base: int, bits: int, *, grouped: bool = True) -> str:
    signed = _mask_bits(value, bits)
    if base == 10:
        raw = str(signed)
        return _group_digits(raw, 3) if grouped else raw
    unsigned = _to_unsigned(signed, bits)
    if base == 16:
        raw = format(unsigned, "X")
        return _group_digits(raw, 4) if grouped else raw
    if base == 8:
        raw = format(unsigned, "o")
        return _group_digits(raw, 3) if grouped else raw
    if base == 2:
        raw = format(unsigned, "b")
        if grouped and len(raw) > 4:
            pad = (4 - len(raw) % 4) % 4
            raw = ("0" * pad) + raw
            return _group_digits(raw, 4)
        return raw
    return str(signed)


def _trunc_div(a: int, b: int) -> int:
    """Целочисленное деление с усечением к нулю (как в Windows Calculator)."""
    if b == 0:
        raise ZeroDivisionError("Деление на ноль")
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def _trunc_mod(a: int, b: int) -> int:
    if b == 0:
        raise ZeroDivisionError("Деление на ноль")
    return a - _trunc_div(a, b) * b


def _apply_binary(op: str, left: int, right: int, bits: int) -> int:
    if op == "+":
        res = left + right
    elif op == "−":
        res = left - right
    elif op == "×":
        res = left * right
    elif op == "÷":
        res = _trunc_div(left, right)
    elif op == "Mod":
        res = _trunc_mod(left, right)
    elif op == "And":
        res = left & right
    elif op == "Or":
        res = left | right
    elif op == "Xor":
        res = left ^ right
    elif op == "Lsh":
        shift = max(0, min(bits, right))
        res = 0 if shift >= bits else (left << shift)
    elif op == "Rsh":
        shift = max(0, min(bits, right))
        res = left >> shift
    else:
        raise ValueError(f"Неизвестная операция: {op}")
    return _mask_bits(res, bits)


def _evaluate_tokens(tokens: list[int | str], bits: int) -> int:
    """Вычисляет инфиксное выражение из чисел, скобок и операторов."""
    values: list[int] = []
    ops: list[str] = []

    def apply_top() -> None:
        op = ops.pop()
        if len(values) < 2:
            raise ValueError("Недостаточно операндов")
        right = values.pop()
        left = values.pop()
        values.append(_apply_binary(op, left, right, bits))

    for token in tokens:
        if isinstance(token, int):
            values.append(_mask_bits(token, bits))
        elif token == "(":
            ops.append(token)
        elif token == ")":
            while ops and ops[-1] != "(":
                apply_top()
            if ops and ops[-1] == "(":
                ops.pop()
        elif token in _PRECEDENCE:
            while (
                ops
                and ops[-1] in _PRECEDENCE
                and _PRECEDENCE[ops[-1]] >= _PRECEDENCE[token]
            ):
                apply_top()
            ops.append(token)
    while ops:
        if ops[-1] == "(":
            ops.pop()
            continue
        apply_top()
    return values[-1] if values else 0


class _BaseRow(QPushButton):
    """Строка системы счисления (HEX / DEC / OCT / BIN) с акцентной полоской."""

    def __init__(self, label: str, base: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.base = base
        self._active = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(28)
        self.setFocusPolicy(Qt.NoFocus)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(8)

        self._bar = QFrame()
        self._bar.setFixedSize(4, 18)
        layout.addWidget(self._bar)

        self._name = QLabel(label)
        self._name.setFixedWidth(34)
        self._name.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        layout.addWidget(self._name)

        self._value = QLabel("0")
        self._value.setStyleSheet(
            f"font-family: '{Theme.FONT_FAMILY_MONO}', monospace;"
            f"font-size: 13px; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        self._value.setTextInteractionFlags(Qt.NoTextInteraction)
        layout.addWidget(self._value, 1)

        self.set_active(False)

    def set_value(self, text: str) -> None:
        self._value.setText(text)
        self.setToolTip(f"{self._name.text()}: {text}")

    def set_active(self, active: bool) -> None:
        self._active = active
        bar_color = Theme.PRIMARY if active else "transparent"
        self._bar.setStyleSheet(
            f"background-color: {bar_color}; border-radius: 2px;"
        )
        bg = tint(Theme.PRIMARY, 0.10) if active else "transparent"
        hover = tint(Theme.PRIMARY, 0.16) if active else Theme.HOVER
        self.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; border: none;"
            f"border-radius: {Theme.RADIUS_SM}px; text-align: left; }}"
            f"QPushButton:hover {{ background-color: {hover}; }}"
        )
        weight = "700" if active else "600"
        name_color = Theme.PRIMARY if active else Theme.TEXT_SECONDARY
        self._name.setStyleSheet(
            f"font-size: 12px; font-weight: {weight}; color: {name_color};"
            "background: transparent;"
        )


class ProgrammerCalculatorDialog(QDialog):
    """Немодальный калькулятор программиста в стиле Windows + палитра Theme."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        on_insert_answer: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Калькулятор · Программист")
        self.setWindowFlag(Qt.Window, True)
        self.setModal(False)
        self.setMinimumSize(360, 560)
        self.resize(396, 610)

        self._on_insert_answer = on_insert_answer
        self._base = 10
        self._word_index = 0  # QWORD (64-bit)
        self._value = 0
        self._tokens: list[int | str] = []
        self._fresh_entry = True
        self._error = ""
        self._digit_buttons: dict[str, QPushButton] = {}
        self._base_rows: dict[int, _BaseRow] = {}

        self._build_ui()
        self._refresh()

    @property
    def _bits(self) -> int:
        return _WORD_SIZES[self._word_index][1]

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.setStyleSheet(
            f"QDialog {{ background-color: {Theme.BG_BASE}; }}"
            f"QLabel {{ background: transparent; color: {Theme.TEXT_PRIMARY}; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(8)

        # Заголовок как в Windows Calculator + быстрые кнопки
        top = QHBoxLayout()
        top.setContentsMargins(2, 0, 2, 0)
        top.setSpacing(6)

        icon_lbl = QLabel()
        try:
            icon_lbl.setPixmap(
                qta.icon("fa5s.calculator", color=Theme.PRIMARY).pixmap(16, 16)
            )
        except Exception:
            pass
        top.addWidget(icon_lbl)

        title = QLabel("Программист")
        title.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        top.addWidget(title)
        top.addStretch()

        self._copy_btn = make_button("", "ghost", "fa5s.copy", height=28)
        self._copy_btn.setFixedWidth(32)
        self._copy_btn.setFocusPolicy(Qt.NoFocus)
        self._copy_btn.setToolTip("Копировать результат (Ctrl+C)")
        self._copy_btn.clicked.connect(self._copy_result)
        top.addWidget(self._copy_btn)

        if self._on_insert_answer is not None:
            self._insert_btn = make_button(
                "В ответ", "secondary", "fa5s.arrow-right", height=28
            )
            self._insert_btn.setFocusPolicy(Qt.NoFocus)
            self._insert_btn.setToolTip(
                "Подставить текущий результат в поле ответа этого задания"
            )
            self._insert_btn.clicked.connect(self._insert_to_answer)
            top.addWidget(self._insert_btn)

        root.addLayout(top)

        # Дисплей: выражение + главный результат
        display_card = QFrame()
        display_card.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL};"
            f"border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_MD}px; }}"
        )
        dl = QVBoxLayout(display_card)
        dl.setContentsMargins(12, 8, 12, 10)
        dl.setSpacing(2)

        self._expr_label = QLabel("")
        self._expr_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._expr_label.setFixedHeight(20)
        self._expr_label.setStyleSheet(
            f"font-family: '{Theme.FONT_FAMILY_MONO}', monospace;"
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        dl.addWidget(self._expr_label)

        self._result_label = QLabel("0")
        self._result_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._result_label.setMinimumHeight(42)
        self._result_label.setStyleSheet(
            f"font-family: '{Theme.FONT_FAMILY_MONO}', monospace;"
            f"font-size: 28px; font-weight: 700; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        dl.addWidget(self._result_label)

        # 4 строки систем счисления (HEX / DEC / OCT / BIN)
        bases_box = QVBoxLayout()
        bases_box.setContentsMargins(0, 4, 0, 0)
        bases_box.setSpacing(2)
        for label, base in _BASES:
            row = _BaseRow(label, base)
            row.clicked.connect(lambda checked=False, b=base: self._set_base(b))
            self._base_rows[base] = row
            bases_box.addWidget(row)
        dl.addLayout(bases_box)
        root.addWidget(display_card)

        # Полоса режимов (Клавиатура | Таблица 2ⁿ | QWORD)
        mode_bar = QHBoxLayout()
        mode_bar.setContentsMargins(0, 0, 0, 0)
        mode_bar.setSpacing(6)

        self._keypad_tab = QPushButton("Клавиатура")
        self._powers_tab = QPushButton("Таблица 2ⁿ")
        for btn, idx in ((self._keypad_tab, 0), (self._powers_tab, 1)):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda checked=False, i=idx: self._set_tab(i))
            mode_bar.addWidget(btn)

        mode_bar.addStretch()

        self._word_btn = QPushButton(_WORD_SIZES[self._word_index][0])
        self._word_btn.setCursor(Qt.PointingHandCursor)
        self._word_btn.setFixedSize(78, 30)
        self._word_btn.setFocusPolicy(Qt.NoFocus)
        self._word_btn.setToolTip("Переключить разрядность: QWORD / DWORD / WORD / BYTE")
        self._word_btn.clicked.connect(self._cycle_word_size)
        self._word_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_PANEL};"
            f"color: {Theme.TEXT_PRIMARY}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_SM}px; font-size: 12px; font-weight: 700; }}"
            f"QPushButton:hover {{ background-color: {Theme.HOVER}; }}"
        )
        mode_bar.addWidget(self._word_btn)
        root.addLayout(mode_bar)

        # Стек: 0 — клавиатура, 1 — интерактивная таблица степеней двойки
        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_keypad())
        self._stack.addWidget(self._build_powers_page())
        root.addWidget(self._stack, 1)

        self._set_tab(0)

    def _calc_button(
        self,
        text: str,
        kind: str,
        callback: Callable[[], None],
        *,
        tooltip: str = "",
    ) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        btn.setMinimumHeight(40)
        if tooltip:
            btn.setToolTip(tooltip)

        if kind == "accent":
            bg, hover, pressed, fg, border = (
                Theme.PRIMARY,
                Theme.PRIMARY_HOVER,
                Theme.PRIMARY_HOVER,
                Theme.TEXT_ON_PRIMARY,
                Theme.PRIMARY,
            )
            font_size = 18
        elif kind == "digit":
            bg, hover, pressed, fg, border = (
                Theme.BG_PANEL,
                Theme.HOVER,
                Theme.PRESSED,
                Theme.TEXT_PRIMARY,
                Theme.BORDER,
            )
            font_size = 15
        else:
            bg, hover, pressed, fg, border = (
                Theme.BG_CARD,
                Theme.HOVER,
                Theme.PRESSED,
                Theme.TEXT_PRIMARY,
                Theme.BORDER,
            )
            font_size = 13

        btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {fg};"
            f"border: 1px solid {border}; border-radius: {Theme.RADIUS_SM}px;"
            f"font-size: {font_size}px; font-weight: 600; padding: 2px; }}"
            f"QPushButton:hover {{ background-color: {hover}; }}"
            f"QPushButton:pressed {{ background-color: {pressed}; }}"
            f"QPushButton:disabled {{ background-color: {Theme.BG_BASE};"
            f"color: {Theme.TEXT_MUTED}; border-color: {Theme.DIVIDER}; }}"
        )
        btn.clicked.connect(callback)
        return btn

    def _build_keypad(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setSpacing(5)

        # 6x6 сетка в духе Windows Программист
        rows: list[list[tuple[str, str, Callable[[], None], str]]] = [
            [
                ("Lsh", "op", lambda: self._press_binary("Lsh"), "Сдвиг влево (× 2ⁿ)"),
                ("Rsh", "op", lambda: self._press_binary("Rsh"), "Сдвиг вправо (÷ 2ⁿ)"),
                ("Or", "op", lambda: self._press_binary("Or"), "Побитовое ИЛИ"),
                ("Xor", "op", lambda: self._press_binary("Xor"), "Исключающее ИЛИ"),
                ("Not", "op", self._press_not, "Побитовое НЕ"),
                ("And", "op", lambda: self._press_binary("And"), "Побитовое И"),
            ],
            [
                ("2ⁿ", "op", self._press_pow2, "Возвести 2 в степень текущего числа"),
                ("Mod", "op", lambda: self._press_binary("Mod"), "Остаток от деления"),
                ("CE", "op", self._clear_entry, "Очистить текущее число (Del)"),
                ("C", "op", self._clear_all, "Очистить всё (Esc)"),
                ("⌫", "op", self._backspace, "Удалить последнюю цифру"),
                ("÷", "op", lambda: self._press_binary("÷"), "Целочисленное деление"),
            ],
            [
                ("A", "digit", lambda: self._press_digit("A"), ""),
                ("B", "digit", lambda: self._press_digit("B"), ""),
                ("7", "digit", lambda: self._press_digit("7"), ""),
                ("8", "digit", lambda: self._press_digit("8"), ""),
                ("9", "digit", lambda: self._press_digit("9"), ""),
                ("×", "op", lambda: self._press_binary("×"), "Умножение"),
            ],
            [
                ("C", "digit", lambda: self._press_digit("C"), ""),
                ("D", "digit", lambda: self._press_digit("D"), ""),
                ("4", "digit", lambda: self._press_digit("4"), ""),
                ("5", "digit", lambda: self._press_digit("5"), ""),
                ("6", "digit", lambda: self._press_digit("6"), ""),
                ("−", "op", lambda: self._press_binary("−"), "Вычитание"),
            ],
            [
                ("E", "digit", lambda: self._press_digit("E"), ""),
                ("F", "digit", lambda: self._press_digit("F"), ""),
                ("1", "digit", lambda: self._press_digit("1"), ""),
                ("2", "digit", lambda: self._press_digit("2"), ""),
                ("3", "digit", lambda: self._press_digit("3"), ""),
                ("+", "op", lambda: self._press_binary("+"), "Сложение"),
            ],
            [
                ("(", "op", self._press_lparen, "Открыть скобку"),
                (")", "op", self._press_rparen, "Закрыть скобку"),
                ("±", "op", self._press_negate, "Сменить знак"),
                ("0", "digit", lambda: self._press_digit("0"), ""),
                ("x²", "op", self._press_square, "Возвести в квадрат"),
                ("=", "accent", self._press_equals, "Вычислить (Enter)"),
            ],
        ]

        for r, row in enumerate(rows):
            for c, (text, kind, cb, tip) in enumerate(row):
                btn = self._calc_button(text, kind, cb, tooltip=tip)
                if kind == "digit":
                    self._digit_buttons[text] = btn
                grid.addWidget(btn, r, c)

        return panel

    def _build_powers_page(self) -> QWidget:
        wrapper = QWidget()
        wrapper.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(6)

        hint = QLabel("Нажмите на строку, чтобы подставить значение в калькулятор:")
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setSpacing(5)

        btn_qss = (
            f"QPushButton {{ background-color: {Theme.BG_PANEL};"
            f"color: {Theme.TEXT_PRIMARY}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_SM}px; padding: 6px 10px;"
            f"font-family: '{Theme.FONT_FAMILY_MONO}', monospace;"
            "font-size: 13px; text-align: left; }}"
            f"QPushButton:hover {{ background-color: {tint(Theme.PRIMARY, 0.14)};"
            f"border-color: {Theme.PRIMARY}; }}"
        )

        for n in range(21):
            val = 1 << n
            formatted = _group_digits(str(val), 3)
            extra = f" ({_POWER_HINTS[n]})" if n in _POWER_HINTS else ""
            btn = QPushButton(f"2^{n:<2} = {formatted}{extra}")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setFixedHeight(34)
            btn.setStyleSheet(btn_qss)
            btn.clicked.connect(lambda checked=False, v=val: self._pick_power(v))
            grid.addWidget(btn, n // 2, n % 2)

        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)
        return wrapper

    # -------------------------------------------------------------- state
    def _set_tab(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        for btn, idx in ((self._keypad_tab, 0), (self._powers_tab, 1)):
            active = idx == index
            if active:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {tint(Theme.PRIMARY, 0.14)};"
                    f"color: {Theme.PRIMARY}; border: 1px solid {Theme.PRIMARY};"
                    f"border-radius: {Theme.RADIUS_SM}px; padding: 0 12px;"
                    "font-size: 12px; font-weight: 700; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {Theme.BG_PANEL};"
                    f"color: {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER};"
                    f"border-radius: {Theme.RADIUS_SM}px; padding: 0 12px;"
                    "font-size: 12px; font-weight: 600; }}"
                    f"QPushButton:hover {{ background-color: {Theme.HOVER}; }}"
                )

    def _set_base(self, base: int) -> None:
        self._base = base
        self._refresh()

    def _cycle_word_size(self) -> None:
        self._word_index = (self._word_index + 1) % len(_WORD_SIZES)
        self._word_btn.setText(_WORD_SIZES[self._word_index][0])
        self._value = _mask_bits(self._value, self._bits)
        self._refresh()

    def _pick_power(self, value: int) -> None:
        self._error = ""
        self._value = _mask_bits(value, self._bits)
        self._fresh_entry = False
        self._set_tab(0)
        self._refresh()

    def _clear_error(self) -> None:
        if self._error:
            self._error = ""
            self._value = 0
            self._tokens = []
            self._fresh_entry = True

    def _press_digit(self, ch: str) -> None:
        digit_val = _HEX_DIGITS.find(ch.upper())
        if digit_val < 0 or digit_val >= self._base:
            return
        self._clear_error()
        if self._fresh_entry:
            self._value = _mask_bits(digit_val, self._bits)
            self._fresh_entry = False
        else:
            if self._base == 10 and self._value < 0:
                candidate = -(abs(self._value) * 10 + digit_val)
            else:
                unsigned = _to_unsigned(self._value, self._bits)
                candidate = unsigned * self._base + digit_val
                if candidate >= (1 << self._bits):
                    return
            # В DEC не даём выйти за пределы знаковой разрядности.
            if self._base == 10:
                lo = -(1 << (self._bits - 1))
                hi = (1 << (self._bits - 1)) - 1
                if not (lo <= candidate <= hi):
                    return
            self._value = _mask_bits(candidate, self._bits)
        self._refresh()

    def _backspace(self) -> None:
        self._clear_error()
        if self._fresh_entry:
            return
        if self._base == 10:
            self._value = _trunc_div(self._value, 10)
        else:
            unsigned = _to_unsigned(self._value, self._bits) // self._base
            self._value = _mask_bits(unsigned, self._bits)
        self._refresh()

    def _clear_entry(self) -> None:
        self._error = ""
        self._value = 0
        self._fresh_entry = True
        self._refresh()

    def _clear_all(self) -> None:
        self._error = ""
        self._value = 0
        self._tokens = []
        self._fresh_entry = True
        self._refresh()

    def _press_negate(self) -> None:
        self._clear_error()
        self._value = _mask_bits(-self._value, self._bits)
        self._refresh()

    def _press_not(self) -> None:
        self._clear_error()
        self._value = _mask_bits(~self._value, self._bits)
        self._fresh_entry = True
        self._refresh()

    def _press_pow2(self) -> None:
        self._clear_error()
        exp = self._value
        if exp < 0 or exp >= self._bits:
            self._error = f"Степень вне 0..{self._bits - 1}"
            self._refresh()
            return
        self._value = _mask_bits(1 << exp, self._bits)
        self._fresh_entry = True
        self._refresh()

    def _press_square(self) -> None:
        self._clear_error()
        self._value = _mask_bits(self._value * self._value, self._bits)
        self._fresh_entry = True
        self._refresh()

    def _press_lparen(self) -> None:
        self._clear_error()
        if self._tokens and self._tokens[-1] == ")":
            self._tokens.append("×")
        self._tokens.append("(")
        self._fresh_entry = True
        self._refresh()

    def _press_rparen(self) -> None:
        self._clear_error()
        open_count = self._tokens.count("(") - self._tokens.count(")")
        if open_count <= 0:
            return
        if not self._fresh_entry or (self._tokens and self._tokens[-1] != ")"):
            self._tokens.append(self._value)
        self._tokens.append(")")
        try:
            self._value = _evaluate_tokens(self._tokens, self._bits)
        except ZeroDivisionError as exc:
            self._error = str(exc)
            self._tokens = []
        self._fresh_entry = True
        self._refresh()

    def _press_binary(self, op: str) -> None:
        self._clear_error()
        if self._tokens and self._tokens[-1] in _PRECEDENCE and self._fresh_entry:
            self._tokens[-1] = op
        else:
            if not (self._tokens and self._tokens[-1] == ")"):
                self._tokens.append(self._value)
            # Если нет открытых скобок, сразу покажем промежуточный итог.
            if self._tokens.count("(") == self._tokens.count(")"):
                try:
                    self._value = _evaluate_tokens(self._tokens, self._bits)
                except ZeroDivisionError as exc:
                    self._error = str(exc)
                    self._tokens = []
                    self._fresh_entry = True
                    self._refresh()
                    return
            self._tokens.append(op)
        self._fresh_entry = True
        self._refresh()

    def _press_equals(self) -> None:
        if self._error:
            self._clear_all()
            return
        if not self._tokens:
            self._fresh_entry = True
            self._refresh()
            return
        expr_tokens = list(self._tokens)
        if expr_tokens[-1] != ")":
            expr_tokens.append(self._value)
        open_count = expr_tokens.count("(") - expr_tokens.count(")")
        if open_count > 0:
            expr_tokens.extend([")"] * open_count)
        expr_text = self._format_tokens(expr_tokens) + " ="
        try:
            self._value = _evaluate_tokens(expr_tokens, self._bits)
            self._tokens = []
            self._fresh_entry = True
            self._refresh(expr_override=expr_text)
        except ZeroDivisionError as exc:
            self._error = str(exc)
            self._tokens = []
            self._fresh_entry = True
            self._refresh()

    def _format_tokens(self, tokens: list[int | str]) -> str:
        parts: list[str] = []
        for tok in tokens:
            if isinstance(tok, int):
                parts.append(_format_value(tok, self._base, self._bits, grouped=False))
            else:
                parts.append(str(tok))
        return " ".join(parts)

    def _refresh(self, *, expr_override: str | None = None) -> None:
        if expr_override is not None:
            self._expr_label.setText(expr_override)
        else:
            self._expr_label.setText(self._format_tokens(self._tokens))

        if self._error:
            self._result_label.setText(self._error)
            self._result_label.setStyleSheet(
                f"font-family: '{Theme.FONT_FAMILY_MONO}', monospace;"
                f"font-size: 20px; font-weight: 700; color: {Theme.DANGER};"
                "background: transparent;"
            )
        else:
            main_text = _format_value(self._value, self._base, self._bits, grouped=True)
            font_size = 28 if len(main_text) <= 14 else (22 if len(main_text) <= 22 else 16)
            self._result_label.setText(main_text)
            self._result_label.setStyleSheet(
                f"font-family: '{Theme.FONT_FAMILY_MONO}', monospace;"
                f"font-size: {font_size}px; font-weight: 700; color: {Theme.TEXT_PRIMARY};"
                "background: transparent;"
            )

        for _label, base in _BASES:
            row = self._base_rows[base]
            row.set_active(base == self._base)
            row.set_value(_format_value(self._value, base, self._bits, grouped=True))

        for digit, btn in self._digit_buttons.items():
            digit_val = _HEX_DIGITS.find(digit)
            btn.setEnabled(0 <= digit_val < self._base)

    # ------------------------------------------------------------ clipboard
    def _current_plain_text(self) -> str:
        return _format_value(self._value, self._base, self._bits, grouped=False)

    def _copy_result(self) -> None:
        if self._error:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._current_plain_text())

    def _insert_to_answer(self) -> None:
        if self._error or self._on_insert_answer is None:
            return
        self._on_insert_answer(self._current_plain_text())

    # ------------------------------------------------------------- keyboard
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        mods = event.modifiers()
        if (mods & Qt.ControlModifier) and key == Qt.Key_C:
            self._copy_result()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Equal):
            self._press_equals()
            return
        if key == Qt.Key_Backspace:
            self._backspace()
            return
        if key == Qt.Key_Delete:
            self._clear_entry()
            return
        if key == Qt.Key_Escape:
            self._clear_all()
            return

        text = event.text()
        if not text:
            super().keyPressEvent(event)
            return
        ch = text.upper()
        if ch in _HEX_DIGITS:
            self._press_digit(ch)
            return
        op_map = {
            "+": "+",
            "-": "−",
            "*": "×",
            "/": "÷",
            "%": "Mod",
            "&": "And",
            "|": "Or",
            "^": "Xor",
        }
        if ch in op_map:
            self._press_binary(op_map[ch])
            return
        if ch == "~":
            self._press_not()
            return
        if ch == "(":
            self._press_lparen()
            return
        if ch == ")":
            self._press_rparen()
            return
        super().keyPressEvent(event)


__all__ = ["ProgrammerCalculatorDialog"]
