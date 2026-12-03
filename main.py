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

from orbit.ui.main_window import MainWindow
from orbit.ui.theme import stylesheet, ui_font


def _selftest() -> int:
    """Headless check that the bundled QtWebEngine can actually start its
    Chromium process (run `Orbit.exe --selftest`). Prints OK/FAIL and exits."""
    from PySide6.QtCore import QTimer, QUrl
    app = QApplication(sys.argv)
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView
    except Exception as e:
        print(f"SELFTEST FAIL: QtWebEngine import failed: {e}")
        return 2
    view = QWebEngineView()
    result = {"ok": False}

    def done(ok):
        result["ok"] = ok
        app.quit()

    view.loadFinished.connect(done)
    view.setHtml("<h1>orbit</h1>", QUrl("https://local.test/"))
    QTimer.singleShot(15000, app.quit)
    app.exec()
    if result["ok"]:
        print("SELFTEST OK: QtWebEngine rendered a page")
        return 0
    print("SELFTEST FAIL: QtWebEngine did not finish loading")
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
    app.setStyleSheet(stylesheet())
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
