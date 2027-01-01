"""The small voice window at the top right."""
import json
import time

from PySide6.QtCore import QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import chime, rules
from .engine import Page
from .look import CARD, button
from .note import CANT, WHERE, Note
from .system import LINUX, web


def shape_page(page, small):
    """Jarvis's own voice page, laid out for the small window or left as it is."""
    with open(web("page.js"), encoding="utf-8") as f, open(web("mini.css"), encoding="utf-8") as c:
        page.runJavaScript(f"({f.read().split('*/', 1)[1].strip()})({json.dumps(small)},{json.dumps(c.read())})")


class Grip(QWidget):
    """The empty part at the top of the small window. Drag it to move the window."""
    def __init__(self, box):
        super().__init__(box)
        self.box, self.start = box, None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to move. Double-click to put it back at the top right.")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.start = e.globalPosition().toPoint() - self.box.geometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.start is not None:
            self.box.setGeometry(QRect(e.globalPosition().toPoint() - self.start, self.box.size()))

    def mouseReleaseEvent(self, e):
        if self.start is not None:
            self.start = None
            self.box.dropped()

    def mouseDoubleClickEvent(self, e):
        self.start = None
        self.box.settings.save(moved=None)
        self.box.fit()


class Box(QWidget):
    changed, wants_settings = Signal(), Signal()
    to_full = Signal(object)                                    # the page, with the conversation in it
    sign_in = Signal(object)

    def __init__(self, engine):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.engine, self.settings = engine, engine.settings
        self.extra = self.work = 0
        self.live = self.ready = self.woken = False
        self.pulse, self.quiet_since = "", 0.0
        self.setWindowTitle("Jarvis voice")
        self.setWindowIcon(QIcon(web("icon.png")))
        self.setAttribute(Qt.WA_ShowWithoutActivating)          # never takes the keyboard away from a game or a document
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.page = None
        self.take(Page(engine))
        self.grip = Grip(self)
        self.corner = [button("close", "Close", self.leave, self), button("expand", "Open in the full Jarvis app", self.expand, self),
                       *([button("screen", "What's on my screen?", lambda: self.ask("What's on my screen?"), self)] if LINUX else []), button("gear", "Settings", self.wants_settings.emit, self)]
        self.note = Note(self, True)
        self.note.again.connect(lambda: (engine.forgive(), self.load()))
        self.note.settings.connect(self.wants_settings.emit)
        self.clock = QTimer(self, interval=2000)
        self.clock.timeout.connect(self.check_quiet)
        self.back = QTimer(self, singleShot=True)
        self.back.timeout.connect(lambda: self.setWindowOpacity(1))
        self.fit()

    def take(self, page):
        old, self.page = self.page, page
        page.owner = self
        page.setBackgroundColor(QColor(0, 0, 0, 0))
        self.view.setPage(page)
        if old:
            old.owner = None
            old.deleteLater()

    def give(self):
        """Hands its page to the full window and gets an empty one back."""
        page, self.page = self.page, None
        self.take(Page(self.engine))
        self.gone()
        return page

    # ---- how it looks ----

    def arrange(self):
        tools = not self.work
        for i, b in enumerate(self.corner):
            b.setVisible(tools)
            b.move(self.width() - 42 - i * 35, 10)
        self.grip.setVisible(tools)
        self.grip.setGeometry(100, 0, max(0, self.width() - 250), 46)
        self.note.setGeometry(self.rect())
        for w in (self.note, self.grip, *self.corner):
            w.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()

    def paintEvent(self, e):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(CARD))
        g.drawRoundedRect(QRectF(self.rect()), 22, 22)

    def fit(self):
        h = self.work or (290 if self.note.isVisibleTo(self) else rules.HEIGHT + self.extra)
        s = QGuiApplication.primaryScreen()
        r = lambda q: (q.x(), q.y(), q.width(), q.height())
        self.setFixedSize(rules.WIDTH, h)
        self.setGeometry(*rules.place(r(s.geometry()), r(s.availableGeometry()), (rules.WIDTH, h), self.settings["top"], self.settings["moved"]), rules.WIDTH, h)

    def dropped(self):
        s, g = QGuiApplication.primaryScreen().geometry(), self.geometry()
        self.settings.save(moved=[s.x() + s.width() - g.x() - g.width(), g.y() - s.y()])

    # ---- opening and closing ----

    def talk(self, woken=False, page=None):
        """The voice button, a key or "Hey Jarvis". page: a conversation that comes back from the full window."""
        self.woken, self.quiet_since = woken, time.monotonic()
        fresh = not self.live
        self.live = True
        if page:
            self.take(page)
            self.ready = True
            self.view.show()
            shape_page(page, True)
        self.fit()
        self.show()
        self.raise_()
        self.clock.start()
        self.changed.emit()
        if fresh and not page:
            self.load()
        elif self.ready:
            self.listen()

    def expand(self):
        if self.ready and rules.is_voice(self.page.at(), self.settings["address"]):
            self.to_full.emit(self.give())
        else:
            self.leave()
            self.engine.visit.emit(self.settings["address"])

    def gone(self):
        self.live = self.ready = False
        self.extra = self.work = 0
        self.clock.stop()
        self.back.stop()
        self.hide()
        self.setWindowOpacity(1)
        self.clear()
        self.changed.emit()

    def leave(self):
        """Closed: the page goes, and with it the microphone."""
        if self.live or self.isVisible():
            self.page.load(QUrl("about:blank"))
            self.gone()

    def closeEvent(self, e):
        self.leave()
        e.accept()

    # ---- the page ----

    def load(self):
        self.clear()
        self.ready, self.pulse = False, ""
        self.extra = self.work = 0
        self.fit()
        if self.settings["address"]:
            self.page.load(QUrl(self.settings["address"]))
        else:
            self.say(WHERE, False)

    def loaded(self, ok):
        url, home = self.page.at(), self.settings["address"]
        if not self.live or url == "about:blank":
            return
        if not ok:
            if not self.engine.waiting():
                self.say("I stopped, because that certificate isn't trusted." if self.engine.refused else CANT)
        elif rules.is_login(url, home):
            self.sign_in.emit(self.give())
        elif rules.is_voice(url, home):
            self.ready = True
            shape_page(self.page, True)
            self.listen()

    def moved(self, url): pass
    def whole_screen(self, on): pass
    def broken(self): self.say("The page stopped working.")

    def may_go(self, url):
        """Only the voice page fits in here. Everything else opens in the full window."""
        home = self.settings["address"]
        if rules.is_voice(url, home) or rules.is_login(url, home) or not self.ready:
            return True
        QTimer.singleShot(0, lambda: (self.leave(), self.engine.visit.emit(url)))
        return False

    def listen(self):
        if self.woken and self.settings["sounds"]:
            chime.play(False)
        self.woken = False
        with open(web("listen.js"), encoding="utf-8") as f:
            self.page.runJavaScript(f.read())

    def ask(self, text):
        """As if you had typed it."""
        self.quiet_since = time.monotonic()
        self.page.runJavaScript("(function(t){var i=document.getElementById('textInput'),f=document.getElementById('textForm');if(i&&f){i.value=t;f.requestSubmit()}})(%s)" % json.dumps(text))

    def heard(self, line):
        got = rules.heard(line)
        if not got or not self.live:
            return
        what, n = got
        if what == "aside":                                     # out of the picture while the screen is captured
            self.setWindowOpacity(0)
            self.back.start(max(200, n))
            return
        self.extra, self.work = (n, 0) if what == "size" else (self.extra, max(60, n))
        self.fit()
        self.arrange()

    def say(self, text, again=True):
        if self.live:
            self.view.hide()
            self.note.say(text, again)
            self.fit()
            self.arrange()

    def clear(self):
        if self.note.isVisibleTo(self):
            self.note.hide()
            self.view.show()
            self.fit()

    # ---- closing by itself ----

    def check_quiet(self):
        if self.ready:
            self.page.runJavaScript("(function(){var f=document.getElementById('feed'),s=document.getElementById('stateBadge');return (f?f.textContent.length:0)+'|'+(s?s.dataset.state:'')})()", self.quiet)

    def quiet(self, pulse):
        now = time.monotonic()
        if pulse != self.pulse or self.underMouse() or rules.busy(pulse):
            self.pulse, self.quiet_since = pulse, now
        elif self.live and rules.quiet_too_long(now, self.quiet_since, self.settings["quiet"], True, bool(self.work), pulse):
            if self.settings["sounds"]:
                chime.play(True)
            self.leave()
