"""
Speech to text on your own machine: mlx-whisper on a Mac with Apple silicon, faster-whisper on Linux, Windows and older Macs.
Cleans the sound up first, and drops what Whisper makes up when nobody spoke, and commands that stop half way ("Turn on.").
"""
from __future__ import annotations

import asyncio
import re
import threading
import time
import numpy as np

import config

try:
    import mlx_whisper  # type: ignore
    _HAS_MLX = True
except Exception:
    mlx_whisper = None
    _HAS_MLX = False

_ALWAYS_HALLUCINATIONS = {
    "subtitles by the amara.org community",
    "thanks for watching",
    "thanks for watching.",
    "thanks for listening",
    "thanks for listening.",
    "thank you for watching",
    "thank you for watching.",
}

_SHORT_NOISE_HALLUCINATIONS = {
    "thank you",
    "thanks",
    "you",
    "yeah",
    "yeah okay",
    "okay",
    "ok",
    "bye",
    "hmm",
    "uh",
    "um",
    "ah",
    "oh",
}

# Bare dangling command prefixes with no target device ("Turn on." -> used to trigger "Turned on Turn on.")
_DANGLING_PREFIXES = {
    "turn on",
    "turn off",
    "switch on",
    "switch off",
    "power on",
    "power off",
    "turn on the",
    "turn off the",
    "switch on the",
    "switch off the",
}


class LocalSTT:
    def __init__(self, model_name: str = config.STT_MODEL):
        self.model_name = model_name
        self._lock = threading.Lock()
        self.use_mlx = _HAS_MLX and config.STT_BACKEND in ("mlx", "auto")
        self.fw_model = None
        if not self.use_mlx:
            from faster_whisper import WhisperModel
            fb = config.STT_FALLBACK_MODEL
            self.model_name = fb
            self.fw_model = WhisperModel(fb, device=config.STT_DEVICE, compute_type=config.STT_COMPUTE_TYPE, cpu_threads=config.STT_CPU_THREADS)

    def warmup(self):
        dummy = np.zeros(config.IN_SAMPLE_RATE, dtype=np.float32)
        with self._lock:
            if self.use_mlx:
                mlx_whisper.transcribe(
                    dummy,
                    path_or_hf_repo=self.model_name,
                    language="en",
                    condition_on_previous_text=False,
                    temperature=0.0,
                )
            elif self.fw_model is not None:
                segs, _ = self.fw_model.transcribe(dummy, language="en", beam_size=1, vad_filter=False, without_timestamps=True)
                list(segs)

    @staticmethod
    def _normalize_speech(audio_f32: np.ndarray) -> np.ndarray:
        if audio_f32.size == 0:
            return audio_f32
        centered = audio_f32 - float(np.mean(audio_f32))
        peak = float(np.max(np.abs(centered)))
        if 0.011 <= peak < 0.38:
            gain = min(4.8, 0.48 / peak)
            centered = np.clip(centered * gain, -1.0, 1.0)
        return centered.astype(np.float32, copy=False)

    def _transcribe_sync(self, audio_f32: np.ndarray, fast_partial: bool = False) -> tuple[str, int]:
        t0 = time.perf_counter()
        norm_audio = self._normalize_speech(audio_f32)
        parts = []
        worst_no_speech = 0.0
        worst_logprob = 0.0

        with self._lock:
            if self.use_mlx:
                res = mlx_whisper.transcribe(
                    norm_audio,
                    path_or_hf_repo=self.model_name,
                    language="en",
                    condition_on_previous_text=False,
                    temperature=0.0,
                    initial_prompt=config.STT_INITIAL_PROMPT,
                    no_speech_threshold=0.58,
                    logprob_threshold=-1.05,
                    compression_ratio_threshold=2.4,
                )
                segs = res.get("segments") or []
                if segs:
                    for seg in segs:
                        txt = (seg.get("text") or "").strip()
                        nsp = float(seg.get("no_speech_prob", 0.0))
                        alp = float(seg.get("avg_logprob", 0.0))
                        cr = float(seg.get("compression_ratio", 1.0))
                        if not txt or nsp >= 0.58 or alp <= -1.05 or cr >= 2.4:
                            continue
                        worst_no_speech = max(worst_no_speech, nsp)
                        worst_logprob = min(worst_logprob, alp)
                        parts.append(txt)
                else:
                    raw_t = (res.get("text") or "").strip()
                    if raw_t:
                        parts.append(raw_t)
            elif self.fw_model is not None:
                beam = 1 if fast_partial else config.STT_BEAM_SIZE
                segments, _ = self.fw_model.transcribe(
                    norm_audio,
                    language="en",
                    beam_size=beam,
                    best_of=beam,
                    temperature=0.0,
                    condition_on_previous_text=False,
                    vad_filter=False,
                    without_timestamps=True,
                    initial_prompt=config.STT_INITIAL_PROMPT,
                )
                for seg in segments:
                    txt = (seg.text or "").strip()
                    if not txt or seg.no_speech_prob >= 0.58 or seg.avg_logprob <= -1.05 or seg.compression_ratio >= 2.4:
                        continue
                    worst_no_speech = max(worst_no_speech, seg.no_speech_prob)
                    worst_logprob = min(worst_logprob, seg.avg_logprob)
                    parts.append(txt)

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        text = re.sub(r"\s+", " ", " ".join(parts)).strip()
        if not text:
            return "", elapsed_ms

        norm_low = re.sub(r"[^\w\s]", "", text.lower()).strip()
        dur_s = audio_f32.size / float(config.IN_SAMPLE_RATE)

        if text.lower().strip() in _ALWAYS_HALLUCINATIONS or norm_low in _ALWAYS_HALLUCINATIONS:
            return "", elapsed_ms

        if not fast_partial and norm_low in _DANGLING_PREFIXES:
            print(f"[VoiceWS] Ignored incomplete dangling command fragment: {text!r}", flush=True)
            return "", elapsed_ms

        if norm_low in _SHORT_NOISE_HALLUCINATIONS and (dur_s < 1.7 or worst_no_speech > 0.25 or worst_logprob < -0.60):
            return "", elapsed_ms

        if len(norm_low.split()) == 1 and dur_s < 1.1 and (worst_no_speech > 0.30 or worst_logprob < -0.70):
            return "", elapsed_ms

        return text, elapsed_ms

    async def transcribe(self, audio_f32: np.ndarray, fast_partial: bool = False) -> tuple[str, int]:
        return await asyncio.to_thread(self._transcribe_sync, audio_f32, fast_partial)
