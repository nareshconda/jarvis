import getpass
import os
import signal
import struct
import sys
import time

from jarvis_desk import rules
from jarvis_desk.system import ID, LINUX, MAC, VOICE, Settings, install, web

ORDERS = ("--home", "--toggle", "--show", "--full", "--hidden", "--settings", "--quit")
HELP = f"""Jarvis for the desktop {rules.VERSION}

  --home       open the Jarvis app with all its pages (also without any option)
  --toggle     open the small voice window and listen, or close it
  --show       open the small voice window
  --hidden     start in the background, ready for "Hey Jarvis" and the tray icon
  --settings   open the settings
  --quit       stop Jarvis completely
"""


def say(text): print(time.strftime("%d %b %H:%M:%S ") + text, file=sys.stderr, flush=True)


def main():
    order = next((a for a in sys.argv[1:] if a.startswith("--")), "--home")
    if order == "--version":
        print(rules.VERSION)
        return 0
    if order not in ORDERS:
        print(HELP)
        return 0 if order == "--help" else 2
    if LINUX and not os.environ.get("DISPLAY") and not os.environ.get("QT_QPA_PLATFORM"):
        print("Jarvis needs XWayland, which most Linux desktops have on by default. DISPLAY isn't set.", file=sys.stderr)
        return 1
    return start(order)


def asked(name, order, patience=8):
    """Gives an order to the copy that is already running. Its answer, b"" when it has none, or None when nobody is there."""
    from PySide6.QtNetwork import QLocalSocket
    other = QLocalSocket()
    other.connectToServer(name)
    if not other.waitForConnected(400):
        return None
    other.write(order.encode())
    other.flush()
    said, until = b"", time.monotonic() + patience
    while time.monotonic() < until and b"\n" not in said:
        other.waitForReadyRead(200)
        said += bytes(other.readAll())
        if other.state() != QLocalSocket.LocalSocketState.ConnectedState:
            break
    return said


def running_elsewhere(name, order):
    """The same as running() below for Windows and macOS. Another version is asked to stop, never forced."""
    said = asked(name, order)
    if said is None:
        return False
    if said in (b"", f"ok {rules.VERSION}\n".encode()):
        return True
    say("Replacing a copy that is another version")
    asked(name, "--quit", 2)
    for _ in range(40):
        time.sleep(0.1)
        if asked(name, "--hidden", 0.5) is None:
            return False
    return True


def running(name, order):
    """Is Jarvis already running? Then it does what was asked. A copy that doesn't answer, or another version, makes room for this one."""
    import socket

    from PySide6.QtNetwork import QLocalSocket
    other = QLocalSocket()
    other.connectToServer(name)
    if not other.waitForConnected(400):
        return False
    try:
        with socket.fromfd(int(other.socketDescriptor()), socket.AF_UNIX, socket.SOCK_STREAM) as s:
            pid = struct.unpack("3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            ours = b"jarvis" in f.read().lower()
    except (OSError, ValueError):
        pid, ours = 0, False
    other.write(order.encode())
    other.flush()
    said, until = b"", time.monotonic() + 8                     # it may be starting up itself
    while time.monotonic() < until and b"\n" not in said:
        other.waitForReadyRead(200)
        said += bytes(other.readAll())
        if other.state() != QLocalSocket.LocalSocketState.ConnectedState:
            break
    if said == f"ok {rules.VERSION}\n".encode() or not ours or pid == os.getpid():
        return True
    say(f"Replacing a copy that is {'another version' if said else 'older or stuck'} (process {pid})")
    for sig, wait in ((signal.SIGTERM, 4), (signal.SIGKILL, 2)):
        try:
            os.kill(pid, sig)
        except OSError:
            break
        end = time.monotonic() + wait
        while time.monotonic() < end and os.path.exists(f"/proc/{pid}"):
            time.sleep(0.1)
        if not os.path.exists(f"/proc/{pid}"):
            break
    return False


def start(order):
    settings = Settings()
    if LINUX:                                                   # a Wayland window can't choose its own place, so the small box could never sit at the top right. Through XWayland it can.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, Signal
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtNetwork import QLocalServer

    name = f"{ID}-{getpass.getuser()}"
    probe = QCoreApplication([sys.argv[0]])
    if (running if LINUX else running_elsewhere)(name, order) or order == "--quit":
        return 0
    probe.shutdown()

    flags = ["--autoplay-policy=no-user-gesture-required"]
    if os.environ.pop("JARVIS_DESK_SAFE", ""):                   # AppRun saw it crash right after the start
        settings.save(gpu="auto" if settings["gpu"] == "auto" else "off", no3d=True)
    if settings["gpu"] == "on":
        flags.append("--ignore-gpu-blocklist")
    elif not LINUX:
        flags += ["--disable-gpu"] if settings["gpu"] == "off" or settings["no3d"] else []
    else:
        os.environ["QT_QUICK_BACKEND"] = "software"             # the windows are drawn without the card: some drivers only show black
        flags += ["--disable-gpu"] if settings["gpu"] == "off" or settings["no3d"] else ["--disable-gpu-compositing", "--ignore-gpu-blocklist", "--use-gl=angle", "--use-angle=gl"]
    say(f"Jarvis {rules.VERSION} starts, {order}, drawing: {settings['gpu']}{', no 3D' if settings['no3d'] else ''}")
    if os.environ.get("JARVIS_DESK_TEST_CRASH") and not settings["no3d"]:
        os.abort()
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(flags + os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split())

    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    import PySide6.QtWebEngineWidgets                           # noqa: F401 - has to come before the application

    app = QApplication([sys.argv[0]])
    app.setApplicationName(ID)
    app.setApplicationDisplayName("Jarvis")
    app.setQuitOnLastWindowClosed(False)
    began = time.monotonic()
    if MAC:                                                     # a click on the icon in the Dock
        app.applicationStateChanged.connect(lambda st: st == Qt.ApplicationState.ApplicationActive and not any(w.isVisible() for w in app.topLevelWidgets()) and (order != "--hidden" or time.monotonic() - began > 5) and full.open_app())
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)

    from jarvis_desk.box import Box
    from jarvis_desk.engine import Engine
    from jarvis_desk.full import Full
    from jarvis_desk.settings_box import SettingsBox
    from jarvis_desk.wake import Wake

    class Ears(QObject):
        heard, trouble = Signal(), Signal(str)                  # from the listening thread to the window

    engine, ears = Engine(settings), Ears()
    QGuiApplication.setDesktopFileName(VOICE)                   # so each window lights up its own icon in the taskbar
    box = Box(engine)
    box.winId()
    QGuiApplication.setDesktopFileName(ID)
    full = Full(engine)
    full.winId()
    icon = QIcon(web("icon.png"))
    tray = QSystemTrayIcon(icon)
    menu = QMenu()
    state = {"wake": None, "dialog": None}

    # ---- "Hey Jarvis" ----

    def rest():
        """It stays quiet while Jarvis itself has the microphone."""
        w = state["wake"]
        if w and (box.live or full.on_voice()):
            w.rest(True)
        elif w:
            QTimer.singleShot(700, lambda: state["wake"] and not (box.live or full.on_voice()) and state["wake"].rest(False))

    def wake_up():
        if state["wake"]:
            state["wake"].close()
            state["wake"] = None
        if settings["hey"]:
            state["wake"] = w = Wake(settings["ease"], ears.heard.emit, ears.trouble.emit)
            w.rest(box.live or full.on_voice())
            w.start()
        tray.setToolTip("Jarvis: say \u201cHey Jarvis\u201d or click" if settings["hey"] else "Jarvis: click to talk")
        hey.setChecked(settings["hey"])

    # ---- the two windows ----

    def talk(woken=False):
        full.shrink() if full.on_voice() else box.talk(woken=woken)

    def toggle():
        box.leave() if box.live else talk()

    def show_settings():
        if state["dialog"]:
            state["dialog"].raise_()
            state["dialog"].activateWindow()
            return
        was = settings["address"]
        d = state["dialog"] = SettingsBox(settings)

        def finished(ok):
            state["dialog"] = None
            if not ok:
                return
            wake_up()
            if box.live and (settings["address"] != was or box.note.isVisible()):
                box.load()
            else:
                box.fit()
            if settings["address"] != was and (full.isVisible() or not was):
                full.home()
                full.appear()
        d.finished.connect(finished)
        d.show()
        d.activateWindow()

    def obey(what):
        if what in ("--home", "--full"): full.open_app()
        elif what == "--toggle": toggle()
        elif what == "--show": talk()
        elif what == "--settings": show_settings()
        elif what == "--quit": app.exit(0)

    box.changed.connect(rest)
    full.changed.connect(rest)
    box.to_full.connect(full.receive)
    box.sign_in.connect(full.sign_in)
    full.to_small.connect(lambda page: box.talk(page=page))
    full.signed_in.connect(box.talk)
    engine.visit.connect(full.visit)
    engine.saved.connect(lambda f: tray.showMessage("Jarvis", f"Saved in Downloads: {f}", icon))
    ears.heard.connect(lambda: talk(woken=True))
    ears.trouble.connect(lambda t: (say(t), tray.showMessage("Jarvis", t, icon)))
    box.wants_settings.connect(show_settings)
    full.wants_settings.connect(show_settings)

    def visitor():
        s = server.nextPendingConnection()

        def read():
            what = bytes(s.readAll()).decode("ascii", "ignore").strip()
            s.write(f"ok {rules.VERSION}\n".encode())
            s.flush()
            s.disconnectFromServer()
            say(f"asked: {what}")
            if what in ORDERS:
                obey(what)
        s.readyRead.connect(read)
        s.disconnected.connect(s.deleteLater)
        if s.bytesAvailable():
            read()
    server.newConnection.connect(visitor)

    menu.addAction("Open Jarvis", full.open_app)
    menu.addAction("Talk to Jarvis", talk)
    menu.addSeparator()
    hey = menu.addAction("Listen for \u201cHey Jarvis\u201d")
    hey.setCheckable(True)
    hey.triggered.connect(lambda on: (settings.save(hey=on), wake_up()))
    menu.addAction("Settings\u2026", show_settings)
    menu.addSeparator()
    menu.addAction("Quit", lambda: app.exit(0))
    tray.setContextMenu(menu)
    tray.activated.connect(lambda why: toggle() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()

    def tidy():
        if state["wake"]:
            state["wake"].close()
        for w in (box, full):                                   # pages before their profile, or the engine complains
            w.page.owner = None
            w.view.setPage(None)
            w.page.deleteLater()
    app.aboutToQuit.connect(tidy)
    signal.signal(signal.SIGINT, lambda *_: app.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: app.exit(0))
    beat = QTimer(interval=500)
    beat.timeout.connect(lambda: None)                          # lets Python see those signals
    beat.start()

    install(settings["login"])
    wake_up()

    def begin():
        if not settings["address"]:
            show_settings()
        elif order != "--hidden":
            obey("--show" if order == "--toggle" else order)

    QTimer.singleShot(0, begin)
    code = app.exec()
    server.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
