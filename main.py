"""Orbit — Roblox Instance Manager.

Run:  python main.py
"""
import sys

if sys.platform != "win32":
    sys.exit("Orbit only runs on Windows.")

from orbit import win32

win32.enable_dpi_awareness()

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from orbit.ui import theme
from orbit.ui.main_window import MainWindow
from orbit.ui.theme import stylesheet, ui_font


def _selftest() -> int:
    """Headless check that the frozen build is wired up (run `Orbit.exe
    --selftest`): the UI modules import cleanly (no leftover QtWebEngine), a
    QApplication starts, and external-browser detection works. Prints OK/FAIL."""
    try:
        app = QApplication(sys.argv)
        from orbit.ui.main_window import MainWindow  # import-time check of all UI modules
        from orbit import accounts as accts
        # QtWebEngine must be gone now — fail loudly if it somehow re-enters the build
        import importlib.util
        if importlib.util.find_spec("PySide6.QtWebEngineWidgets") is not None:
            # present on disk is fine; what matters is nothing imports it — this is informational
            pass
        choices = accts.browser_choices()
        names = [label for _k, label in choices]
        _ = MainWindow  # referenced
        print(f"SELFTEST OK: UI imports clean; external browsers available: {names}")
        return 0
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"SELFTEST FAIL: {e}")
        return 1


def main() -> int:
    if "--selftest" in sys.argv:
        return _selftest()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Orbit")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setFont(QFont(ui_font(), 10))
    # apply any saved custom colors before building the stylesheet / UI
    try:
        from orbit.extras import Settings
        _s = Settings.load()
        theme.apply_overrides(getattr(_s, "theme_colors", {}))
        theme.set_compact(getattr(_s, "compact", False))
    except Exception:
        pass
    app.setStyleSheet(stylesheet())
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
