"""Settings, folders, the menu entry, starting with the computer, and starting other programs. What differs between Linux, Windows and macOS is in here."""
import glob
import json
import os
import plistlib
import shutil
import subprocess
import sys

WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
LINUX = not WIN and not MAC
MAC_ID = "io.github.nareshconda.jarvis.desk"
ID, VOICE = "jarvis-desk", "jarvis-voice"
OURS = {"APPDIR", "APPIMAGE", "ARGV0", "OWD", "TARGET_APPIMAGE", "REDIRECT_APPIMAGE", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QML_IMPORT_PATH", "QT_QPA_PLATFORM", "QT_QUICK_BACKEND", "QSG_RHI_BACKEND", "PYTHONHOME", "PYTHONPATH"}
HERE = os.path.dirname(os.path.abspath(__file__))


def _dir(var, default):
    d = os.path.join(os.environ.get(var) or os.path.expanduser(default), ID)
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def config(): return _dir("APPDATA", "~/AppData/Roaming") if WIN else _dir("", "~/Library/Application Support") if MAC else _dir("XDG_CONFIG_HOME", "~/.config")
def data(): return _dir("LOCALAPPDATA", "~/AppData/Local") if WIN else _dir("", "~/Library/Application Support") if MAC else _dir("XDG_DATA_HOME", "~/.local/share")
def cache(): return _dir("LOCALAPPDATA", "~/AppData/Local") if WIN else _dir("", "~/Library/Caches") if MAC else _dir("XDG_CACHE_HOME", "~/.cache")
def web(name): return os.path.join(HERE, "web", name)


def clean_env():
    """For programs that aren't part of this app: they must find the computer's own libraries, not the ones packed in here."""
    e = {k: v for k, v in os.environ.items() if not k.startswith(("QTWEBENGINE", "_PYI", "_MEI")) and k not in OURS}
    old = e.pop("LD_LIBRARY_PATH_ORIG", None)
    e.pop("LD_LIBRARY_PATH", None)
    if old:
        e["LD_LIBRARY_PATH"] = old
    return e


def run(*args):
    """Starts something and lets go of it."""
    try:
        subprocess.Popen(args, env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def open_link(address):
    """In the normal browser."""
    if WIN:
        os.startfile(address)                                   # only ever called with http, https or mailto
        return True
    return run("open" if MAC else "xdg-open", address)


class Settings:
    NORMAL = {"address": "", "hey": False, "ease": 1, "login": False, "quiet": 45, "sounds": True, "gpu": "auto", "no3d": False, "window": None, "top": 44, "moved": None, "certs": {}}

    def __init__(self):
        self.path = os.path.join(config(), "settings.json")
        self.v = dict(self.NORMAL, certs={})
        for p in (web("mine.json"), self.path):                # mine.json: the owner's own address, never in the public source
            try:
                with open(p, encoding="utf-8") as f:
                    self.v.update({k: v for k, v in json.load(f).items() if k in self.NORMAL})
            except (OSError, ValueError, AttributeError):
                pass
        if self.v["gpu"] not in ("auto", "on", "off"):
            self.v["gpu"] = "auto"

    def __getitem__(self, k): return self.v[k]

    def save(self, **new):
        self.v.update(new)
        tmp = self.path + ".new"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(self.v, f, indent=1)
        os.replace(tmp, self.path)


def command():
    """How to start this app again."""
    if os.environ.get("APPIMAGE"):
        return [os.environ["APPIMAGE"]]
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "jarvis_desk"]


def _quote(a):
    for c in '\\"`$':
        a = a.replace(c, "\\" + c)
    return '"' + a.replace("%", "%%") + '"'


def _entry(name, about, order, icon, wm, login=False):
    cmd = " ".join(_quote(a) for a in command())
    return f"""[Desktop Entry]
Type=Application
Name={name}
Comment={about}
Exec={cmd} {'--hidden' if login else order}
Icon={icon}
Terminal=false
Categories=Utility;
StartupNotify=false
StartupWMClass={wm}
Actions=home;voice;settings;quit;

[Desktop Action home]
Name=Open Jarvis
Exec={cmd} --home

[Desktop Action voice]
Name=Talk to Jarvis
Exec={cmd} --toggle

[Desktop Action settings]
Name=Settings
Exec={cmd} --settings

[Desktop Action quit]
Name=Quit
Exec={cmd} --quit
"""


def _write(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o755)
    return True


def _elsewhere(menu):
    """Is there an entry from AppImageLauncher for this very file?"""
    me = os.environ.get("APPIMAGE")
    for f in glob.glob(os.path.join(glob.escape(menu), "appimagekit_*.desktop")) if me else ():
        try:
            with open(f, encoding="utf-8", errors="replace") as t:
                if any(l.startswith("Exec=") and me in l for l in t):
                    return True
        except OSError:
            pass
    return False


def _login_windows(at_login):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
        if at_login:
            winreg.SetValueEx(k, ID, 0, winreg.REG_SZ, subprocess.list2cmdline([*command(), "--hidden"]))
        else:
            try:
                winreg.DeleteValue(k, ID)
            except FileNotFoundError:
                pass


def _login_mac(at_login):
    path = os.path.expanduser(f"~/Library/LaunchAgents/{MAC_ID}.plist")
    if at_login:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            plistlib.dump({"Label": MAC_ID, "ProgramArguments": [*command(), "--hidden"], "RunAtLoad": True, "ProcessType": "Interactive"}, f)
    elif os.path.exists(path):
        os.remove(path)


def install(at_login):
    """Starts with the computer, or not. On Linux also the menu entries; on Windows the installer makes those, on a Mac the app is its own."""
    if WIN:
        _login_windows(at_login)
    elif MAC:
        _login_mac(at_login)
    else:
        _install_linux(at_login)


def _install_linux(at_login):
    """Puts "Jarvis" and "Jarvis Voice" in the application menu, from where they can be pinned to the taskbar. Again after every move of the file."""
    share = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    icons = os.path.join(share, "icons/hicolor/256x256/apps")
    os.makedirs(icons, exist_ok=True)
    for mine, theirs in (("icon.png", ID), ("voice.png", VOICE)):
        try:
            shutil.copyfile(web(mine), os.path.join(icons, theirs + ".png"))
        except OSError:
            pass
    menu = os.path.join(share, "applications")
    ours = os.path.join(menu, ID + ".desktop")
    if _elsewhere(menu):                                        # AppImageLauncher already made one for the app itself
        new = [os.path.exists(ours) and not os.remove(ours)]
    else:
        new = [_write(ours, _entry("Jarvis", "Chat, voice, notes, home and all the other pages", "--home", ID, ID))]
    new += [_write(os.path.join(menu, VOICE + ".desktop"), _entry("Jarvis Voice", "Talk to Jarvis in a small window", "--toggle", VOICE, VOICE))]
    if any(new):
        run("kbuildsycoca6")
    auto = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", ID + ".desktop")
    if at_login:
        _write(auto, _entry("Jarvis", "Ready for your voice", "", ID, ID, login=True))
    elif os.path.exists(auto):
        os.remove(auto)
