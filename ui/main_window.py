from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QTextEdit,
    QLineEdit,
    QPushButton
)


class MainWindow(QMainWindow):

    def __init__(self, engine):
        super().__init__()

        self.engine = engine

        self.setWindowTitle("PROJECT JARVIS")
        self.resize(900, 600)

        self.setup_ui()


    def setup_ui(self):

        container = QWidget()
        layout = QVBoxLayout()


        self.chat = QTextEdit()
        self.chat.setReadOnly(True)


        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText(
            "Type your message..."
        )


        self.send_button = QPushButton("Send")

        self.send_button.clicked.connect(
            self.send_message
        )


        layout.addWidget(self.chat)
        layout.addWidget(self.input_box)
        layout.addWidget(self.send_button)


        container.setLayout(layout)

        self.setCentralWidget(container)



    def send_message(self):

        message = self.input_box.text()

        if message:

            self.chat.append(
                f"You: {message}"
            )


            # Temporary response
            response = self.engine.chat(
                message
            )


            self.chat.append(
                f"Jarvis: {response}"
            )


            self.input_box.clear()