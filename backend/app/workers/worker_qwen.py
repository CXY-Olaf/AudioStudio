"""Qwen3-TTS worker: persistent stdio JSON-lines server (runs under the Qwen
venv Python). Model loads lazily, voice prompts are cached per reference."""

import json
import os
from pathlib import Path
import sys

DEFAULT_MODEL_DIR = (Path(__file__).resolve().parents[4] / "model" / "Qwen3-TTS" /
                     "models" / "Qwen3-TTS-12Hz-0.6B-Base")
MODEL_DIR = Path(os.environ.get("STUDIO_QWEN_MODEL_DIR") or DEFAULT_MODEL_DIR)

_model = None
_prompt = None
_prompt_key = None


def _ensure_model():
    global _model
    if _model is not None:
        return _model
    import torch
    from qwen_tts import Qwen3TTSModel

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU 不可用")
    torch.set_num_threads(4)
    _model = Qwen3TTSModel.from_pretrained(
        MODEL_DIR, device_map="cuda:0",
        dtype=torch.bfloat16, attn_implementation="sdpa",
    )
    return _model


def _voice_prompt(model, voice_audio, voice_text):
    global _prompt, _prompt_key
    import soundfile as sf

    key = (voice_audio, voice_text)
    if _prompt is not None and _prompt_key == key:
        return _prompt
    reference, rate = sf.read(voice_audio, dtype="float32")
    if reference.ndim > 1:
        reference = reference.mean(axis=1)
    if not 3 <= len(reference) / rate <= 30:
        raise ValueError("参考录音需在 3–30 秒之间")
    _prompt = model.create_voice_clone_prompt(
        ref_audio=(reference, rate), ref_text=voice_text, x_vector_only_mode=False)
    _prompt_key = key
    return _prompt


def synthesize(params):
    import numpy as np
    import soundfile as sf
    import torch

    model = _ensure_model()
    torch.manual_seed(int(params.get("seed", 42)))
    prompt = _voice_prompt(model, params["voice_audio"], params["voice_text"])
    with torch.inference_mode():
        wavs, rate = model.generate_voice_clone(
            text=params["text"], language=params.get("language", "Auto"),
            voice_clone_prompt=prompt,
            max_new_tokens=int(params.get("max_new_tokens", 1024)),
        )
    torch.cuda.synchronize()
    if len(wavs) != 1:
        raise ValueError("Expected one synthesized waveform")
    audio = np.asarray(wavs[0], dtype=np.float32).reshape(-1)
    if not len(audio) or not np.isfinite(audio).all():
        raise ValueError("Invalid generated waveform")
    peak = float(np.max(np.abs(audio)))
    if peak < 0.001:
        raise ValueError("Generated audio is silent")
    audio = audio / max(1.0, peak / 0.9)
    active = np.flatnonzero(np.abs(audio) > max(float(np.max(np.abs(audio))) * 0.002, 0.0001))
    audio = audio[active[0]:active[-1] + 1].copy()
    if not 0.2 < len(audio) / rate < 80:
        raise ValueError("Unexpected synthesized duration: %.1fs" % (len(audio) / rate))
    output_path = Path(params["output_path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_path), audio, rate, subtype="PCM_16")
    return {"output_path": str(output_path), "sample_rate": rate, "duration": len(audio) / rate}


def main():
    import torch
    banner = {"ready": True, "sample_rate": 24000}
    try:
        banner["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    except Exception:
        banner["gpu"] = "cpu"
    print(json.dumps(banner, ensure_ascii=False), flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue
        request_id = request.get("id")
        op = request.get("op")
        params = request.get("params") or {}
        try:
            if op == "ping":
                result = {"pong": True}
            elif op == "synthesize":
                result = synthesize(params)
            elif op == "shutdown":
                print(json.dumps({"id": request_id, "op": "response", "ok": True, "result": {}},
                                 ensure_ascii=False), flush=True)
                break
            else:
                raise ValueError("unknown op: %s" % op)
            print(json.dumps({"id": request_id, "op": "response", "ok": True, "result": result},
                             ensure_ascii=False), flush=True)
        except Exception as exc:
            print(json.dumps({"id": request_id, "op": "response", "ok": False, "error": str(exc)},
                             ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
