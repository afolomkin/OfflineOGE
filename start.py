
import os
import sys

os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.window=false")


def _say(text: str) -> None:
    """Печатает служебную строку, не падая в сборке без консоли.

    У оконного exe ``sys.stdout`` бывает ``None`` или уже закрытым: обычный
    ``print`` тогда бросает исключение прямо посреди запуска. Если печатать
    некуда, строка уходит в журнал ошибок.
    """
    try:
        print(text)
        return
    except Exception:  # noqa: BLE001 — печать не должна мешать запуску
        pass
    try:
        from app.core import error_log

        error_log.write(text)
    except Exception:  # noqa: BLE001 — журнал тоже может быть недоступен
        pass


def _fix_ssl_for_pyinstaller() -> None:
    if not getattr(sys, "frozen", False):
        return
    try:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        os.environ.setdefault("SSL_CERT_DIR", os.path.dirname(certifi.where()))
    except Exception:
        import ssl
        ssl._create_default_https_context = ssl._create_unverified_context


def _run_self_check(argv: list[str]) -> int | None:
    """``--self-check <файл>``: сообщает сборку и завершается.

    Так обновление проверяет скачанный exe до подмены рабочего файла.
    У windowed-сборки нет консоли, поэтому результат пишется в файл.
    """
    if len(argv) < 3 or argv[1] != "--self-check":
        return None
    from app.version import APP_BUILD, APP_VERSION

    try:
        with open(argv[2], "w", encoding="utf-8", newline="\n") as stream:
            stream.write(f"BUILD={APP_BUILD}\nVERSION={APP_VERSION}\n")
    except OSError:
        return 2
    return 0


def _startup_update():
    """Проверяет обновление до импорта Qt. Сбой не мешает запуску."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        # Не обновляем файлы под работающей копией: второй запуск сначала
        # предложит закрыть старые окна, а потом уже можно обновляться.
        from app.core.single_instance import update_would_conflict

        if update_would_conflict():
            _say("[update] пропущено: программа уже запущена")
            return None 
    except Exception as exc:  # noqa: BLE001 — проверка не должна ломать запуск
        _say(f"[update] проверка запущенных копий: {exc}")
    try:
        from app.core.update_flow import run

        return run()
    except Exception as exc:  # noqa: BLE001 — обновление не должно ломать запуск
        _say(f"[update] {exc}")
        return None


def _install_db_watchdog() -> None:
    """Ставит сторож базы до первого соединения с SQLite.

    На сетевой папке зависший ``commit()`` иначе держит блокировку до
    перезагрузки компьютера. Сторож завершает только зависшую копию.
    """
    try:
        from app.core import db_guard

        db_guard.install()
    except Exception as exc:  # noqa: BLE001 — сторож не должен мешать запуску
        _say(f"[db_watchdog] не установлен: {exc}")


def _install_error_log() -> None:
    """Ставит журнал ошибок до импорта Qt и сетевых проверок.

    Сборка идёт без консоли: без журнала исключение при старте теряется
    целиком, и понять причину «программа не открылась» невозможно.
    """
    from app.core import error_log

    error_log.install()


_fix_ssl_for_pyinstaller()

# Журнал ставится сразу после настройки SSL и до любых проверок: всё, что
# упадёт дальше, останется в файле, а не исчезнет в пустом stdout.
try:
    _install_error_log()
except Exception as exc:  # noqa: BLE001 — сбой журнала не мешает запуску
    _say(f"[error_log] не установлен: {exc}")

if __name__ == "__main__":
    code = _run_self_check(sys.argv)
    if code is not None:
        sys.exit(code)

    _install_db_watchdog()

    try:
        # Занимает стартовый слот до проверки обновления: два одновременных
        # запуска не должны обновлять файлы и регистрироваться наперегонки.
        from app.core.single_instance import begin_startup

        begin_startup()
    except Exception as exc:  # noqa: BLE001 — не мешаем запуску
        _say(f"[single_instance] стартовая блокировка: {exc}")

    result = _startup_update()
    if result is not None and result.restarted:
        # Файлы заменяет отдельный скрипт, он же запустит программу заново.
        sys.exit(0)

    from app.version import APP_VERSION

    from app.main_qt import main

    code = main(f"{APP_VERSION}")
    sys.exit(0 if code is None else code)
