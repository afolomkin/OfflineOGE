"""Стартовый скрипт Flet-варианта OfflineOGE.

Параллель к ``start.py`` (классический tkinter UI) — старый стартер
не трогаем до конца миграции, чтобы в любой момент можно было
запустить полнофункциональный tk-вариант командой ``python start.py``.

Использование::

    python start_flet.py
"""
from fapp.main import main


if __name__ == "__main__":
    main()
