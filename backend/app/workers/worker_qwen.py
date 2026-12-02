"""Qwen3-TTS worker: persistent stdio JSON-lines server (runs under the Qwen
venv Python). Three 1.7B roles share one GPU and are loaded lazily:

    base    voice cloning (generation)
    custom  CustomVoice presets for creating reference material
    design  VoiceDesign for creating reference material

Only one role stays resident; switching roles unloads the previous checkpoint
so an 8 GB GPU does not need two 1.7B models at once.
"""

import gc
import json
import os
from pathlib import Path
import sys

DEFAULT_MODEL_DIRS = {
    "base": (Path(__file__).resolve().parents[4] / "model" / "Qwen3-TTS" /
             "models" / "Qwen3-TTS-12Hz-1.7B-Base"),
    "custom": (Path(__file__).resolve().parents[4] / "model" / "Qwen3-TTS" /
               "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"),
    "design": (Path(__file__).resolve().parents[4] / "model" / "Qwen3-TTS" /
               "models" / "Qwen3-TTS-12Hz-1.7B-VoiceDesign"),
}
ENV_NAMES = {
    "base": "STUDIO_QWEN_MODEL_DIR",
    "custom": "STUDIO_QWEN_CUSTOM_MODEL_DIR",
    "design": "STUDIO_QWEN_DESIGN_MODEL_DIR",
}
MODEL_DIRS = {
    role: Path(os.environ.get(ENV_NAMES[role]) or default)
    for role, default in DEFAULT_MODEL_DIRS.items()
}

_model = None
_loaded_role = None
_prompt = None
_prompt_key = None


def _unload_model():
    global _model, _loaded_role, _prompt, _prompt_key
    _model = None
    _loaded_role = None
    _prompt = None
    _prompt_key = None
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _ensure_model(role):
    global _model, _loaded_role
    if role not in MODEL_DIRS:
        raise ValueError("unknown Qwen role: %s" % role)
    if _model is not None and _loaded_role == role:
        return _model
    _unload_model()
    import torch
    from qwen_tts import Qwen3TTSModel

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU 不可用")
    directory = MODEL_DIRS[role]
    if not directory.is_dir():
        raise RuntimeError("模型目录不存在：%s" % directory)
    torch.set_num_threads(4)
    _model = Qwen3TTSModel.from_pretrained(
        directory, device_map="cuda:0",
        dtype=torch.bfloat16, attn_implementation="sdpa",
    )
    _loaded_role = role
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


def _write_audio(wavs, rate, params):
    import numpy as np
    import soundfile as sf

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


def synthesize(params):
    import torch

    model = _ensure_model("base")
    torch.manual_seed(int(params.get("seed", 42)))
    prompt = _voice_prompt(model, params["voice_audio"], params["voice_text"])
    with torch.inference_mode():
        wavs, rate = model.generate_voice_clone(
            text=params["text"], language=params.get("language", "Auto"),
            voice_clone_prompt=prompt,
            max_new_tokens=int(params.get("max_new_tokens", 1024)),
        )
    torch.cuda.synchronize()
    return _write_audio(wavs, rate, params)


def custom_voice(params):
    import torch

    model = _ensure_model("custom")
    torch.manual_seed(int(params.get("seed", 42)))
    instruct = (params.get("instruct") or "").strip() or None
    with torch.inference_mode():
        wavs, rate = model.generate_custom_voice(
            text=params["text"], speaker=params["speaker"],
            language=params.get("language", "Chinese"), instruct=instruct,
            max_new_tokens=int(params.get("max_new_tokens", 1024)),
        )
    torch.cuda.synchronize()
    return _write_audio(wavs, rate, params)


def voice_design(params):
    import torch

    model = _ensure_model("design")
    torch.manual_seed(int(params.get("seed", 42)))
    instruct = (params.get("instruct") or "").strip()
    if not instruct:
        raise ValueError("请填写声音描述")
    with torch.inference_mode():
        wavs, rate = model.generate_voice_design(
            text=params["text"], instruct=instruct,
            language=params.get("language", "Chinese"),
            max_new_tokens=int(params.get("max_new_tokens", 1024)),
        )
    torch.cuda.synchronize()
    return _write_audio(wavs, rate, params)


def main():
    import torch

    banner = {"ready": True, "sample_rate": 24000, "roles": sorted(MODEL_DIRS)}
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
            elif op == "custom_voice":
                result = custom_voice(params)
            elif op == "voice_design":
                result = voice_design(params)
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
