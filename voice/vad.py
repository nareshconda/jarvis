"""
Silero VAD v5 (ONNX) real-time speech detector, user barge-in controller,
and live mid-speech audio snapshotter for Jarvis proactive interjections.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time
from typing import List, Optional
import numpy as np
import onnxruntime as ort

import config


class SileroONNXEngine:
    def __init__(self, model_path: str = config.SILERO_MODEL_PATH):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            model_path, sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._sr = np.array(config.IN_SAMPLE_RATE, dtype=np.int64)

    def infer_frame(
        self, frame_f32: np.ndarray, state: np.ndarray, context: np.ndarray
    ) -> tuple[float, np.ndarray, np.ndarray]:
        x = np.concatenate([context, frame_f32.reshape(1, -1)], axis=1)
        out, next_state = self.session.run(
            None, {"input": x, "state": state, "sr": self._sr}
        )
        prob = float(out[0][0])
        next_context = x[:, -64:]
        return prob, next_state, next_context


@dataclass
class VADEvent:
    kind: str  # "barge_in" | "speech_start" | "speech_progress" | "speech_end" | "meter" | "busy_burst"
    prob: float
    rms: float
    audio: Optional[np.ndarray] = None
    duration_ms: int = 0
    voiced_ms: int = 0


class SileroVADSession:
    FRAME_BYTES = config.VAD_FRAME_SAMPLES * 2
    FRAME_MS = (config.VAD_FRAME_SAMPLES * 1000) // config.IN_SAMPLE_RATE  # 32 ms

    def __init__(self, engine: SileroONNXEngine):
        self.engine = engine
        self.start_threshold = config.VAD_START_THRESHOLD
        self.start_min_rms = getattr(config, 'VAD_START_MIN_RMS', 0.013)
        self.end_threshold = config.VAD_END_THRESHOLD
        self.silence_ms = config.VAD_SILENCE_MS
        self.barge_in_threshold = config.VAD_BARGE_IN_THRESHOLD
        self.barge_in_min_rms = config.VAD_BARGE_IN_MIN_RMS
        self.barge_in_frames_req = config.VAD_BARGE_IN_FRAMES

        # Grace window right after Jarvis proactively cuts in so user's trailing syllable doesn't cancel Jarvis
        self.barge_in_grace_until = 0.0

        self._raw_buf = bytearray()
        self.reset_rnn()
        self.reset_utterance()

    def set_interject_grace(self, seconds: float = config.INTERJECT_GRACE_S):
        self.barge_in_grace_until = time.monotonic() + seconds
        self.reset_utterance()

    def reset_rnn(self):
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, 64), dtype=np.float32)

    def reset_utterance(self):
        self.in_speech = False
        self._preroll: deque[np.ndarray] = deque(maxlen=config.VAD_PREROLL_FRAMES)
        self._speech_frames: List[np.ndarray] = []
        self._voiced_frames = 0
        self._start_streak = 0
        self._barge_streak = 0
        self._silence_frames = 0
        self._frame_counter = 0
        self._last_peek_voiced_ms = 0
        self._reset_busy_burst()

    def _reset_busy_burst(self):
        self._burst_frames: List[np.ndarray] = []
        self._burst_voiced = 0
        self._burst_silence = 0
        self._burst_overflow = False

    def _track_busy_burst(self, frame_f32: np.ndarray, prob: float, rms: float, events: List["VADEvent"]):
        """While Jarvis speaks, collect short user bursts (e.g. "mute") that are too soft/short to barge in."""
        if not self._burst_frames:
            if prob >= self.start_threshold and rms >= config.MUTE_SPOT_MIN_RMS:
                # preroll already holds this frame; keep ~190 ms of lead-in so the first consonant survives
                self._burst_frames = list(self._preroll)[-6:]
                self._burst_voiced = 1
                self._burst_silence = 0
                self._burst_overflow = False
            return
        if not self._burst_overflow:
            self._burst_frames.append(frame_f32)
        if prob >= self.end_threshold:
            self._burst_voiced += 1
            self._burst_silence = 0
        else:
            self._burst_silence += 1
        if len(self._burst_frames) * self.FRAME_MS > config.MUTE_SPOT_MAX_MS:
            # Continuous talk (likely Jarvis echo): drop it, wait for a gap before arming again
            self._burst_overflow = True
            self._burst_frames = self._burst_frames[:1]
        if self._burst_silence * self.FRAME_MS >= config.MUTE_SPOT_GAP_MS:
            if not self._burst_overflow and self._burst_voiced * self.FRAME_MS >= config.MUTE_SPOT_MIN_VOICED_MS:
                events.append(
                    VADEvent(
                        kind="busy_burst",
                        prob=prob,
                        rms=rms,
                        audio=np.concatenate(self._burst_frames),
                        voiced_ms=self._burst_voiced * self.FRAME_MS,
                    )
                )
            self._reset_busy_burst()

    def peek_speech_audio(self) -> Optional[np.ndarray]:
        if not self.in_speech or not self._speech_frames:
            return None
        return np.concatenate(self._speech_frames)

    def update_config(self, data: dict):
        if "vad_threshold" in data:
            self.start_threshold = max(0.15, min(0.95, float(data["vad_threshold"])))
            self.end_threshold = max(0.10, self.start_threshold - 0.15)
        if "silence_ms" in data:
            self.silence_ms = max(250, min(2000, int(data["silence_ms"])))
        if "barge_in_threshold" in data:
            self.barge_in_threshold = max(0.25, min(0.98, float(data["barge_in_threshold"])))

    def feed_pcm16(self, pcm_bytes: bytes, assistant_busy: bool) -> List[VADEvent]:
        self._raw_buf.extend(pcm_bytes)
        events: List[VADEvent] = []
        now_mono = time.monotonic()

        while len(self._raw_buf) >= self.FRAME_BYTES:
            chunk = bytes(self._raw_buf[: self.FRAME_BYTES])
            del self._raw_buf[: self.FRAME_BYTES]

            frame_i16 = np.frombuffer(chunk, dtype="<i2")
            frame_f32 = frame_i16.astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(frame_f32 * frame_f32)))

            prob, self._state, self._context = self.engine.infer_frame(
                frame_f32, self._state, self._context
            )
            self._frame_counter += 1

            if self._frame_counter % 3 == 0:
                events.append(VADEvent(kind="meter", prob=prob, rms=rms))

            # Ignore user mic frames briefly right after Jarvis proactively cuts in
            if now_mono < self.barge_in_grace_until:
                continue

            # 1. Assistant busy -> watch for sustained user Barge-In
            if assistant_busy and not self.in_speech:
                self._preroll.append(frame_f32)
                self._track_busy_burst(frame_f32, prob, rms, events)
                if prob >= self.barge_in_threshold and rms >= self.barge_in_min_rms:
                    self._barge_streak += 1
                    if self._barge_streak >= self.barge_in_frames_req:
                        self.in_speech = True
                        self._speech_frames = list(self._preroll)
                        self._voiced_frames = self._barge_streak
                        self._silence_frames = 0
                        self._barge_streak = 0
                        self._last_peek_voiced_ms = 0
                        self._reset_busy_burst()
                        assistant_busy = False
                        events.append(VADEvent(kind="barge_in", prob=prob, rms=rms))
                        events.append(VADEvent(kind="speech_start", prob=prob, rms=rms))
                else:
                    self._barge_streak = max(0, self._barge_streak - 1)
                continue

            if self._burst_frames:
                self._reset_busy_burst()

            # 2. Idle -> Speech Start
            if not self.in_speech:
                self._preroll.append(frame_f32)
                if prob >= self.start_threshold and rms >= self.start_min_rms:
                    self._start_streak += 1
                    if self._start_streak >= config.VAD_START_FRAMES:
                        self.in_speech = True
                        self._speech_frames = list(self._preroll)
                        self._voiced_frames = self._start_streak
                        self._silence_frames = 0
                        self._start_streak = 0
                        self._last_peek_voiced_ms = 0
                        events.append(VADEvent(kind="speech_start", prob=prob, rms=rms))
                else:
                    self._start_streak = 0
                continue

            # 3. Ongoing User Speech -> accumulate & emit periodic speech_progress for proactive interjection
            self._speech_frames.append(frame_f32)
            if prob >= self.end_threshold:
                self._voiced_frames += 1
                self._silence_frames = 0
            else:
                self._silence_frames += 1

            voiced_ms = self._voiced_frames * self.FRAME_MS
            next_peek_target = (
                config.INTERJECT_FIRST_MS
                if self._last_peek_voiced_ms == 0
                else self._last_peek_voiced_ms + config.INTERJECT_INTERVAL_MS
            )
            if voiced_ms >= next_peek_target:
                self._last_peek_voiced_ms = voiced_ms
                events.append(
                    VADEvent(
                        kind="speech_progress",
                        prob=prob,
                        rms=rms,
                        audio=np.concatenate(self._speech_frames),
                        voiced_ms=voiced_ms,
                    )
                )

            silence_elapsed_ms = self._silence_frames * self.FRAME_MS
            total_elapsed_s = (len(self._speech_frames) * self.FRAME_MS) / 1000.0

            eff_silence_ms = self.silence_ms + (getattr(config, 'VAD_SHORT_UTTERANCE_EXTRA_SILENCE_MS', 240) if voiced_ms < 750 else 0)
            if silence_elapsed_ms >= eff_silence_ms or total_elapsed_s >= config.VAD_MAX_UTTERANCE_S:
                audio = np.concatenate(self._speech_frames) if self._speech_frames else np.zeros(0, dtype=np.float32)
                peak_rms = float(np.sqrt(np.mean(audio * audio))) if audio.size else 0.0
                self.reset_utterance()

                if voiced_ms >= config.VAD_MIN_SPEECH_MS and peak_rms >= 0.011:
                    dur_ms = int((audio.size * 1000) // config.IN_SAMPLE_RATE)
                    events.append(
                        VADEvent(kind="speech_end", prob=prob, rms=peak_rms, audio=audio, duration_ms=dur_ms, voiced_ms=voiced_ms)
                    )
                else:
                    events.append(VADEvent(kind="speech_end", prob=prob, rms=peak_rms, audio=None, duration_ms=0))

        return events
