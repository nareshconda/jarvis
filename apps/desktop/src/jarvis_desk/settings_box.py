from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout

from . import rules, screens
from .system import LINUX, WIN, install, run


class SettingsBox(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("Jarvis settings")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setMinimumWidth(520)
        self.address = QLineEdit(settings["address"], placeholderText="https://192.168.1.20:5446")
        self.problem = QLabel(wordWrap=True, styleSheet="color:#ff7a7a")
        self.problem.hide()
        self.hey = QCheckBox("Open when I say \u201cHey Jarvis\u201d", checked=settings["hey"])
        self.ease = QComboBox()
        self.ease.addItems(["Strict: fewer false starts", "Normal", "Easy: hears you more often"])
        self.ease.setCurrentIndex(settings["ease"])
        self.ease.setEnabled(settings["hey"])
        self.hey.toggled.connect(self.ease.setEnabled)
        self.login = QCheckBox("Start with the computer", checked=settings["login"])
        self.sounds = QCheckBox("Soft sounds when \u201cHey Jarvis\u201d is heard and when it closes by itself", checked=settings["sounds"])
        self.quiet = QSpinBox(minimum=0, maximum=600, singleStep=5, suffix=" seconds", specialValueText="Never", value=settings["quiet"])
        self.top = QSpinBox(minimum=0, maximum=200, suffix=" pixels", value=settings["top"])
        self.top.setToolTip("Only used when the desktop doesn't tell where the taskbar is.")
        self.gpu = QComboBox()
        self.gpu.addItems(["Normal", "All on the graphics card (smoothest, may stay black)", "Without the graphics card (no 3D)"])
        self.gpu.setCurrentIndex(("auto", "on", "off").index(settings["gpu"]))
        self.gpu.setToolTip("Normal uses the graphics card for 3D pages only. A change works after you quit Jarvis and open it again.")
        self.look = []
        looks = QVBoxLayout()
        looks.setSpacing(4)
        for name, words, on in screens.choices() if LINUX else ():           # only the helper for Linux PCs can look at a screen
            box = QCheckBox(words, checked=on)
            looks.addWidget(box)
            self.look.append((name, box))
        self.none = QLabel("Tick at least one screen.", styleSheet="color:#ff7a7a")
        self.none.hide()
        looks.addWidget(self.none)
        key = QPushButton("Set a keyboard shortcut\u2026")
        key.clicked.connect(self.shortcut)
        self.how = QLabel("In the window that opens, choose Add New, then Application, then Jarvis Voice, and press the keys you want.", wordWrap=True)
        if WIN:
            self.how.setText("Ctrl+Alt+J opens the small voice window. You can change that in the properties of Jarvis Voice in the Start menu.")
        f = QFormLayout()
        f.addRow("Jarvis address", self.address)
        f.addRow("", self.problem)
        f.addRow("", self.hey)
        f.addRow("How easily it hears you", self.ease)
        f.addRow("", QLabel("\u201cHey Jarvis\u201d is checked on this computer only. Nothing is recorded or sent.", wordWrap=True))
        f.addRow("", self.sounds)
        f.addRow("Close when quiet for", self.quiet)
        if LINUX:
            f.addRow("Jarvis may look at", looks)
            f.addRow("", QLabel("For questions about your screen and \u201cwatch my screen\u201d. Freefall isn\u2019t limited by this: it has to see where it works.", wordWrap=True))
            f.addRow("Space for the taskbar", self.top)
        f.addRow("", self.login)
        f.addRow("Drawing", self.gpu)
        if LINUX:
            f.addRow("", key)
        if LINUX or WIN:
            f.addRow("", self.how)
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        b.accepted.connect(self.keep)
        b.rejected.connect(self.reject)
        v = QVBoxLayout(self)
        v.addLayout(f)
        v.addWidget(b)

    def shortcut(self):
        run("systemsettings", "kcm_keys") or run("kcmshell6", "kcm_keys")

    def keep(self):
        try:
            address = rules.clean_address(self.address.text())
        except ValueError as e:
            self.problem.setText(str(e))
            self.problem.show()
            return
        look = [name for name, box in self.look if box.isChecked()]
        if self.look and not look:
            self.none.show()
            return
        if look:
            screens.choose(look)
        self.s.save(address=address, hey=self.hey.isChecked(), ease=self.ease.currentIndex(), login=self.login.isChecked(), sounds=self.sounds.isChecked(),
                    quiet=self.quiet.value(), top=self.top.value(), gpu=("auto", "on", "off")[self.gpu.currentIndex()], **({"no3d": False} if self.gpu.currentIndex() == 0 and self.s["gpu"] != "auto" else {}))
        install(self.s["login"])
        self.accept()
