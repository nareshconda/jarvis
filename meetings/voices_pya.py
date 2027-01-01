"""Telling the voices apart with pyannote community-1, from a copy on this Mac. Started by stages.py with the setup in .venv-pya."""
import json, os, sys, time
os.environ.update(HF_HUB_OFFLINE="1", PYANNOTE_METRICS_ENABLED="0", HF_HUB_DISABLE_TELEMETRY="1")
import torch, soundfile as sf
from pyannote.audio import Pipeline
d, most, last = sys.argv[1], int(sys.argv[2] or 0), [0]
def hook(step, *_, completed=None, total=None, **__):
    if not total or time.time() - last[0] < .7: return
    last[0] = time.time(); base = {"segmentation": 0, "embeddings": .2}.get(step)
    if base is None: return
    with open(d + "/progress.json.tmp", "w") as f: json.dump({"share": round(base + (.2 if not base else .78) * completed / total, 3), "note": ""}, f)
    os.replace(d + "/progress.json.tmp", d + "/progress.json")
p = Pipeline.from_pretrained(os.path.dirname(os.path.abspath(__file__)) + "/models/community-1"); p.to(torch.device("mps" if torch.backends.mps.is_available() else "cpu"))
a, sr = sf.read(d + "/audio.wav", dtype="float32")
r = p({"waveform": torch.from_numpy(a)[None], "sample_rate": sr}, hook=hook, **({"num_speakers": most} if most else {})); ids = {}
out = [{"s": round(s.start, 2), "e": round(s.end, 2), "v": ids.setdefault(k, len(ids))} for s, _, k in r.speaker_diarization.itertracks(yield_label=True)]
with open(d + "/voices.json", "w") as f: json.dump(out, f)
