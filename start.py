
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
        from app.core.self_update import run_startup_update

        return run_startup_update()
    except Exception as exc:  # noqa: BLE001 — обновление не должно ломать запуск
        print(f"[update] {exc}")
        return None


_fix_ssl_for_pyinstaller()

if __name__ == "__main__":
    code = _run_self_check(sys.argv)
    if code is not None:
        sys.exit(code)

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
