import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def start_ui(engine):

    app = QApplication(sys.argv)

    window = MainWindow(engine)

    window.show()

    sys.exit(
        app.exec()
    )