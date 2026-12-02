"""Central configuration: paths, ports, engines, defaults.

Every filesystem location used by the studio resolves from here. The user's
data lives under data/ only; caches and logs under .runtime/; installed model
directories are read-only inputs.
"""

import json
import os
import shutil
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent.parent  # code repository root
COLLECTION = PROJECT.parent  # workspace root: data + model live beside the code

# -- user data (single source of truth, kept outside the code folder) --
DATA_DIR = Path(os.environ.get("STUDIO_DATA_DIR") or (COLLECTION / "data")).resolve()
DB_PATH = DATA_DIR / "studio.db"
AUDIO_DIR = DATA_DIR / "audio"
VOICES_DIR = DATA_DIR / "voices"
UPLOADS_DIR = DATA_DIR / "uploads"
BACKUPS_DIR = DATA_DIR / "backups"
EXPORTS_DIR = DATA_DIR / "exports"

# -- runtime artifacts (not user data) --
RUNTIME_DIR = Path(os.environ.get("STUDIO_RUNTIME_DIR") or (PROJECT / ".runtime")).resolve()
LOGS_DIR = RUNTIME_DIR / "logs"

# -- installed model deployments (read-only) --
MODEL_ROOT = Path(os.environ.get("STUDIO_MODEL_ROOT") or (COLLECTION / "model")).resolve()
GPT_ROOT = MODEL_ROOT / "GPT-SoVITS-v3lora-20250228"
QWEN_ROOT = MODEL_ROOT / "Qwen3-TTS"

def _qwen_model_dir(env_name, preferred, fallback=None):
    configured = os.environ.get(env_name)
    if configured:
        return Path(configured).resolve()
    has_weights = (preferred / "config.json").is_file() and any(preferred.glob("*.safetensors"))
    if has_weights or not fallback:
        return preferred.resolve()
    return fallback.resolve() if fallback.is_dir() else preferred.resolve()


# Keep the old 0.6B Base as a transition fallback until the 1.7B download is complete.
QWEN_BASE_MODEL_DIR = _qwen_model_dir(
    "STUDIO_QWEN_MODEL_DIR", QWEN_ROOT / "models" / "Qwen3-TTS-12Hz-1.7B-Base",
    QWEN_ROOT / "models" / "Qwen3-TTS-12Hz-0.6B-Base")
QWEN_CUSTOM_MODEL_DIR = _qwen_model_dir(
    "STUDIO_QWEN_CUSTOM_MODEL_DIR", QWEN_ROOT / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice")
QWEN_DESIGN_MODEL_DIR = _qwen_model_dir(
    "STUDIO_QWEN_DESIGN_MODEL_DIR", QWEN_ROOT / "models" / "Qwen3-TTS-12Hz-1.7B-VoiceDesign")
QWEN_ENGINE_NAME = "Qwen3-TTS 1.7B" if "1.7B" in QWEN_BASE_MODEL_DIR.name else "Qwen3-TTS 0.6B"

GPT_PYTHON = GPT_ROOT / "runtime" / "python.exe"
QWEN_PYTHON = QWEN_ROOT / "runtime" / "Scripts" / "python.exe"


def _resolve_tool(env_name, bundled, command):
    """Prefer an explicit env path, then the model bundle, then PATH."""
    configured = os.environ.get(env_name)
    if configured:
        return Path(configured).resolve()
    if bundled.is_file():
        return bundled.resolve()
    found = shutil.which(command)
    return Path(found).resolve() if found else bundled


FFMPEG = _resolve_tool("STUDIO_FFMPEG", GPT_ROOT / "ffmpeg.exe", "ffmpeg")
FFPROBE = _resolve_tool("STUDIO_FFPROBE", GPT_ROOT / "ffprobe.exe", "ffprobe")

# builtin reference material ships with the studio itself (copied into data/voices at first start)
ASSETS_DIR = PROJECT / "assets" / "builtin"
SAMPLES_DIR = ASSETS_DIR / "samples"

# the backend serves the UI itself, so page and API share one origin
FRONTEND_DIR = PROJECT / "frontend"

# hidden from every voice picker/catalog; kept in existing data for old segments
HIDDEN_VOICE_NAMES = {"示例音色·中（内置）"}

# demo voices seeded into data/voices (kind=builtin, read-only in the UI)
BUILTIN_VOICES = {
    "gpt": [
        {"name": "LibriTTS（内置）", "file": "gpt_libritts.wav", "transcript": ""},
        {"name": "HiFiTTS（内置）", "file": "gpt_hifitts.wav", "transcript": ""},
    ],
    "qwen": [
        {"name": "示例音色·英（内置）", "file": "qwen_example.wav", "transcript_file": "qwen_example.txt"},
    ],
}

# demo clips for the option menus, seeded into data/samples
SAMPLES = [
    {"id": "gpt_en", "model": "gpt", "language": "英文", "file": "gpt_en.wav"},
    {"id": "gpt_zh", "model": "gpt", "language": "中文", "file": "gpt_zh.wav"},
    {"id": "gpt_ja", "model": "gpt", "language": "日文", "file": "gpt_ja.wav"},
    {"id": "qwen_zh", "model": "qwen", "language": "中文", "file": "qwen_zh.wav"},
    {"id": "qwen_en", "model": "qwen", "language": "英文", "file": "qwen_en.wav"},
]

# compatibility helpers kept for tests and legacy callers
GPT_BUILTIN_REF = ASSETS_DIR / "gpt_libritts.wav"
QWEN_BUILTIN_REF = ASSETS_DIR / "qwen_example.wav"
QWEN_BUILTIN_TEXT = ASSETS_DIR / "qwen_example.txt"

# -- network --
BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = int(os.environ.get("STUDIO_BACKEND_PORT", "5302"))
FRONTEND_ORIGINS = ["http://127.0.0.1:5301", "http://localhost:5301"]

# -- engine definitions --
ENGINES = {
    "gpt": {
        "id": "gpt",
        "name": "GPT-SoVITS v2",
        "worker": Path(__file__).resolve().parent / "workers" / "worker_gpt.py",
        "python": GPT_PYTHON,
        "cwd": GPT_ROOT,  # Chinese/Japanese text frontends resolve bundled data relatively
        "languages": ["中文", "英文", "日文"],
        "default_language": "英文",
        "sample_rate": 32000,
        "params": {  # names as understood by the GPT engine
            "text_lang": "en",
            "prompt_lang": "en",
            "top_k": 15,
            "top_p": 1.0,
            "temperature": 0.8,
            "seed": 42,
            "repetition_penalty": 1.35,
            "batch_size": 1,
            "text_split_method": "cut0",
        },
    },
    "qwen": {
        "id": "qwen",
        "name": QWEN_ENGINE_NAME,
        "worker": Path(__file__).resolve().parent / "workers" / "worker_qwen.py",
        "python": QWEN_PYTHON,
        "languages": ["自动", "中文", "英文", "日文", "韩文", "德文", "法文", "俄文",
                      "葡萄牙文", "西班牙文", "意大利文"],
        "default_language": "自动",
        "sample_rate": 24000,
        "params": {
            "max_new_tokens": 1024,
            "seed": 42,
        },
    },
}

MOCK = os.environ.get("STUDIO_ENGINE_MOCK") == "1"
ENGINE_IDLE_SECONDS = 30 * 60
ENGINE_START_TIMEOUT = 120.0
ENGINE_REQUEST_TIMEOUT = 600.0
BACKUP_KEEP = 30
AUDIO_MAX_BYTES = 20 * 1024 * 1024
MATERIAL_MAX_BYTES = 200 * 1024 * 1024
VOICE_MIN_SECONDS = 3
VOICE_MAX_SECONDS = 30
SILENCE_MIN_MS = 10
SILENCE_MAX_MS = 10 * 60 * 1000
PROJECT_SAMPLE_RATES = (32000, 44100, 48000)
PROJECT_FORMATS = ("wav", "mp3")

DEFAULT_SETTINGS = {
    "default_model": "gpt",
    "default_language": {"gpt": "英文", "qwen": "自动"},
    "default_voice": {"gpt": "", "qwen": ""},
    "params": {model_id: dict(spec["params"]) for model_id, spec in ENGINES.items()},
    "speed": 1.0,
    "autoplay": False,
}

_LOCK_MAP = {}


def ensure_dirs():
    for path in (DATA_DIR, AUDIO_DIR, VOICES_DIR, UPLOADS_DIR, BACKUPS_DIR, EXPORTS_DIR,
                 DATA_DIR / "samples", LOGS_DIR, RUNTIME_DIR, RUNTIME_DIR / "tmp",
                 RUNTIME_DIR / "render"):
        path.mkdir(parents=True, exist_ok=True)


def load_settings(db):
    """Merge stored settings over the defaults; returns a plain dict."""
    merged = json.loads(json.dumps(DEFAULT_SETTINGS))
    if db is None:
        return merged
    for key, value in db.all_settings().items():
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            continue
        if key in ("default_language", "default_voice") and isinstance(parsed, dict):
            merged[key].update(parsed)
        elif key == "params" and isinstance(parsed, dict):
            for model_id, params in parsed.items():
                if model_id in merged["params"] and isinstance(params, dict):
                    merged["params"][model_id].update(params)
        else:
            merged[key] = parsed
    return merged
