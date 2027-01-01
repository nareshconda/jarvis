#!/bin/bash
# Opens the Jarvis desk window, which owns this Mac's microphone and speakers, once the voice program answers. Does nothing if it is already open.
for _ in $(seq 1 90); do curl -s -m 2 -o /dev/null http://127.0.0.1:8770/health && break; sleep 2; done
pgrep -f "Google Chrome .*jarvis-desk-chrome" >/dev/null && exit 0
exec /usr/bin/open -na "Google Chrome" --args --autoplay-policy=no-user-gesture-required --user-data-dir="$HOME/.jarvis-desk-chrome" "--app=http://127.0.0.1:8770/voice.html?desk=1"
