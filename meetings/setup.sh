#!/bin/bash
# Gets a Mac with Apple silicon ready to write down meetings:   meetings/setup.sh <address of the Jarvis server> [Ollama model]
# Needs: brew install ffmpeg python@3.12, and the model pulled in Ollama. See docs/MEETINGS.md.
set -euo pipefail
cd "$(dirname "$0")"
[ $# -ge 1 ] || { sed -n '2,3s/^# //p' "$0"; exit 1; }
export PATH="/opt/homebrew/bin:$PATH" HF_HUB_DISABLE_TELEMETRY=1
[ -d .venv ] || python3.12 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
mkdir -p models jobs && chmod 700 jobs
releases=https://github.com/k2-fsa/sherpa-onnx/releases/download
[ -d models/sherpa-onnx-pyannote-segmentation-3-0 ] || curl -fsSL "$releases/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2" | tar xj -C models
[ -f models/emb.onnx ] || curl -fsSL -o models/emb.onnx "$releases/speaker-recongition-models/3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx"
.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
print("have", snapshot_download("mlx-community/whisper-large-v3-turbo"))
PY
if [ ! -f config.json ]; then
  umask 077
  python3 - "$1" "${2:-qwen3.5:9b}" <<'PY'
import json, secrets, sys
json.dump({"token": secrets.token_urlsafe(32), "allow": [sys.argv[1], "127.0.0.1"], "model": sys.argv[2]}, open("config.json", "w"), indent=1)
PY
fi
echo
echo "Ready. Put this in the Jarvis server's .env, then restart it:"
echo "  MEETINGS=1"
echo "  MEETINGS_URL=http://$(ipconfig getifaddr en0 2>/dev/null || echo THIS-MAC):8790"
echo "  MEETINGS_TOKEN=the token in meetings/config.json"
echo "Then start it with this Mac: deploy/launchd/install.sh meetings"
