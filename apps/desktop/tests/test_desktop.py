"""The decisions of the desktop app that don't need a window, also those for Windows and macOS. Needs no Qt: pip install pytest numpy"""
import importlib
import os
import plistlib
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from jarvis_desk import rules, system                           # noqa: E402

HOME = "https://192.168.1.20:5446/voice-duplex"


@pytest.mark.parametrize("typed,full", [("192.168.1.20:5446", HOME), ("https://jarvis.example.com", "https://jarvis.example.com/voice-duplex"), (HOME + "/", HOME), ("http://127.0.0.1:5006", "http://127.0.0.1:5006/voice-duplex")])
def test_addresses(typed, full):
    assert rules.clean_address(typed) == full


@pytest.mark.parametrize("typed", ["", "http://192.168.1.20:5006", "https://me:pw@host", "https://host:99999", "https://"])
def test_addresses_it_refuses(typed):
    with pytest.raises(ValueError):
        rules.clean_address(typed)


@pytest.mark.parametrize("url,ok", [("https://192.168.1.20:8123/", True), ("https://192.168.1.9/", True), ("http://192.168.1.9/", False), ("https://8.8.8.8/", False), ("https://evil.example/", False)])
def test_whose_servers(url, ok):
    assert rules.family(url, HOME) is ok


def test_a_name_that_only_looks_alike():
    home = "https://jarvis.example.com/voice-duplex"
    assert rules.family("https://files.example.com/", home) and not rules.family("https://example.com.evil.net/", home) and not rules.family("https://notexample.com/", home)


@pytest.fixture
def on(monkeypatch, tmp_path):
    """on("win32") is the same code as Windows would run it."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))              # what Windows calls it
    for v in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "APPIMAGE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))

    def go(what):
        monkeypatch.setattr(sys, "platform", what)
        return importlib.reload(system)
    yield go
    monkeypatch.undo()
    importlib.reload(system)


def test_folders(on, tmp_path):
    same = lambda a, *b: os.path.normpath(a) == os.path.join(str(tmp_path), *b)
    assert same(on("linux").config(), ".config", "jarvis-desk")
    assert same(on("win32").config(), "Roaming", "jarvis-desk") and same(on("win32").cache(), "Local", "jarvis-desk")
    assert same(on("darwin").config(), "Library", "Application Support", "jarvis-desk")


def test_start_with_windows(on, monkeypatch):
    kept = {}

    class Key:
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def delete(k, name):
        if name not in kept:
            raise FileNotFoundError
        del kept[name]
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(HKEY_CURRENT_USER=1, REG_SZ=1, CreateKey=lambda *a: Key(), DeleteValue=delete, SetValueEx=lambda k, name, r, t, v: kept.update({name: v})))
    s = on("win32")
    monkeypatch.setattr(s, "command", lambda: [r"C:\Program Files\Jarvis\Jarvis.exe"])
    s.install(True)
    assert kept == {"jarvis-desk": r'"C:\Program Files\Jarvis\Jarvis.exe" --hidden'}
    s.install(False), s.install(False)
    assert not kept


def test_start_with_a_mac(on, tmp_path):
    s = on("darwin")
    s.install(True)
    f = tmp_path / "Library/LaunchAgents/io.github.nareshconda.jarvis.desk.plist"
    assert plistlib.loads(f.read_bytes())["ProgramArguments"][-1] == "--hidden"
    s.install(False)
    assert not f.exists()


def test_menu_entries_on_linux(on, tmp_path):
    s = on("linux")
    s.install(True)
    apps = tmp_path / ".local/share/applications"
    assert "--toggle" in (apps / "jarvis-voice.desktop").read_text() and "--hidden" in (tmp_path / ".config/autostart/jarvis-desk.desktop").read_text()
    s.install(False)
    assert not (tmp_path / ".config/autostart/jarvis-desk.desktop").exists()


def test_settings_are_private(on):
    s = on("linux").Settings()
    s.save(address=HOME)
    assert (os.name == "nt" or oct(os.stat(s.path).st_mode)[-3:] == "600") and system.Settings()["address"] == HOME


def test_hey_jarvis_on_windows_and_mac(on, monkeypatch):
    """The listening thread with a pretend microphone: it hears, hands over, rests, starts again and lets go."""
    import time
    on("darwin")
    streams = []

    class Stream:
        active = True

        def __init__(self, callback, blocksize, **_):
            import threading
            streams.append(self)
            self.go = True

            def feed():
                while self.go:
                    callback(bytes(blocksize * 2), blocksize, None, None)
                    time.sleep(0.005)
            threading.Thread(target=feed, daemon=True).start()

        def start(self): pass
        def close(self): self.go = self.active = False
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(RawInputStream=Stream))
    from jarvis_desk import wake
    importlib.reload(wake)

    class Ear:
        n = 0

        def __init__(self, ease): pass
        def reset(self): self.n = 0

        def hear(self, chunk):
            assert len(chunk) == 2560
            self.n += 1
            return self.n == 5
    monkeypatch.setattr(wake, "Listener", Ear)
    heard, trouble = [], []
    w = wake.Wake(1, lambda: heard.append(1), trouble.append)
    w.start()
    until = time.monotonic() + 5
    while not heard and time.monotonic() < until:
        time.sleep(0.01)
    time.sleep(0.1)
    assert heard == [1] and not streams[0].active               # Jarvis has the microphone now
    w.rest(False)
    while len(heard) < 2 and time.monotonic() < until:
        time.sleep(0.01)
    assert len(heard) == 2 and not trouble
    w.close()
    w.join(3)
    assert not w.is_alive() and not any(s.active for s in streams)
