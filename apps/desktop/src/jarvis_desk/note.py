"""The message that covers a page when something is wrong."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .look import CARD, CYAN, TEXT


class Note(QWidget):
    again, settings = Signal(), Signal()

    def __init__(self, parent, round_):
        super().__init__(parent)
        self.setObjectName("note")
        self.setAttribute(Qt.WA_StyledBackground)
        edge = "border-radius:22px;border:1px solid #24414f" if round_ else ""
        self.setStyleSheet(f"#note{{background:{CARD};{edge}}} QLabel{{color:{TEXT};font-size:15px}}"
                           f"QPushButton{{background:{CYAN};color:#00202a;border:0;border-radius:18px;padding:9px 20px;font-size:14px}} QPushButton[plain=true]{{background:#12222c;color:{TEXT}}}")
        n, r = QVBoxLayout(self), QHBoxLayout()
        n.setContentsMargins(24, 40, 24, 18)
        self.words = QLabel(alignment=Qt.AlignCenter, wordWrap=True)
        self.retry, more = QPushButton("Try again"), QPushButton("Settings")
        more.setProperty("plain", True)
        self.retry.clicked.connect(self.again.emit)
        more.clicked.connect(self.settings.emit)
        r.addStretch()
        r.addWidget(self.retry)
        r.addWidget(more)
        r.addStretch()
        if round_:
            n.addWidget(self.words, 1)
        else:
            n.addStretch()
            n.addWidget(self.words)
            n.addSpacing(14)
        n.addLayout(r)
        if not round_:
            n.addStretch()
        self.hide()

    def say(self, text, again=True):
        self.words.setText(text)
        self.retry.setVisible(again)
        self.show()
        self.raise_()


CANT = "I can't reach Jarvis. Is the server on, and are you at home or on your VPN?"
WHERE = "Where is Jarvis? Type its address in Settings."
