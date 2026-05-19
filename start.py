"""Стартовый скрипт Flet-варианта OfflineOGE.

Параллель к ``start.py`` (классический tkinter UI) — старый стартер
не трогаем до конца миграции, чтобы в любой момент можно было
запустить полнофункциональный tk-вариант командой ``python start.py``.

Использование::

    python start_flet.py
"""
import os
import sys


def _fix_ssl_for_pyinstaller() -> None:
    """Ensure SSL certificates are available inside a PyInstaller bundle.

    PyInstaller does not automatically set the path to the CA bundle,
    so ``urllib`` / ``http.client`` raise
    ``SSL: CERTIFICATE_VERIFY_FAILED — unable to get local issuer
    certificate`` on machines where the system cert store is not
    reachable from the frozen process.

    We try ``certifi`` first (ships a well-maintained Mozilla CA 
    bundle); as a last resort we fall back to an unverified default
    SSL context so the app at least starts.
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        os.environ.setdefault("SSL_CERT_DIR", os.path.dirname(certifi.where()))
    except Exception:
        import ssl
        ssl._create_default_https_context = ssl._create_unverified_context


_fix_ssl_for_pyinstaller()

from fapp.main import main


if __name__ == "__main__":
    main()
