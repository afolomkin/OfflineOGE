"""Пробная сборка Nuitka: проверяет тулчейн, PySide6 и matplotlib."""

import sys


def main() -> int:
    import matplotlib

    matplotlib.use("QtAgg")
    import matplotlib.pyplot as plt
    import numpy as np
    from PySide6.QtWidgets import QApplication

    print("frozen:", getattr(sys, "frozen", False))
    print("compiled:", "__compiled__" in globals())
    print("qt:", QApplication)
    print("mpl:", matplotlib.__version__)
    print("sum:", float(np.arange(10).sum()))
    print("figure:", type(plt.figure()).__name__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
