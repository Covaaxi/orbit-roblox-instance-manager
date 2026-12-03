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


def main() -> int:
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
