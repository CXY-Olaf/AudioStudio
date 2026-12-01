"""Audio post-processing: speed change (pitch-preserving) and WAV inspection.

Uses the ffmpeg binary shipped with the GPT-SoVITS deployment. Worker output is
PCM-16 WAV at the model's native rate; atempo preserves pitch.
"""

import json
import shutil
import subprocess
import wave

from . import config

MIN_SPEED = 0.5
MAX_SPEED = 2.0


def apply_speed(source_path, target_path, speed):
    """Return the duration in seconds after any processing."""
    speed = float(speed or 1.0)
    if not 0.5 <= speed <= 2.0:
        raise ValueError("Speed must be between 0.5 and 2.0")
    if abs(speed - 1.0) < 1e-6:
        if source_path != target_path:
            shutil.copyfile(str(source_path), str(target_path))
        return duration_seconds(target_path)
    subprocess.run(
        [str(config.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(source_path), "-af", "atempo=%.8f" % speed,
         "-c:a", "pcm_s16le", str(target_path)],
        check=True, capture_output=True, timeout=300,
    )
    return duration_seconds(target_path)


def duration_seconds(path):
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() / wav.getframerate()


def probe_media(path):
    """Return (duration_seconds, sample_rate) for any audio ffmpeg can decode."""
    result = subprocess.run(
        [str(config.FFPROBE), "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise ValueError("无法识别音频文件：%s" % (result.stderr.strip()[-200:] or "未知格式"))
    data = json.loads(result.stdout or "{}")
    duration = float((data.get("format") or {}).get("duration") or 0)
    rate = 0
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "audio":
            rate = int(stream.get("sample_rate") or 0)
            break
    return duration, rate


def convert_to_wav(source_path, target_path, rate=32000):
    """Convert any decodable audio to mono PCM-16 WAV at the given sample rate."""
    result = subprocess.run(
        [str(config.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(source_path), "-ac", "1", "-ar", str(rate),
         "-c:a", "pcm_s16le", str(target_path)],
        capture_output=True, text=True, timeout=300,
    )
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        raise ValueError("音频转换失败：%s" % (detail[-1] if detail else "未知错误"))
