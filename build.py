#!/usr/bin/env python3
"""Builds the Jarvis apps.

    python build.py                 asks what you want
    python build.py android         or say it: android, linux, windows, mac, all
    python build.py windows --github   let GitHub's free build machines do it

What it makes ends up in dist/. An app for a PC can only be built on that kind of PC, so for the others this script offers
to have GitHub build it from your own copy of the repository. That needs the GitHub command line tool, gh, signed in."""
import json
import pathlib
import shutil
import subprocess
import sys
import time

R = pathlib.Path(__file__).resolve().parent
DIST = R / "dist"
HERE = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
APPS = {"android": ("Android phone", ".apk"), "linux": ("Linux PC", ".AppImage"), "windows": ("Windows PC", ".exe"), "mac": ("Mac", ".dmg")}
WORKFLOW = "release.yml"


def ask(text, default=""):
    try:
        return input(text).strip().lower() or default
    except EOFError:
        return default


def choose():
    print("Which app do you want to build?\n")
    names = list(APPS)
    for i, n in enumerate(names, 1):
        what, kind = APPS[n]
        where = "on this computer" if n in ("android", HERE) else "on GitHub"
        print(f"  {i}. {what:<14} {kind:<10} {where}")
    print("  5. All of them\n")
    while True:
        a = ask("Number or name: ")
        if a in APPS or a == "all":
            return a
        if a == "5":
            return "all"
        if a in ("1", "2", "3", "4"):
            return names[int(a) - 1]
        if not a:
            sys.exit("Nothing built.")


def collect(folder):
    DIST.mkdir(exist_ok=True)
    made = []
    for f in sorted(pathlib.Path(folder).rglob("*")):
        if f.is_file() and f.suffix in (".apk", ".AppImage", ".exe", ".dmg", ".zip"):
            shutil.copy2(f, DIST / f.name)
            made.append(DIST / f.name)
    return made


def here(what):
    """Builds on this computer."""
    if what == "android":
        bash = shutil.which("bash")
        if HERE == "windows":                                   # the bash in System32 belongs to WSL and can't see the Android SDK of Windows
            git = shutil.which("git")
            own = pathlib.Path(git).resolve().parents[1] / "bin/bash.exe" if git else None
            bash = str(own) if own and own.exists() else None
        if not bash:
            sys.exit("This needs bash. On Windows it comes with Git: winget install Git.Git")
        subprocess.run([bash, "apps/android/build.sh"], cwd=R, check=True)
        return collect(R / "apps/android/dist")
    subprocess.run([sys.executable, str(R / "apps/desktop/build.py")], check=True)
    return collect(R / "apps/desktop/dist")


def gh(*a): return subprocess.run(["gh", *a], cwd=R, check=True, capture_output=True, text=True).stdout.strip()


def on_github(what):
    """Starts the release workflow in your own repository, waits, and fetches what it made. It publishes nothing."""
    if not shutil.which("gh"):
        sys.exit("This needs GitHub's command line tool: https://cli.github.com. Sign in with: gh auth login\n"
                 f"Or without it: on GitHub open your repository, then Actions, Build the apps, Run workflow, and choose {what}.")
    try:
        repo = gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner")
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=R, check=True, capture_output=True, text=True).stdout.strip() or "main"
        newest = lambda: {r["databaseId"] for r in json.loads(gh("run", "list", "--workflow", WORKFLOW, "--event", "workflow_dispatch", "--limit", "20", "--json", "databaseId"))}
        before = newest()
        gh("workflow", "run", WORKFLOW, "--ref", branch, "-f", f"what={what}")
        print(f"Started in {repo}, from what is on GitHub in {branch}. Changes you haven't pushed aren't in it.")
        run = None
        for _ in range(30):
            time.sleep(3)
            if new := newest() - before:
                run = str(max(new))
                break
        if not run:
            sys.exit(f"It didn't show up. Look at https://github.com/{repo}/actions")
        subprocess.run(["gh", "run", "watch", run, "--exit-status", "--interval", "15"], cwd=R, check=True)
        folder = R / "build" / f"github-{run}"
        gh("run", "download", run, "--dir", str(folder))
        return collect(folder)
    except subprocess.CalledProcessError as e:
        sys.exit(f"GitHub said no: {(e.stderr or '').strip() or 'the build failed, see the page of that run'}")


def main():
    args = [a.lower() for a in sys.argv[1:]]
    if "-h" in args or "--help" in args:
        return print(__doc__)
    names = [a for a in args if not a.startswith("-")]
    what = names[0] if names else choose()
    if what not in APPS and what != "all":
        sys.exit(f"Choose one of: {', '.join(APPS)}, all")
    if "--github" in args or what == "all":
        if what == "all" and "--github" not in args and ask("All four are built on GitHub, in your own repository. Start it? [y/N] ") != "y":
            sys.exit("Nothing built.")
        made = on_github(what)
    elif what in ("android", HERE):
        made = here(what)
    else:
        print(f"\nAn app for a {APPS[what][0]} can't be built on this computer. Either run this script on one, or let GitHub do it.")
        if ask("Start the build on GitHub, in your own repository? [y/N] ") != "y":
            sys.exit("Nothing built.")
        made = on_github(what)
    print("\nReady in dist/:")
    for f in made:
        print(f"  {f.name}  ({f.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
    except subprocess.CalledProcessError as e:
        sys.exit(f"\nThe build stopped at: {' '.join(map(str, e.cmd))[:200]}")
