# The apps

If a [release](https://github.com/nareshconda/jarvis/releases) has the app you need, download it there. Otherwise build it.

```bash
python3 build.py                     # asks which one
python3 build.py windows --github    # or let GitHub's machines do it
```

What it makes ends up in `dist/`.

| App | Built on | Needs |
|---|---|---|
| Android, `.apk` | Linux, macOS, or Windows with Git | Java 17, an Android SDK with platform 34 and build-tools 34. Android Studio brings both |
| Linux, `.AppImage` | Linux, such as Ubuntu 24.04 | the packages in [apps/desktop/README.md](../apps/desktop/README.md) |
| Windows, `.exe` | Windows 10 or 11 | Python 3.11 or newer, and [Inno Setup](https://jrsoftware.org/isinfo.php) for an installer |
| macOS, `.dmg` | macOS 15 or newer | Python 3.11 or newer, and `xcode-select --install` |

**With GitHub** you need your own copy of this repository there, and its command line tool [`gh`](https://cli.github.com).
In the browser it is **Actions**, **Build the apps**, **Run workflow**. Nothing is published: you download the files.

## Android

Install the `.apk`, open **Jarvis**, and type the https address of your server. Then, if you like:

- **Digital assistant:** in its settings, "Make it the phone's assistant". Hold the side button or swipe from a corner to talk.
- **Home screen:** your apps, widgets, folders, dashboard and the day, with Jarvis one tap away.
- **"Hey Jarvis":** checked on the phone itself. Nothing is sent until it hears the words.
- **Control apps:** it types and taps for you in the apps you choose, shows every step and asks before it sends. Banks, payments, passwords and settings are always off limits.

More, and how to sign your own: [apps/android/README.md](../apps/android/README.md).

## Linux

Make the file executable and open it. It puts **Jarvis** and **Jarvis Voice** in your menu. For a key that opens the small
voice window, give your desktop's shortcut settings the command of Jarvis Voice.

## Windows (beta)

Nobody has paid for a certificate, so Windows warns about an unknown publisher: **More info**, **Run anyway**.
Ctrl+Alt+J opens the small voice window.

## macOS (beta)

Drag Jarvis to Applications and open it. macOS refuses the first time, because Apple hasn't checked it. Then go to System
Settings, Privacy & Security, and choose **Open Anyway**.

Tell us how the beta apps do on your computer: [open an issue](https://github.com/nareshconda/jarvis/issues).
