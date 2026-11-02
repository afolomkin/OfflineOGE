#Пропала раскраска по номеру компьютера!
#Доделать импорт варианта!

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


_fix_ssl_for_pyinstaller()

from app.main_qt import main


ver = "4.0.0-031126ai"

if __name__ == "__main__":
    main(ver)
