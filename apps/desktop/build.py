#!/usr/bin/env python3
"""Builds the Jarvis desktop app for the computer it runs on: an AppImage on Linux, an installer on Windows, a .dmg on macOS.

    python build.py            what it makes ends up in dist/

It makes a Python environment of its own in .venv first. What else each system needs is in README.md.
An app can only be built on its own kind of computer. GitHub's free build machines have all three: see .github/workflows/release.yml."""
import os
import pathlib
import platform
import shutil
import subprocess
import sys

R = pathlib.Path(__file__).resolve().parent
os.chdir(R)
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
VENV = R / ".venv" / ("Scripts" if WIN else "bin")
PY = VENV / ("python.exe" if WIN else "python")
WORK, DIST = R / "build", R / "dist"
NEEDS = ("QtCore QtGui QtWidgets QtNetwork QtDBus QtOpenGL QtPrintSupport QtWebChannel QtWebEngineCore QtWebEngineWidgets QtQml QtQuick QtQuickWidgets").split()
NOT_USED = "QtQuick3D QtPdf QtPdfWidgets QtMultimedia QtDesigner QtCharts Qt3DCore QtSql QtTest".split()
MIC = "Jarvis listens when you talk to it, and for Hey Jarvis if you turn that on."

sys.path.insert(0, str(R / "src"))
from jarvis_desk.rules import VERSION                            # noqa: E402


def sh(*a): subprocess.run([str(x) for x in a], check=True)


def environment():
    if sys.version_info < (3, 11):
        sys.exit("This needs Python 3.11 or newer.")
    if not PY.exists():
        sh(sys.executable, "-m", "venv", R / ".venv")
    sh(PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements.txt")


def freeze(name, *more):
    """PyInstaller puts Python, Qt and the app in one folder (on a Mac: in one .app)."""
    for d in (WORK, DIST):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
    (WORK / "spec").mkdir()
    sh(PY, "-m", "PyInstaller", "--noconfirm", "--onedir", "--name", name, "--paths", "src", "--distpath", WORK / "dist", "--workpath", WORK / "work", "--specpath", WORK / "spec",
       "--add-data", f"{R / 'src/jarvis_desk/web'}{os.pathsep}jarvis_desk/web", "--collect-all", "pymicro_wakeword", "--collect-all", "pymicro_features", "--log-level", "WARN",
       *sum((["--exclude-module", "PySide6." + m] for m in NOT_USED), []), *more, "src/run.py")
    return WORK / "dist" / name


def windows():
    folder = freeze("Jarvis", "--windowed", "--icon", R / "src/jarvis_desk/web/icon.png", "--collect-all", "sounddevice")
    places = [("ProgramFiles(x86)", ""), ("ProgramFiles", ""), ("LOCALAPPDATA", "Programs/")]
    iscc = shutil.which("iscc") or next((str(p) for v, sub in places if os.environ.get(v) for p in pathlib.Path(os.environ[v]).glob(sub + "Inno Setup */ISCC.exe")), None)
    if iscc:
        sh(iscc, "/Qp", f"/DVersion={VERSION}", f"/DFrom={folder}", f"/DTo={DIST}", R / "windows/installer.iss")
        return DIST / "Jarvis-windows-setup.exe"
    shutil.make_archive(str(DIST / "Jarvis-windows"), "zip", folder.parent, folder.name)
    print("Inno Setup isn't installed, so there is no installer. Unpack the zip anywhere and start Jarvis.exe.")
    print("For an installer: winget install JRSoftware.InnoSetup, then build again.")
    return DIST / "Jarvis-windows.zip"


def mac():
    freeze("Jarvis", "--windowed", "--icon", R / "src/jarvis_desk/web/icon.png", "--osx-bundle-identifier", "io.github.nareshconda.jarvis.desk", "--collect-all", "sounddevice")
    app = WORK / "dist" / "Jarvis.app"
    import plistlib
    info = app / "Contents/Info.plist"
    with open(info, "rb") as f:
        p = plistlib.load(f)
    p.update({"CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION, "NSMicrophoneUsageDescription": MIC, "NSLocalNetworkUsageDescription": "To reach Jarvis on your own network.", "LSMinimumSystemVersion": "15.0"})
    with open(info, "wb") as f:
        plistlib.dump(p, f)
    sh("codesign", "--force", "--deep", "--sign", os.environ.get("MAC_SIGN_AS", "-"), app)      # "-": signed for nobody, so macOS asks before the first start
    stage = WORK / "dmg"
    stage.mkdir()
    shutil.move(str(app), stage / "Jarvis.app")
    os.symlink("/Applications", stage / "Applications")
    out = DIST / f"Jarvis-mac-{platform.machine()}.dmg"
    sh("hdiutil", "create", "-quiet", "-volname", "Jarvis", "-srcfolder", stage, "-format", "UDZO", "-ov", out)
    return out


def linux():
    for tool, pack in (("gcc", "gcc"), ("mksquashfs", "squashfs-tools"), ("objdump", "binutils")):
        if not shutil.which(tool):
            sys.exit(f"{tool} is missing. On Ubuntu: sudo apt install {pack}. The whole list is in README.md.")
    folder = freeze("jarvis-desk", "--exclude-module", "sounddevice")
    A = WORK / "AppDir"
    shutil.copytree(folder, A / "app", symlinks=True)
    slim(A)
    shutil.copy("linux/AppRun", A / "AppRun")
    (A / "AppRun").chmod(0o755)
    shutil.copy("src/jarvis_desk/web/icon.png", A / "jarvis-desk.png")
    shutil.copy("src/jarvis_desk/web/icon.png", A / ".DirIcon")
    (A / "jarvis-desk.desktop").write_text((R / "linux/jarvis-desk.desktop").read_text(encoding="utf-8").replace("@VERSION@", VERSION), encoding="utf-8")
    for a, _, fs in os.walk(A):
        for f in fs:                                            # nobody may change the program from outside once it is unpacked
            p = pathlib.Path(a) / f
            if not p.is_symlink():
                p.chmod(p.stat().st_mode & 0o755)
    sh("mksquashfs", A, WORK / "app.squashfs", "-comp", "zstd", "-Xcompression-level", "19", "-root-owned", "-noappend", "-quiet", "-no-progress")
    sh("bash", "linux/build_runtime.sh", WORK / "runtime")
    out = DIST / f"Jarvis-linux-{platform.machine()}.AppImage"
    out.write_bytes((WORK / "runtime").read_bytes() + (WORK / "app.squashfs").read_bytes())
    out.chmod(0o755)
    return out


def slim(A):
    """Takes out what this app never uses, and what has to come from the computer itself."""
    I = A / "app/_internal"
    # These belong to the computer: its graphics driver, sound, fonts and basic libraries use each other, and an older copy of one of them in here would break the rest.
    OWN = """libstdc++.so libgcc_s.so libGL.so libEGL.so libGLX.so libGLdispatch.so libOpenGL.so libgbm.so libdrm.so libasound.so libpulse libsndfile.so libasyncns.so libFLAC libvorbis libogg libopus libmpg123 libmp3lame
    libfontconfig.so libfreetype.so libexpat.so libpng16.so libbrotli libharfbuzz.so libfribidi.so libgraphite2.so libX11.so libX11-xcb.so libxcb.so libxcb-randr libxcb-sync libxcb-shm libxcb-xfixes libxcb-xkb libxcb-glx libxcb-render.so libxcb-shape libxcb-dri libxcb-present libXext.so libXfixes.so libXrender.so libXau.so libXdmcp.so libxkbcommon libwayland- libz.so libbz2.so liblzma.so libzstd.so liblz4.so libffi.so libuuid.so
    libglib-2 libgobject-2 libgio-2 libgmodule-2 libgthread-2 libpcre2 libmount.so libblkid.so libselinux.so libdbus-1.so libsystemd.so libudev.so libcap.so libgcrypt.so libgpg-error.so libp11-kit.so libapparmor.so""".split()
    Q = I/'PySide6/Qt'
    KEEP_PLUGINS = {'platforms': ('libqxcb', 'libqoffscreen'), 'xcbglintegrations': None, 'imageformats': ('libqjpeg', 'libqsvg', 'libqwebp', 'libqgif', 'libqico'), 'tls': None, 'platforminputcontexts': ('libibus', 'libcompose')}
    for f in list((Q/'plugins').rglob('*.so')):
        k = KEEP_PLUGINS.get(f.parent.name, ())
        if k is not None and not (k and f.name.startswith(k)): f.unlink()
    for f in list((I/'PySide6').glob('Qt*.so')):
        if f.name.split('.')[0] not in NEEDS: f.unlink()
    def needs(f): return [l.split()[1] for l in subprocess.run(['objdump', '-p', str(f)], capture_output=True, text=True).stdout.splitlines() if l.strip().startswith('NEEDED')]
    have = {}
    for f in I.rglob('*.so*'): have.setdefault(f.name, []).append(f)
    lib = lambda f: f.name.startswith('lib') and f.parent in (I, Q/'lib') or f.parent.name.endswith('.libs')
    todo = [f for fs in have.values() for f in fs if not lib(f)] + [A/'app/jarvis-desk', Q/'libexec/QtWebEngineProcess'] + [f for fs in have.values() for f in fs if f.name.startswith(('libpython3', 'libsoftokn3', 'libfreebl', 'libnssckbi', 'libssl.so', 'libcrypto.so', 'libtensorflowlite'))]
    used = set()
    while todo:
        f = todo.pop()
        if f in used or f.name.startswith(tuple(OWN)): continue
        used.add(f)
        if f.is_symlink(): todo.append(f.parent/os.readlink(f))
        for n in needs(f): todo += have.get(n, [])
    used = {pathlib.Path(os.path.abspath(f)) for f in used}
    gone = [f for fs in have.values() for f in fs if f not in used]
    for f in gone: f.unlink()
    kept = {u.name for u in used}
    print('kept', len(used), 'removed', len(gone), '| from the computer:', ' '.join(sorted({n for f in used for n in needs(f) if n not in kept})))
    for d in ('PySide6/Qt/translations/qtwebengine_locales',):
        for f in (I/d).glob('*.pak'):
            if f.stem not in ('en-GB', 'en-US'): f.unlink()
    for f in (I/'PySide6/Qt').rglob('*'):
        if f.is_file() and (f.name.endswith('.debug.pak') or f.name.endswith('.debug.bin') or 'devtools' in f.name): f.unlink()
    shutil.rmtree(I/'PySide6/Qt/qml', ignore_errors=True)      # only for apps written in QML
    for f in (I/'PySide6/Qt/translations').glob('*.qm'): f.unlink()


if __name__ == "__main__":
    if not WIN and not MAC and not sys.platform.startswith("linux"):
        sys.exit("Only Linux, Windows and macOS.")
    environment()
    made = (windows if WIN else mac if MAC else linux)()
    print(f"\nReady: {made} ({made.stat().st_size / 1e6:.0f} MB)")
