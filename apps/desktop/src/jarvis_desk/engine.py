"""The browser engine both windows share: who may be visited, the microphone and the certificates."""
import hashlib

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEnginePermission, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWidgets import QMessageBox

from . import rules
from .system import data, open_link


class Page(QWebEnginePage):
    """One page. It can move from the small window to the full one without losing the conversation: owner is the window it's in now."""
    def __init__(self, engine):
        super().__init__(engine.profile, engine)
        self.engine, self.owner = engine, None
        self.loadFinished.connect(lambda ok: self.owner and self.owner.loaded(ok))
        self.urlChanged.connect(lambda u: self.owner and self.owner.moved(u.toString()))
        self.renderProcessTerminated.connect(lambda *_: self.owner and self.owner.broken())
        self.fullScreenRequested.connect(lambda r: (r.accept(), self.owner and self.owner.whole_screen(r.toggleOn())))
        self.permissionRequested.connect(self.permission)
        self.certificateError.connect(engine.certificate)

    @property
    def home(self): return self.engine.settings["address"]
    def at(self): return self.url().toString()

    def javaScriptConsoleMessage(self, level, text, line, source):
        if text.startswith("jd:") and self.owner and rules.mine(self.at(), self.home):
            self.owner.heard(text)

    def acceptNavigationRequest(self, url, kind, main_frame):
        u = url.toString()
        if not main_frame or u == "about:blank" or not self.owner:
            return True
        if rules.family(u, self.home):
            return self.owner.may_go(u)
        if kind == QWebEnginePage.NavigationType.NavigationTypeLinkClicked or url.scheme() not in ("http", "https"):
            self.engine.outside(url)                            # everything else belongs in the normal browser
            return False
        return self.owner.may_go(u)                             # a sign-in page somewhere else may send you back and forth

    def createWindow(self, kind):
        p = QWebEnginePage(self.profile(), self)                # a tile or link that wants a new window: see where it goes first

        def go(url):
            if url.toString() in ("", "about:blank"):
                return
            if rules.family(url.toString(), self.home):
                self.engine.visit.emit(url.toString())
            else:
                self.engine.outside(url)
            p.deleteLater()
        p.urlChanged.connect(go)
        p.certificateError.connect(self.engine.certificate)
        return p

    def permission(self, p):
        own = bool(self.home) and rules.origin(p.origin().toString()) == rules.origin(self.home)
        if own and self.owner and self.owner.isVisible() and p.permissionType() in (QWebEnginePermission.PermissionType.MediaAudioCapture, QWebEnginePermission.PermissionType.ClipboardReadWrite):
            p.grant()
        else:
            p.deny()


class Engine(QObject):
    visit, saved = Signal(str), Signal(str)                     # open this in the full window; this file was downloaded

    def __init__(self, settings):
        super().__init__()
        self.settings, self.asking, self.refused = settings, {}, set()
        self.profile = QWebEngineProfile("jarvis", self)        # keeps you signed in
        self.profile.setPersistentStoragePath(data() + "/web")
        self.profile.setCachePath(data() + "/web-cache")
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.profile.downloadRequested.connect(self.download)
        s, a = self.profile.settings(), QWebEngineSettings.WebAttribute
        for what, on in ((a.PlaybackRequiresUserGesture, False), (a.ErrorPageEnabled, False), (a.ScreenCaptureEnabled, False), (a.LocalContentCanAccessRemoteUrls, False), (a.FullScreenSupportEnabled, True), (a.JavascriptCanOpenWindows, True)):
            s.setAttribute(what, on)

    def outside(self, url):
        if url.scheme() in ("http", "https", "mailto"):
            open_link(url.toString())

    def download(self, d):
        d.stateChanged.connect(lambda st: st == QWebEngineDownloadRequest.DownloadState.DownloadCompleted and self.saved.emit(d.downloadFileName()))
        d.accept()

    # ---- certificates your own servers made themselves ----

    def certificate(self, error):
        url, home = error.url().toString().replace("wss://", "https://", 1), self.settings["address"]
        chain = error.certificateChain()
        if not rules.family(url, home) or not error.isOverridable() or not chain:
            error.rejectCertificate()
            return
        mark, where = hashlib.sha256(bytes(chain[0].toDer())).hexdigest(), rules.origin(url)
        known = self.settings["certs"].get(where)
        if known == mark:
            error.acceptCertificate()
        elif (where, mark) in self.refused:
            error.rejectCertificate()
        else:
            error.defer()
            waiting = self.asking.setdefault((where, mark), [])
            waiting.append(error)
            if len(waiting) == 1:                               # several requests at once are one question
                QTimer.singleShot(300, lambda: self.ask(mark, where, bool(known)))

    def ask(self, mark, where, changed):
        own = where == rules.origin(self.settings["address"])
        m = QMessageBox(QMessageBox.Warning if changed else QMessageBox.Question, "Jarvis",
                        "This certificate has changed." if changed else "Is this your Jarvis?" if own else "Is this one of your own servers?")
        m.setWindowFlag(Qt.WindowStaysOnTopHint)
        m.setInformativeText(("If you didn't renew it yourself, choose No.\n\n" if changed else "It uses a certificate it made itself, so nobody else can vouch for it. Choose Yes if you are at home and this is your own server. You won't be asked again.\n\n")
                             + f"{where}\n\nFingerprint:\n" + " ".join(mark[i:i + 4].upper() for i in range(0, 64, 4)))
        yes, no = m.addButton("Yes, it's mine", QMessageBox.AcceptRole), m.addButton("No", QMessageBox.RejectRole)
        m.setDefaultButton(no)
        self.question = m                                       # not waited for here: the page's engine doesn't like being held up

        def answered(*_):
            ok = m.clickedButton() is yes
            if ok:
                self.settings.save(certs={**self.settings["certs"], where: mark})
            else:
                self.refused.add((where, mark))
            for e in self.asking.pop((where, mark), []):
                e.acceptCertificate() if ok else e.rejectCertificate()
        m.finished.connect(answered)
        m.show()
        m.raise_()
        m.activateWindow()

    def waiting(self): return bool(self.asking)
    def forgive(self): self.refused.clear()                     # "Try again" may ask again
