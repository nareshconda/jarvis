"""The whole Jarvis app in one window: the home page with all the apps, and every page behind it."""
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QShortcut
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import rules
from .box import shape_page
from .engine import Page
from .look import BG, TEXT, button
from .note import CANT, WHERE, Note
from .system import web


class Full(QWidget):
    changed, wants_settings = Signal(), Signal()
    to_small = Signal(object)                                   # the voice page goes back to the small window
    signed_in = Signal()

    def __init__(self, engine):
        super().__init__(None, Qt.Window)
        self.engine, self.settings, self.page = engine, engine.settings, None
        self.for_voice, self.signing, self.wanted = False, False, ""
        self.setWindowTitle("Jarvis")
        self.setWindowIcon(QIcon(web("icon.png")))
        self.setMinimumSize(420, 400)
        self.setStyleSheet(f"Full{{background:{BG}}}")
        self.setAttribute(Qt.WA_StyledBackground)
        self.view = QWebEngineView(self)
        self.bar = QWidget(self)
        self.bar.setFixedHeight(42)
        self.bar.setStyleSheet(f"background:{BG}")
        self.title = QLabel()
        self.title.setStyleSheet(f"color:{TEXT};font-size:14px;padding-left:6px")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(2)
        self.small = button("shrink", "Back to the small window", self.shrink, self.bar)
        for w in (button("home", "All apps", self.home, self.bar), button("back", "Back", lambda: self.view.back(), self.bar), button("again", "Load again", self.again, self.bar)):
            row.addWidget(w)
        row.addWidget(self.title, 1)
        row.addWidget(self.small)
        row.addWidget(button("gear", "Settings for this app", self.wants_settings.emit, self.bar))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.bar)
        lay.addWidget(self.view, 1)
        self.note = Note(self, False)
        self.note.again.connect(lambda: (engine.forgive(), self.again()))
        self.note.settings.connect(self.wants_settings.emit)
        self.back_timer = QTimer(self, singleShot=True)
        self.back_timer.timeout.connect(lambda: self.setWindowOpacity(1))
        for key, does in ((QKeySequence.Refresh, self.again), ("Alt+Left", self.view.back), ("Alt+Right", self.view.forward), ("Alt+Home", self.home), ("F11", lambda: self.whole_screen(not self.isFullScreen()))):
            QShortcut(QKeySequence(key), self, activated=does)
        self.take(Page(engine))

    def take(self, page):
        old, self.page = self.page, page
        page.owner = self
        page.setBackgroundColor(QColor(BG))
        self.view.setPage(page)
        if old:
            old.owner = None
            old.deleteLater()                                   # and with it its microphone
        self.moved(page.at())

    # ---- opening and closing ----

    def appear(self):
        if not self.isVisible():
            size = self.settings["window"]
            if size:
                self.resize(*size)
                self.show()
            else:
                self.resize(1280, 840)
                self.showMaximized()
        elif self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()
        self.changed.emit()

    def open_app(self):
        """From the application menu: the home page, or whatever was open."""
        if not self.isVisible():
            self.home()
        self.appear()

    def home(self): self.go(rules.home_page(self.settings["address"]))

    def visit(self, url):
        self.go(url)
        self.appear()

    def go(self, url):
        self.clear()
        self.wanted = url
        if url:
            self.page.load(QUrl(url))
        else:
            self.note.say(WHERE, False)
            self.view.hide()

    def again(self):
        broken = self.note.isVisibleTo(self)
        self.clear()
        self.go(self.wanted or rules.home_page(self.settings["address"])) if broken or self.page.at() in ("", "about:blank") else self.view.reload()

    def receive(self, page):
        """A conversation from the small window."""
        self.clear()
        shape_page(page, False)
        self.take(page)
        self.appear()

    def sign_in(self, page):
        self.for_voice = True
        self.receive(page)

    def shrink(self):
        page = self.page
        self.page = None
        self.take(Page(self.engine))
        self.hide()
        self.to_small.emit(page)
        self.changed.emit()

    def leave(self):
        self.take(Page(self.engine))
        self.for_voice = False
        self.clear()
        self.changed.emit()

    def closeEvent(self, e):
        if not self.isMinimized() and not self.isFullScreen():
            self.settings.save(window=None if self.isMaximized() else [self.width(), self.height()])
        QTimer.singleShot(0, self.leave)
        e.accept()

    # ---- the page ----

    def on_voice(self): return self.isVisible() and rules.is_voice(self.page.at(), self.settings["address"])

    def moved(self, url):
        voice, own = rules.is_voice(url, self.settings["address"]), rules.mine(url, self.settings["address"])
        self.small.setVisible(voice)
        self.title.setText("" if own or not url.startswith("http") else rules.origin(url).split("://", 1)[1])
        if rules.is_login(url, self.settings["address"]):
            self.signing = True
            self.title.setText("Sign in once. This app remembers it.")
        self.changed.emit()

    def loaded(self, ok):
        url, home = self.page.at(), self.settings["address"]
        if url in ("", "about:blank") and ok or not self.isVisible():
            return
        if not ok:
            if not self.engine.waiting() and (self.page.at() == self.wanted or not self.page.at().startswith("http")):
                self.view.hide()
                self.note.setGeometry(0, 42, self.width(), self.height() - 42)
                self.note.say("I stopped, because that certificate isn't trusted." if self.engine.refused else CANT if rules.mine(self.wanted, home) else "That page didn't open. Is its server on?")
            return
        if self.for_voice and rules.mine(url, home) and not rules.is_login(url, home):
            self.for_voice = self.signing = False               # signing in was only for the small window
            self.hide()
            self.leave()
            self.signed_in.emit()
        elif self.signing and rules.mine(url, home) and not rules.is_login(url, home):
            self.signing = False
            self.home()                                         # Jarvis itself goes to the chat after signing in
        elif rules.is_voice(url, home):
            shape_page(self.page, False)
        elif rules.mine(url, home):
            self.page.runJavaScript("window.jdDesk={v:1,mini:false};window.dispatchEvent(new Event('jddesk'))")

    def may_go(self, url): return True
    def broken(self): self.view.hide(); self.note.say("The page stopped working.")

    def whole_screen(self, on):
        self.bar.setVisible(not on)
        if on:
            self.was_max = self.isMaximized()
            self.showFullScreen()
        elif self.isFullScreen():
            self.showMaximized() if getattr(self, "was_max", True) else self.showNormal()

    def heard(self, line):
        got = rules.heard(line)
        if got and got[0] == "aside":
            self.setWindowOpacity(0)
            self.back_timer.start(max(200, got[1]))

    def clear(self):
        self.note.hide()
        self.view.show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.note.setGeometry(0, 42, self.width(), self.height() - 42)
