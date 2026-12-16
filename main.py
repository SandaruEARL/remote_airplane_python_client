import sys
from PySide6.QtWidgets import QApplication
from controller import Controller
from model import AppModel
from views.main_window import MainWindow

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    model = AppModel()
    view = MainWindow(model)
    controller = Controller(model, view)
    view.show()
    controller.start()
    sys.exit(app.exec())
