#!/bin/bash
# Starts a part of Jarvis with your Mac:   deploy/launchd/install.sh voice | desk | wake | meetings
# And takes it away again:                 deploy/launchd/install.sh remove voice
set -euo pipefail
cd "$(dirname "$0")/../.."
what="${1:-}"; off=""
[ "$what" = remove ] && { off=1; what="${2:-}"; }
case "$what" in voice|desk|wake|meetings) ;; *) sed -n '2,3s/^# //p' "$0"; exit 1;; esac
label="io.github.jarvis.$what"; file="$HOME/Library/LaunchAgents/$label.plist"
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
[ -n "$off" ] && { rm -f "$file"; echo "$what no longer starts with this Mac."; exit 0; }
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
sed -e "s#@DIR@#$PWD#g" -e "s#@HOME@#$HOME#g" "deploy/launchd/$what.plist" > "$file"
launchctl bootstrap "gui/$(id -u)" "$file"
echo "$what is running. What it says is in ~/Library/Logs/jarvis-$what.log"
