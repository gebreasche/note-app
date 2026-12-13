import multiprocessing
import sys

from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from vidgrab.gui import MainWindow, apply_theme
from vidgrab.manager import Manager, Settings
from vidgrab.paths import app_dir, data_dir


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    icon = app_dir() / "assets" / "icon.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    settings = Settings.load(data_dir() / "settings.json")
    apply_theme(settings.theme)
    win = MainWindow(settings, Manager(settings))
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    multiprocessing.freeze_support()  # needed for the book converter's helper process in the .exe
    main()
