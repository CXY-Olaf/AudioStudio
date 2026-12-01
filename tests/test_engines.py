"""Slow tests: real GPU smoke runs of the two workers over the stdio protocol.

Run with:  run_tests.cmd --slow
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from app import config

pytestmark = pytest.mark.slow

BACKEND = Path(__file__).resolve().parent.parent


def _run_worker(model_id, request_json, timeout=600):
    spec = config.ENGINES[model_id]
    work = config.RUNTIME_DIR / ("slow_%s" % model_id)
    work.mkdir(parents=True, exist_ok=True)
    process = subprocess.run(
        [str(spec["python"]), "-B", "-u", str(spec["worker"])],
        input=json.dumps(request_json) + "\n",
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(work), timeout=timeout,
    )
    assert process.returncode == 0, process.stdout[-2000:] + process.stderr[-2000:]
    return json.loads(process.stdout.strip().splitlines()[-1])


def _assert_real_speech(path):
    import wave
    with wave.open(str(path), "rb") as wav:
        frames = wav.readframes(wav.getnframes())
    peak = max(abs(int.from_bytes(frames[i:i + 2], "little", signed=True)) for i in range(0, len(frames), 2))
    assert peak > 3000, "audio looks silent (peak=%d)" % peak


@pytest.mark.slow
def test_gpt_worker_synthesizes():
    output = config.RUNTIME_DIR / "slow_gpt_out.wav"
    request = {
        "id": 1, "op": "synthesize",
        "params": {
            "text": "This is a smoke test for the GPT engine.",
            "text_lang": "en", "prompt_lang": "en",
            "ref_audio_path": str(config.GPT_BUILTIN_REF),
            "prompt_text": "", "text_split_method": "cut0",
            "top_k": 15, "top_p": 1.0, "temperature": 0.8,
            "batch_size": 1, "seed": 42, "repetition_penalty": 1.35,
            "output_path": str(output),
        },
    }
    response = _run_worker("gpt", request)
    assert response["ok"], response.get("error")
    assert output.exists() and output.stat().st_size > 5000
    _assert_real_speech(output)


@pytest.mark.slow
def test_qwen_worker_synthesizes():
    output = config.RUNTIME_DIR / "slow_qwen_out.wav"
    transcript = (config.QWEN_BUILTIN_TEXT).read_text(encoding="utf-8").strip()
    request = {
        "id": 1, "op": "synthesize",
        "params": {
            "text": "你好，这是 Qwen 引擎的冒烟测试。",
            "language": "Auto",
            "voice_audio": str(config.QWEN_BUILTIN_REF),
            "voice_text": transcript,
            "max_new_tokens": 1024, "seed": 42,
            "output_path": str(output),
        },
    }
    response = _run_worker("qwen", request)
    assert response["ok"], response.get("error")
    assert output.exists() and output.stat().st_size > 5000
    _assert_real_speech(output)
