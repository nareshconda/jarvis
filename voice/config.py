"""
Settings of the voice program: speech in, speech out, both at once.
Everything has a working default. Change a value in the .env at the top of the repository (or point JARVIS_ENV_FILE at another one).
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(os.getenv("JARVIS_ENV_FILE") or BASE_DIR.parent / ".env", interpolate=False)


def _first_user() -> str:
    return (os.getenv("JARVIS_DEFAULT_USER") or os.getenv("JARVIS_USERS", "").split(":", 1)[0] or "me").strip().strip("'\"")


ASSISTANT = os.getenv("JARVIS_ASSISTANT_NAME", "Jarvis").strip() or "Jarvis"
DEFAULT_USER = _first_user()                     # who is talking at the desk, where there is no login
# The password between the Jarvis server and this program. Both read it from .env; without it this program doesn't start.
TOKEN = os.getenv("JARVIS_VOICE_TOKEN", "").strip()
MODELS_DIR = BASE_DIR / "models"
STATIC_DIR = BASE_DIR / "static"
CERTS_DIR = BASE_DIR / "certs"

HTTP_HOST = os.getenv("VOICE_HOST", "0.0.0.0")
HTTP_PORT = int(os.getenv("VOICE_HTTP_PORT", "8770"))
HTTPS_PORT = int(os.getenv("VOICE_HTTPS_PORT", "8771"))

# The Jarvis server: it knows your home, notes and chats, and answers
JARVIS_SERVER_URL = os.getenv("VOICE_JARVIS_URL", f"http://127.0.0.1:{os.getenv('JARVIS_HTTP_PORT', '5006')}").rstrip("/")
USE_JARVIS_BRAIN = os.getenv("VOICE_USE_JARVIS_BRAIN", "1") != "0"

# Audio sample rates
IN_SAMPLE_RATE = 16000
OUT_SAMPLE_RATE = 24000
VAD_FRAME_SAMPLES = 512     # 32 ms @ 16 kHz

# Silero VAD v5 thresholds
SILERO_MODEL_PATH = os.getenv("SILERO_MODEL_PATH", str(MODELS_DIR / "silero_vad.onnx"))
VAD_START_THRESHOLD = float(os.getenv("VAD_START_THRESHOLD", "0.56"))
VAD_END_THRESHOLD = float(os.getenv("VAD_END_THRESHOLD", "0.35"))
VAD_START_MIN_RMS = float(os.getenv("VAD_START_MIN_RMS", "0.012"))
VAD_START_FRAMES = int(os.getenv("VAD_START_FRAMES", "4"))        # 128 ms sustained speech to open turn
VAD_SILENCE_MS = int(os.getenv("VAD_SILENCE_MS", "740"))          # a pause this long ends your turn
VAD_SHORT_UTTERANCE_EXTRA_SILENCE_MS = int(os.getenv("VAD_SHORT_EXTRA_SILENCE_MS", "240"))
VAD_PREROLL_FRAMES = int(os.getenv("VAD_PREROLL_FRAMES", "12"))   # 384 ms preroll so leading consonant is never clipped
VAD_MIN_SPEECH_MS = int(os.getenv("VAD_MIN_SPEECH_MS", "300"))
VAD_MAX_UTTERANCE_S = float(os.getenv("VAD_MAX_UTTERANCE_S", "25.0"))

# User -> Jarvis Barge-in + Post-Playback Echo Shield
VAD_BARGE_IN_THRESHOLD = float(os.getenv("VAD_BARGE_IN_THRESHOLD", "0.84"))
VAD_BARGE_IN_MIN_RMS = float(os.getenv("VAD_BARGE_IN_MIN_RMS", "0.038"))
VAD_BARGE_IN_FRAMES = int(os.getenv("VAD_BARGE_IN_FRAMES", "10"))  # ~256 ms intentional speech to interrupt
# Voice "mute" spotter: short user bursts heard WHILE Jarvis is speaking (below barge-in strength) get a fast STT check
MUTE_SPOT_MIN_RMS = float(os.getenv("VOICE_MUTE_SPOT_MIN_RMS", "0.016"))
MUTE_SPOT_MIN_VOICED_MS = int(os.getenv("VOICE_MUTE_SPOT_MIN_VOICED_MS", "128"))
MUTE_SPOT_MAX_MS = int(os.getenv("VOICE_MUTE_SPOT_MAX_MS", "2400"))
MUTE_SPOT_GAP_MS = int(os.getenv("VOICE_MUTE_SPOT_GAP_MS", "320"))
POST_PLAYBACK_COOLDOWN_S = float(os.getenv("VOICE_POST_PLAYBACK_COOLDOWN_S", "0.60"))

# Jarvis -> User Proactive Interjection ("Active Listening" mid-speech check)
PROACTIVE_INTERJECT_DEFAULT = os.getenv("VOICE_PROACTIVE_INTERJECT", "1") != "0"
INTERJECT_FIRST_MS = int(os.getenv("VOICE_INTERJECT_FIRST_MS", "1800"))
INTERJECT_INTERVAL_MS = int(os.getenv("VOICE_INTERJECT_INTERVAL_MS", "1600"))
INTERJECT_GRACE_S = float(os.getenv("VOICE_INTERJECT_GRACE_S", "0.95"))

# Speech to text: "mlx" on a Mac with Apple silicon, "faster-whisper" anywhere else, "auto" picks for you
STT_BACKEND = os.getenv("VOICE_STT_BACKEND", "auto").strip().lower()
STT_MODEL = os.getenv("VOICE_STT_MODEL", "mlx-community/whisper-large-v3-turbo")
STT_FALLBACK_MODEL = os.getenv("VOICE_STT_FALLBACK_MODEL", "small.en")
STT_DEVICE = os.getenv("VOICE_STT_DEVICE", "auto")          # faster-whisper: auto, cpu or cuda
STT_COMPUTE_TYPE = os.getenv("VOICE_STT_COMPUTE", "default")
STT_CPU_THREADS = int(os.getenv("VOICE_STT_THREADS", "6"))
STT_BEAM_SIZE = int(os.getenv("VOICE_STT_BEAM_SIZE", "2"))
# Words it should expect to hear. Add the names of your rooms, devices and people: VOICE_STT_WORDS=work room, Anna, Plex
STT_INITIAL_PROMPT = os.getenv("VOICE_STT_PROMPT") or ", ".join(w for w in (
    ASSISTANT, os.getenv("VOICE_STT_WORDS", "").strip(" ,"), "turn on the lights, turn off the lights, TV, Home Assistant, WhatsApp, Spotify, Gmail, "
    "go to sleep, stop listening, that's all, mute, mute yourself, mute the mic.") if w)

# Local LLM fallback & fast interjection judge (Ollama on this computer): only used when the Jarvis server can't be reached
OLLAMA_URL = os.getenv("VOICE_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("VOICE_OLLAMA_MODEL", "llama3.2:latest")
OLLAMA_KEEP_ALIVE = os.getenv("VOICE_OLLAMA_KEEP_ALIVE", "30m")
OLLAMA_NUM_CTX = int(os.getenv("VOICE_OLLAMA_NUM_CTX", "2048"))
MAX_HISTORY_TURNS = int(os.getenv("VOICE_MAX_HISTORY_TURNS", "8"))

SYSTEM_PROMPT = os.getenv(
    "VOICE_SYSTEM_PROMPT",
    (
        f"You are {ASSISTANT}, a sharp, concise, natural-sounding voice assistant running at home. "
        "Keep answers brief and conversational—1 to 3 short sentences unless asked for detail. "
        "If your previous reply ends with [interrupted by user], the user cut you off mid-answer; "
        "immediately follow their new instruction about that topic without introducing yourself. "
        "Speak plain English suitable for text-to-speech: never output markdown, bullet points, asterisks, "
        "code blocks, or emojis."
    ),
)

# Text to speech (Kokoro FastAPI)
KOKORO_URL = os.getenv("VOICE_KOKORO_URL", "http://127.0.0.1:8880/v1/audio/speech")
KOKORO_VOICE = os.getenv("VOICE_KOKORO_VOICE", "bm_daniel(8)+bm_george(2)")
KOKORO_SPEED = float(os.getenv("VOICE_KOKORO_SPEED", "1.1"))
KOKORO_PCM_CHUNK_BYTES = int(os.getenv("VOICE_PCM_CHUNK_BYTES", "4800"))
