"""Compose a project timeline into one finished audio file.

All blocks are normalised to the project's sample rate, mono, PCM-16 and then
concatenated with ffmpeg's concat demuxer. Optional EBU R128 loudness
normalisation evens out different models / recordings. Output is WAV (default)
or MP3.
"""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

from . import audio_io, config, db, scheduler


class ComposeError(RuntimeError):
    pass


def _run(args, timeout=900):
    result = subprocess.run(
        [str(config.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True, text=True, timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        raise ComposeError("ffmpeg 处理失败：%s" % (detail[-1] if detail else "未知错误"))


def _effective_duration(segment):
    full = float(segment.get("duration") or 0.0)
    start = float(segment.get("trim_start") or 0.0)
    end = segment.get("trim_end")
    end = float(end) if end is not None else full
    return max(0.0, end - start)


def validate_segments(segments):
    if not segments:
        raise ComposeError("时间轴为空，先添加段落")
    for index, segment in enumerate(segments, start=1):
        kind = segment["kind"]
        if kind == "silence":
            if not segment.get("duration_ms") or segment["duration_ms"] < config.SILENCE_MIN_MS:
                raise ComposeError("第 %d 段（静音）时长无效" % index)
        elif kind == "audio":
            if not segment.get("source_file"):
                raise ComposeError("第 %d 段（导入音频）缺少文件" % index)
            if not db.resolve_data_path(segment["source_file"]).is_file():
                raise ComposeError("第 %d 段（导入音频）文件不存在" % index)
        else:
            if segment.get("status") != "done" or not segment.get("audio_file"):
                raise ComposeError("第 %d 段文字尚未生成完成" % index)
            if not db.resolve_data_path(segment["audio_file"]).is_file():
                raise ComposeError("第 %d 段文字音频文件缺失，请重新生成" % index)


def _render_part(segment, index, temp_dir, rate):
    target = temp_dir / ("%04d.wav" % index)
    kind = segment["kind"]
    if kind == "silence":
        seconds = max(config.SILENCE_MIN_MS, int(segment["duration_ms"])) / 1000.0
        _run(["-f", "lavfi", "-i", "anullsrc=r=%d:cl=mono" % rate,
              "-t", "%.3f" % seconds, "-c:a", "pcm_s16le", str(target)])
        return target

    if kind == "audio":
        source = db.resolve_data_path(segment["source_file"])
        start = float(segment.get("trim_start") or 0.0)
        end = segment.get("trim_end")
        duration = _effective_duration(segment)
        if duration <= 0:
            raise ComposeError("第 %d 段（导入音频）裁剪后时长为 0" % index)
        args = ["-ss", "%.3f" % start, "-i", str(source)]
        if end is not None:
            args += ["-t", "%.3f" % duration]
        args += _fade_args(duration)
        args += ["-vn", "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", str(target)]
        _run(args)
        return target

    source = db.resolve_data_path(segment["audio_file"])
    duration = float(segment.get("duration") or 0.0)
    _run(["-i", str(source), *_fade_args(duration),
          "-vn", "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", str(target)])
    return target


def _fade_args(duration):
    """Short fades avoid clicks at block boundaries without changing duration."""
    fade = 0.005
    if duration <= fade * 2:
        return []
    return ["-af", "afade=t=in:st=0:d=%.3f,afade=t=out:st=%.3f:d=%.3f"
            % (fade, duration - fade, fade)]


def render_sync(render_id):
    """Build the finished file for a render row. Updates DB status as it goes."""
    render = db.get_render(render_id)
    if not render:
        raise ComposeError("成品任务不存在")
    segments = db.list_segments(render["session_id"])
    settings = render.get("settings") or {}
    rate = int(render.get("sample_rate") or 32000)
    fmt = render.get("format") or "wav"
    try:
        validate_segments(segments)
        temp_dir = config.RUNTIME_DIR / "render" / render_id
        temp_dir.mkdir(parents=True, exist_ok=True)
        try:
            parts = [_render_part(segment, index, temp_dir, rate)
                     for index, segment in enumerate(segments, start=1)]
            list_file = temp_dir / "concat.txt"
            list_file.write_text(
                "\n".join("file '%s'" % part.as_posix() for part in parts) + "\n",
                encoding="utf-8")
            merged = temp_dir / "merged.wav"
            _run(["-f", "concat", "-safe", "0", "-i", str(list_file),
                  "-c:a", "pcm_s16le", str(merged)])

            mixed = merged
            if settings.get("normalize", True):
                normalized = temp_dir / "normalized.wav"
                _run(["-i", str(merged), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                      "-ar", str(rate), "-c:a", "pcm_s16le", str(normalized)])
                mixed = normalized

            final = db.resolve_data_path(render["file"])
            final.parent.mkdir(parents=True, exist_ok=True)
            if fmt == "mp3":
                _run(["-i", str(mixed), "-codec:a", "libmp3lame", "-q:a", "2", str(final)])
            else:
                shutil.copyfile(str(mixed), str(final))

            duration, _ = audio_io.probe_media(final)
            return db.set_render_status(render_id, "done", duration=duration)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
    except Exception as exc:
        return db.set_render_status(render_id, "failed", error=str(exc)[:500])


async def run_render(render_id):
    db.set_render_status(render_id, "running")
    scheduler.push_render(render_id)
    await asyncio.to_thread(render_sync, render_id)
    scheduler.push_render(render_id)
