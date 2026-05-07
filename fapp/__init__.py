"""Flet-based UI rewrite of OfflineOGE.

Параллельный пакет к ``app/``: тот же функционал, но UI на Flet.
``app/`` остаётся работающим как fallback и эталон.

Точка входа: ``python start_flet.py`` (или ``python -m fapp.main``).
История миграции: ``HISTORY.md`` в корне репозитория.
"""

# Импорт ниже устанавливает мёнки-патч на кодер Flet/msgpack так, чтобы
# Python-`set` (например, в `ft.SegmentedButton.selected`) не валил
# `page.update()` ошибкой ``can not serialize 'set' object``. Делаем это
# на самом верхнем уровне пакета, до любого `import flet`-зависимого
# кода в `fapp.*`, чтобы патч успел встать ДО первого `page.update()`.
from fapp import _flet_compat as _flet_compat  # noqa: F401  (side-effect import)
