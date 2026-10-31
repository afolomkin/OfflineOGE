"""Итоговые сообщения ученику после завершения теста.

Текст подбирается по результату: хвалить за 1 верный ответ из 10
нелогично, поэтому слабые результаты получают поддерживающие сообщения
с акцентом на разбор ошибок.
"""

import random


_PERFECT = [
    "{name}, идеальный результат! {total} из {total} — ни одной ошибки.",
    "{name}, максимум! Все задания решены верно, {total} из {total}.",
    "{name}, безупречная работа: {total} из {total}. Так держать!",
]

_EXCELLENT = [
    "{name}, отличный результат! {answers} из {total} — заслуженная пятёрка.",
    "{name}, блестящая работа! {answers} из {total} — оценка 5.",
    "{name}, это отличный уровень: {answers}, время {time}. Так держать!",
    "{name}, отличная подготовка! Оценка 5 и {score} из {total}.",
    "{name}, превосходный результат! {answers} из {total}.",
]

_GOOD = [
    "{name}, хороший результат! {answers} из {total} — оценка 4.",
    "{name}, ты близко к максимуму: {score} из {total}. Ещё немного практики — и будет пятёрка.",
    "Достойная работа, {name}! {answers} — твёрдая четвёрка.",
    "{name}, уверенный шаг вперёд: {score} из {total}. Оценка 4.",
    "{name}, молодец! {answers} — хороший запас, чтобы дорасти до пятёрки.",
]

_AVERAGE = [
    "{name}, есть база: {score} из {total}. Оценка 3 — теперь важно разобрать ошибки.",
    "{name}, результат средний: {answers} из {total}. Посмотри, где потерялись баллы.",
    "{name}, оценка 3: {score} из {total}. Главное — понять ошибки, а не расстраиваться.",
    "{name}, часть пути пройдена: {score} из {total}. Разбери ошибки — и результат вырастет.",
    "{name}, {answers} — это основа. Потренируй задания, где были ошибки.",
]

_SUPPORT = [
    "{name}, пока только {score} из {total}. Это не приговор: разбери ошибки по шагам, и результат вырастет.",
    "{name}, сегодня {score} из {total}, но каждый разбор ошибок делает тебя сильнее.",
    "{name}, результат пока скромный: {score} из {total}. Начни с самых простых заданий и попробуй ещё раз.",
    "{name}, не сдавайся: {score} из {total}. Ошибки — это подсказки, что повторить.",
]

_ZERO = [
    "{name}, пока ни одного верного ответа. Это только начало: разбери решения и попробуй снова.",
    "{name}, сегодня 0 из {total}. Не расстраивайся — начни с разбора самых простых заданий.",
    "{name}, результат 0 из {total}. Ошибки — это подсказки: разбери их, и следующий тест будет лучше.",
    "{name}, пока 0 из {total}. Главное — не бросать: разбери по одному заданию, и всё получится.",
]


def _plural(count: int, one: str, few: str, many: str) -> str:
    count = abs(int(count))
    if count % 10 == 1 and count % 100 != 11:
        return one
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return few
    return many


def _answers_phrase(score: int) -> str:
    noun = _plural(score, "правильный ответ", "правильных ответа", "правильных ответов")
    return f"{score} {noun}"


def pick_compliment(name, grade, score, total, time_str, scores):
    """Выбирает сообщение, подходящее результату, и подставляет данные.

    Параметры:
        name      — имя ученика (str)
        grade     — оценка (int)
        score     — количество правильных ответов (int)
        total     — всего заданий (int, обычно 10)
        time_str  — затраченное время (str, "ММ:СС")
        scores    — список 0/1 по каждому заданию (list[int], длина total)

    Возвращает:
        Строку с готовым сообщением.
    """
    total = max(1, int(total))
    score = max(0, min(int(score), total))
    grade = int(grade)

    if score == 0:
        pool = _ZERO
    elif score >= total:
        pool = _PERFECT
    elif grade >= 5:
        pool = _EXCELLENT
    elif grade == 4:
        pool = _GOOD
    elif grade == 3:
        pool = _AVERAGE
    else:
        pool = _SUPPORT

    base = random.choice(pool)
    return base.format(
        name=(name or "").strip() or "Ученик",
        grade=grade,
        score=score,
        total=total,
        answers=_answers_phrase(score),
        time=time_str or "—",
    )
