"""
Non-blocking bridge from jarvis-voice-ws -> Brain HUD (jarvis-brain) (http://127.0.0.1:8787).
Pushes live `listening`, `thinking`, `idle` state transitions to `/event` and
40 ms PCM16 loudness envelopes from streaming 24 kHz Kokoro chunks to `/speak_envelope`,
so the Home Assistant Ingress Brain HUD animates automatically for desk, web, and mobile turns.
"""
from __future__ import annotations

from array import array
import asyncio
import os
from pathlib import Path
import sys
import time
from typing import List, Optional

import httpx


def _load_hud_config() -> tuple[str, str]:
    url = os.getenv("JARVIS_HUD_URL", "").strip()
    token = os.getenv("JARVIS_HUD_TOKEN", "").strip()
    env_path = Path(os.getenv("JARVIS_ASK_ENV", str(Path.home() / "mac-brain-ask" / "ask.env")))
    cfg = {}
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    cfg[k.strip()] = v.strip().strip('"').strip("'")
        except OSError:
            pass
    if not url:
        port = cfg.get("PORT", "8787")
        url = f"http://127.0.0.1:{port}"
    if not token:
        token = cfg.get("TOKEN", "")
    return url.rstrip("/"), token


class MacBrainHUDBridge:
    def __init__(self) -> None:
        self.base_url, self.token = _load_hud_config()
        self.enabled = bool(self.token) and os.getenv("JARVIS_HUD", "1") != "0"
        self._client = httpx.AsyncClient(timeout=2.0)
        self._last_state: str = ""
        self._last_state_mono: float = 0.0

    async def close(self) -> None:
        try:
            await self._client.aclose()
        except Exception:
            pass

    def emit_state(self, kind: str) -> None:
        """Fire-and-forget state update ('listening' | 'thinking' | 'idle')."""
        if not self.enabled or kind not in ("listening", "thinking", "idle"):
            return
        now = time.monotonic()
        if kind == self._last_state and (now - self._last_state_mono) < 0.25:
            return
        self._last_state = kind
        self._last_state_mono = now
        asyncio.create_task(self._get_event(kind))

    async def _get_event(self, kind: str) -> None:
        try:
            await self._client.get(
                f"{self.base_url}/event",
                params={"type": kind},
                headers={"X-Token": self.token},
            )
        except Exception:
            pass

    def emit_envelope(
        self,
        env: List[float],
        step: float = 0.04,
        duration: Optional[float] = None,
        delay: float = 0.0,
        text: str = "",
    ) -> None:
        if not self.enabled or not env:
            return
        self._last_state = "speaking"
        self._last_state_mono = time.monotonic()
        dur = round(len(env) * step, 2) if duration is None else round(duration, 2)
        payload = {
            "env": env,
            "step": step,
            "duration": dur,
            "delay": round(max(0.0, delay), 3),
            "text": (text or "").strip()[:6000],
        }
        asyncio.create_task(self._post_envelope(payload))

    def emit_barge_in(self) -> None:
        """Zeroes any active HUD speaking envelope immediately, then switches HUD to listening."""
        if not self.enabled:
            return
        self._last_state = "listening"
        self._last_state_mono = time.monotonic()
        asyncio.create_task(self._barge_in_seq())

    async def _barge_in_seq(self) -> None:
        await self._post_envelope({"env": [0.0], "step": 0.04, "duration": 0.01, "delay": 0.0, "text": ""})
        await self._get_event("listening")

    def emit_idle_now(self) -> None:
        """Zeroes any active HUD speaking envelope immediately, then switches HUD to idle/muted."""
        if not self.enabled:
            return
        self._last_state = "idle"
        self._last_state_mono = time.monotonic()
        asyncio.create_task(self._idle_now_seq())

    async def _idle_now_seq(self) -> None:
        await self._post_envelope({"env": [0.0], "step": 0.04, "duration": 0.01, "delay": 0.0, "text": ""})
        await self._get_event("idle")

    async def _post_envelope(self, payload: dict) -> None:
        try:
            await self._client.post(
                f"{self.base_url}/speak_envelope",
                json=payload,
                headers={"X-Token": self.token},
            )
        except Exception:
            pass


class TurnHUDEnvelopeTracker:
    """
    Accumulates 24 kHz 16-bit signed mono PCM chunks into 40 ms RMS frames
    and streams smooth remaining-envelope updates to the Brain HUD (jarvis-brain).
    """

    def __init__(self, bridge: MacBrainHUDBridge, sample_rate: int = 24000, step: float = 0.04) -> None:
        self.bridge = bridge
        self.sample_rate = sample_rate
        self.step = step
        self.hop_samples = max(1, int(sample_rate * step))
        self.hop_bytes = self.hop_samples * 2
        self._carry = bytearray()
        self._raw_rms: List[float] = []
        self._peak: float = 2200.0
        self._play_start_mono: Optional[float] = None
        self._last_push_mono: float = 0.0
        self._sent_first: bool = False
        self._latest_text: str = ""

    def set_text(self, text: str) -> None:
        if text:
            self._latest_text = text

    def add_pcm_chunk(self, pcm_bytes: bytes, text: str = "") -> None:
        if text:
            self._latest_text = text
        if not pcm_bytes:
            return
        now = time.monotonic()
        if self._play_start_mono is None:
            self._play_start_mono = now

        self._carry.extend(pcm_bytes)
        usable = (len(self._carry) // self.hop_bytes) * self.hop_bytes
        if usable > 0:
            chunk_bytes = bytes(self._carry[:usable])
            del self._carry[:usable]
            if sys.byteorder != "little":
                arr = array("h")
                arr.frombytes(chunk_bytes)
                arr.byteswap()
            else:
                arr = array("h", chunk_bytes)
            hs = self.hop_samples
            for i in range(0, len(arr), hs):
                seg = arr[i : i + hs]
                if seg:
                    rms = (sum(s * s for s in seg) / len(seg)) ** 0.5
                    self._raw_rms.append(rms)
                    if rms > self._peak:
                        self._peak = rms

        if not self._raw_rms:
            return

        if not self._sent_first:
            self._sent_first = True
            self._last_push_mono = now
            self._push_remaining(now, initial=True)
        elif (now - self._last_push_mono) >= 0.45:
            self._last_push_mono = now
            self._push_remaining(now, initial=False)

    def flush(self, final_text: str = "") -> None:
        if final_text:
            self._latest_text = final_text
        if len(self._carry) >= 2:
            even = (len(self._carry) // 2) * 2
            arr = array("h", bytes(self._carry[:even]))
            if sys.byteorder != "little":
                arr.byteswap()
            self._carry.clear()
            if arr:
                rms = (sum(s * s for s in arr) / len(arr)) ** 0.5
                self._raw_rms.append(rms)
                if rms > self._peak:
                    self._peak = rms
        if self._raw_rms:
            self._push_remaining(time.monotonic(), initial=not self._sent_first)
            self._sent_first = True

    def _push_remaining(self, now: float, initial: bool) -> None:
        if not self._raw_rms or self._play_start_mono is None:
            return
        elapsed = max(0.0, now - self._play_start_mono)
        idx = 0 if initial else min(len(self._raw_rms) - 1, int(elapsed / self.step))
        rem_raw = self._raw_rms[idx:]
        if not rem_raw:
            return
        pk = max(self._peak, 1.0)
        norm = [round(min(1.0, (e / pk) ** 0.8), 3) for e in rem_raw]
        self.bridge.emit_envelope(
            env=norm,
            step=self.step,
            duration=round(len(norm) * self.step, 2),
            delay=0.02 if initial else 0.0,
            text=self._latest_text,
        )
