
import os
import sys

os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.window=false")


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
            print("[update] пропущено: программа уже запущена")
            return None
    except Exception as exc:  # noqa: BLE001 — проверка не должна ломать запуск
        print(f"[update] проверка запущенных копий: {exc}")
    try:
        from app.core.self_update import run_startup_update

        return run_startup_update()
    except Exception as exc:  # noqa: BLE001 — обновление не должно ломать запуск
        print(f"[update] {exc}")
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
        print(f"[db_watchdog] не установлен: {exc}")


_fix_ssl_for_pyinstaller()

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
        print(f"[single_instance] стартовая блокировка: {exc}")

    result = _startup_update()
    if result is not None and result.restarted:
        # Новая версия уже запущена отдельным процессом.
        sys.exit(0)
    if result is not None and result.applied:
        # Файл заменён, но перезапуск не удался. Этот процесс работает на
        # старом коде и не должен подтверждать обновление за новый exe.
        os.environ["OFFLINEOGE_UPDATE_UNCONFIRMED"] = "1"

    from app.version import APP_VERSION

    from app.main_qt import main

    main(f"{APP_VERSION}")
