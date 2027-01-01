#!/usr/bin/env bash
# Builds the Jarvis Android app with the official Android SDK and nothing else: no Gradle, no libraries.
#
#   ./build.sh                  makes dist/Jarvis-android.apk
#   ./build.sh install          and puts it on the phone connected by USB (with USB debugging on)
#
# Needs Java 17 or newer, and an Android SDK with a platform and build-tools. Android Studio brings them, or with the command line tools:
#   sdkmanager "platforms;android-34" "build-tools;34.0.0"
#
# The first build makes a signing key of your own, key.p12 with its password in key.pass. Keep both somewhere safe:
# an update only installs over an app that was signed with the same key. Never share them or put them in Git.
set -euo pipefail
cd "$(dirname "$0")"
say() { printf '%s\n' "$*"; }
stop() { say "$*" >&2; exit 1; }

SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
for d in "$SDK" "$HOME/Android/Sdk" "$HOME/Library/Android/sdk" "${LOCALAPPDATA:-/nonexistent}/Android/Sdk"; do [ -n "$d" ] && [ -d "$d/platforms" ] && { SDK="$d"; break; }; done
[ -n "$SDK" ] && [ -d "$SDK/platforms" ] || stop "No Android SDK found. Install Android Studio, or set ANDROID_HOME to your SDK. See README.md."
newest() { ls -1 "$1" 2>/dev/null | grep -E "$2" | sort -V | tail -1; }
PLATFORM=android-34; [ -f "$SDK/platforms/$PLATFORM/android.jar" ] || PLATFORM="$(newest "$SDK/platforms" '^android-(3[5-9]|[4-9][0-9])(\.[0-9]+)?$')"
[ -n "$PLATFORM" ] || stop 'Android platform 34 or newer is missing. Run: sdkmanager "platforms;android-34"'
TOOLS=34.0.0; [ -d "$SDK/build-tools/$TOOLS" ] || TOOLS="$(newest "$SDK/build-tools" '^[0-9.]+$')"
[ -n "$TOOLS" ] || stop 'The Android build-tools are missing. Run: sdkmanager "build-tools;34.0.0"'
JAR="$SDK/platforms/$PLATFORM/android.jar"; BT="$SDK/build-tools/$TOOLS"
command -v javac >/dev/null || stop "Java is missing. Install a JDK, version 17 or newer."
ext() { [ -e "$BT/$1" ] && echo "$BT/$1" || { [ -e "$BT/$1.exe" ] && echo "$BT/$1.exe" || echo "$BT/$1.bat"; }; }

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/gen" "$WORK/cls" "$WORK/dex" dist
say "Android SDK: $PLATFORM, build-tools $TOOLS"
"$(ext aapt2)" compile --dir app/res -o "$WORK/res.zip"
"$(ext aapt2)" link -o "$WORK/app.apk" --manifest app/AndroidManifest.xml -I "$JAR" --java "$WORK/gen" --min-sdk-version 29 --target-sdk-version 34 "$WORK/res.zip"
find app/src "$WORK/gen" -name '*.java' > "$WORK/sources"
javac -nowarn -Xlint:-options -encoding UTF-8 -source 8 -target 8 -bootclasspath "$JAR" -d "$WORK/cls" "@$WORK/sources"
(cd "$WORK/cls" && jar cf ../classes.jar .)
"$(ext d8)" --release --min-api 29 --lib "$JAR" --output "$WORK/dex" "$WORK/classes.jar"
(cd "$WORK/dex" && jar uf0 ../app.apk classes.dex 2>/dev/null || jar -u -0 -f ../app.apk classes.dex)
"$(ext zipalign)" -f 4 "$WORK/app.apk" "$WORK/aligned.apk"

if [ ! -f key.p12 ]; then
  before="$(umask)"; umask 077
  python3 -c 'import secrets; print(secrets.token_hex(16))' > key.pass 2>/dev/null || openssl rand -hex 16 > key.pass
  keytool -genkeypair -keystore key.p12 -storetype PKCS12 -storepass:file key.pass -alias jarvis -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=Jarvis" 2>/dev/null
  umask "$before"
  say "Made a signing key for you: key.p12 and key.pass. Keep a copy of both."
fi
"$(ext apksigner)" sign --ks key.p12 --ks-pass file:key.pass --out dist/Jarvis-android.apk "$WORK/aligned.apk"
"$(ext apksigner)" verify --min-sdk-version 29 dist/Jarvis-android.apk
rm -f dist/Jarvis-android.apk.idsig
say "Ready: $PWD/dist/Jarvis-android.apk"

if [ "${1:-}" = install ]; then
  ADB="$SDK/platform-tools/adb"; command -v adb >/dev/null && ADB=adb
  "$ADB" install -r dist/Jarvis-android.apk
fi
