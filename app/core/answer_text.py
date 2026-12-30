"""Сравнение ответов ученика с эталоном.

Одни и те же правила нужны и при сдаче работы, и в диагностике заданий:
если ученик написал «Бай» вместо «бай» — это верный ответ, и статистика
не должна записывать его в частые ошибки. Поэтому нормализация вынесена
из окна тестирования в отдельный модуль.
"""

from __future__ import annotations

import re

#: Латинские буквы, похожие на кириллические: ученик мог забыть раскладку.
HOMOGLYPHS = str.maketrans(
    "abcehkmoptxy",
    "авсенкмортху",
)
_DECIMAL_COMMA_RE = re.compile(r"^-?\d+,\d+$")


def normalize_answer(value: object) -> str:
    """Приводит ответ к сравнимому виду.

    Регистр и лишние пробелы не важны, а ``ё`` и ``е`` считаются одной буквой:
    в заданиях встречаются оба написания, и ученик не должен страдать из-за
    того, что набрал слово без точек. Десятичная запятая приводится к точке.
    """
    text = str(value).replace("ё", "е").replace("Ё", "Е")
    cleaned = " ".join(text.split()).lower()
    if _DECIMAL_COMMA_RE.match(cleaned):
        cleaned = cleaned.replace(",", ".")
    return cleaned


def answers_match(user_value: object, right_value: object) -> bool:
    """Сравнивает ответ ученика с эталоном, прощая типовые опечатки раскладки."""
    right_norm = normalize_answer(right_value)
    if not right_norm:
        return False
    user_norm = normalize_answer(user_value)
    if user_norm == right_norm:
        return True
    # Пробелы внутри (например «1 0 1» vs «101») и латинские/кириллические двойники.
    if " " not in right_norm:
        user_compact = user_norm.replace(" ", "")
        if user_compact == right_norm:
            return True
        if user_compact.translate(HOMOGLYPHS) == right_norm.translate(HOMOGLYPHS):
            return True
    return user_norm.translate(HOMOGLYPHS) == right_norm.translate(HOMOGLYPHS)


__all__ = ["HOMOGLYPHS", "answers_match", "normalize_answer"]
