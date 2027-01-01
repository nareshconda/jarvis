# Jarvis for Android

Android 10 and newer. Plain Java without libraries or Gradle, half a megabyte.

```bash
./build.sh              # makes dist/Jarvis-android.apk
./build.sh install      # and puts it on a phone connected by USB
test/run.sh             # checks the rules for what it may do on the phone
```

It needs Java 17 or newer and an Android SDK. With only the command line tools:
`sdkmanager "platforms;android-34" "build-tools;34.0.0"`.

## Your signing key

The first build makes `key.p12` and `key.pass`. Android only updates an app when the new one is signed with the same key,
so keep a copy of both, and never put them in Git.

To let GitHub sign with it, add two secrets to your repository (Settings, Secrets and variables, Actions):

```bash
base64 -w0 key.p12 | gh secret set ANDROID_KEY_P12_BASE64      # on a Mac: base64 -i key.p12
gh secret set ANDROID_KEY_PASS < key.pass
```

Without them each GitHub build gets a new key, and you have to remove the old app before you install the next.

## A copy with your own address in it

Put this in `app/res/raw/mine.json` before you build. Git ignores the file, and that `.apk` is only for your own phones:

```json
{ "home": "https://192.168.1.10:5446/voice-duplex", "haHome": "https://192.168.1.10:8123",
  "devices": [ { "n": "Jarvis", "k": "jarvis" }, { "n": "Gaming PC", "k": "machine", "at": "new" }, { "n": "TV", "k": "ha", "at": "media_player.tv" } ] }
```

`devices` are the lights in the status line: `machine` is `new`, `old` or `mac` (your first PC, second PC and Mac), `ha` is
something in Home Assistant, `ip` an address to ping.

## Where things are

| File | What |
|---|---|
| `MainActivity`, `TalkService` | the voice window, and talking with the screen off |
| `HomeActivity`, `Desk`, `Shelf`, `Grid`, `Widgets` | the home screen |
| `WakeService`, `HeyJarvis` | "Hey Jarvis" |
| `Hands`, `HandRules` | doing things in other apps, and what is never allowed |
| `Eyes` | one picture of the screen, when you ask |
| `JarvisLogin`, `CfAccess` | signing in |
