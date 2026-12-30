"""Источник обновления программы: общая папка или интернет.

Настройка лежит в общей базе (таблица ``settings``), а не в файле рядом с
программой: обновление настраивает администратор, и его выбор должен
действовать на всех компьютерах сразу. Ученические ПК ничего не скачивают
сами — они, как и раньше, берут готовую сборку из
``<данные>/update/program``.

Интернет-режим нужен только администратору: он жмёт «Скачать сейчас», и
:mod:`app.core.remote_update` кладёт свежую сборку в ту же общую папку.
Дальше всё идёт старым путём — на уроке публиковать ничего не нужно.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.core import settings_repo

#: Ключи таблицы ``settings``.
KEY_MODE = "update_source_mode"
KEY_URL = "update_source_url"

MODE_LOCAL = "local"
MODE_INTERNET = "internet"

DEFAULT_MODE = MODE_LOCAL

#: Папка школы на Яндекс Диске: сюда администратор кладёт архив и манифест.
#: Подставлен по умолчанию, чтобы ссылку не приходилось искать заново.
DEFAULT_URL = "https://disk.yandex.ru/d/gfOPIxvYT9V8qA"

#: Наибольшая длина ссылки, которую имеет смысл хранить.
MAX_URL_LENGTH = 500


@dataclass(frozen=True)
class UpdateSource:
    """Выбранный источник обновления."""

    mode: str = MODE_LOCAL
    url: str = ""

    @property
    def is_internet(self) -> bool:
        return self.mode == MODE_INTERNET

    @property
    def mode_label(self) -> str:
        return "Интернет" if self.is_internet else "Локальная папка"


def normalize_mode(value: object) -> str:
    """Приводит режим к известному значению; мусор — локальная папка."""
    text = str(value or "").strip().lower()
    return MODE_INTERNET if text == MODE_INTERNET else MODE_LOCAL


def normalize_url(value: object) -> str:
    """Проверяет ссылку: только https и только Яндекс Диск.

    Пустая строка допустима: пользователь может переключить режим и
    вставить ссылку позже. Ошибка формата — ``ValueError`` с понятным
    текстом, его показывает окно настроек.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) > MAX_URL_LENGTH:
        raise ValueError("Ссылка слишком длинная.")
    parts = urlsplit(text)
    if parts.scheme.lower() != "https" or not parts.netloc:
        raise ValueError("Ссылка должна начинаться с https://")
    host = (parts.hostname or "").lower()
    allowed = ("disk.yandex.ru", "disk.yandex.com", "yadi.sk")
    if not any(host == item or host.endswith("." + item) for item in allowed):
        raise ValueError(
            "Ссылка должна вести на публичную папку Яндекс Диска "
            "(https://disk.yandex.ru/d/…)."
        )
    return text


def read_source(base_path: str) -> UpdateSource:
    """Читает настройку из общей базы; при ошибке — локальная папка."""
    if not base_path:
        return UpdateSource()
    try:
        values = settings_repo.get_settings(
            base_path, (KEY_MODE, KEY_URL)
        )
    except Exception:
        return UpdateSource()
    try:
        url = normalize_url(values.get(KEY_URL))
    except ValueError:
        url = ""
    return UpdateSource(mode=normalize_mode(values.get(KEY_MODE)), url=url)


def values_for_save(mode: object, url: object) -> dict[str, str]:
    """Готовит ключи для записи в настройки; проверяет ссылку."""
    return {
        KEY_MODE: normalize_mode(mode),
        KEY_URL: normalize_url(url),
    }


def source_program_folder(data_dir: str) -> str:
    """Куда администратор складывает скачанную сборку."""
    return os.path.join(
        os.path.abspath(str(data_dir or "")), "update", "program"
    )


__all__ = [
    "DEFAULT_MODE",
    "DEFAULT_URL",
    "KEY_MODE",
    "KEY_URL",
    "MODE_INTERNET",
    "MODE_LOCAL",
    "UpdateSource",
    "normalize_mode",
    "normalize_url",
    "read_source",
    "source_program_folder",
    "values_for_save",
]
