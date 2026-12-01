"""GPT-SoVITS worker: persistent stdio JSON-lines server (runs under the
model's own Python interpreter). Model loads lazily on the first synthesize
and stays resident. Reuses the verified v2-pretrained configuration from the
audio-gen project; the model directory is only read."""

import json
import os
from pathlib import Path
import shutil
import sys

DEFAULT_MODEL_ROOT = (Path(__file__).resolve().parents[4] / "model" /
                      "GPT-SoVITS-v3lora-20250228")
MODEL_ROOT = Path(os.environ.get("STUDIO_GPT_ROOT") or DEFAULT_MODEL_ROOT)
WORK_DIR = Path(os.environ.get("STUDIO_WORK_DIR") or Path.cwd())

_engine = None


def _ensure_engine():
    global _engine
    if _engine is not None:
        return _engine
    os.chdir(MODEL_ROOT)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    os.environ["NLTK_DATA"] = str(MODEL_ROOT / "runtime" / "nltk_data")
    os.environ["PATH"] = str(MODEL_ROOT) + os.pathsep + os.environ["PATH"]
    os.environ["language"] = "en_US"
    os.environ["version"] = "v2"
    # This distribution's locale loader cannot resolve paths on another drive.
    # Copy the small i18n helper into the worker directory (same trick as the
    # verified audio-gen pipeline) and keep the other tools reachable via the
    # namespace package.
    local_code = WORK_DIR / "compat"
    local_tools = local_code / "tools"
    local_tools.mkdir(parents=True, exist_ok=True)
    (local_tools / "__init__.py").write_text(
        "from pkgutil import extend_path\n__path__ = extend_path(__path__, __name__)\n",
        encoding="utf-8")
    shutil.copytree(str(MODEL_ROOT / "tools" / "i18n"), str(local_tools / "i18n"),
                    dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    sys.path[:0] = [str(local_code), str(MODEL_ROOT / "GPT_SoVITS"), str(MODEL_ROOT)]
    import torch
    from TTS_infer_pack.TTS import TTS, TTS_Config

    torch.set_num_threads(4)
    pretrained = MODEL_ROOT / "GPT_SoVITS" / "pretrained_models"
    custom = {
        "device": "cuda" if torch.cuda.is_available() else "cpu",
        "is_half": torch.cuda.is_available(),
        "version": "v2",
        "t2s_weights_path": str(pretrained / "gsv-v2final-pretrained" / "s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt"),
        "vits_weights_path": str(pretrained / "gsv-v2final-pretrained" / "s2G2333k.pth"),
        "bert_base_path": str(pretrained / "chinese-roberta-wwm-ext-large"),
        "cnhuhbert_base_path": str(pretrained / "chinese-hubert-base"),
    }
    config = TTS_Config({"version": "v2", "custom": custom})
    config.configs_path = str(WORK_DIR / "inference_config.yaml")
    _engine = TTS(config)
    return _engine


def _trim_and_normalize(audio, rate):
    import numpy as np

    audio = audio.astype(np.float32)
    if audio.ndim != 1:
        raise ValueError("Expected mono speech")
    peak = float(np.max(np.abs(audio)))
    if peak == 0:
        raise ValueError("The model returned silent audio")
    audio /= peak
    active = np.flatnonzero(np.abs(audio) > 0.002)
    audio = audio[active[0]:active[-1] + 1].copy()
    audio *= 0.85
    fade = min(int(rate * 0.003), len(audio) // 2)
    if fade:
        audio[:fade] *= np.linspace(0, 1, fade)
        audio[-fade:] *= np.linspace(1, 0, fade)
    return audio


def synthesize(params):
    import soundfile as sf

    engine = _ensure_engine()
    text = params["text"]
    text_lang = params.get("text_lang", "en")
    if text_lang == "en":
        # The bundled English normalizer reads hyphens as "minus"; spaces keep
        # compound words natural (same rule as the verified old pipeline).
        text = text.replace("-", " ")
    outputs = list(engine.run({
        "text": text,
        "text_lang": text_lang,
        "ref_audio_path": params["ref_audio_path"],
        "prompt_text": params.get("prompt_text", ""),
        "prompt_lang": params.get("prompt_lang", "en"),
        "text_split_method": params.get("text_split_method", "cut0"),
        "top_k": int(params.get("top_k", 15)),
        "top_p": float(params.get("top_p", 1.0)),
        "temperature": float(params.get("temperature", 0.8)),
        "batch_size": int(params.get("batch_size", 1)),
        "seed": int(params.get("seed", 42)),
        "parallel_infer": True,
        "repetition_penalty": float(params.get("repetition_penalty", 1.35)),
    }))
    if len(outputs) != 1:
        raise ValueError("Expected one complete audio result")
    rate, audio = outputs[0]
    audio = _trim_and_normalize(audio, rate)
    output_path = Path(params["output_path"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_path), audio, rate, subtype="PCM_16")
    return {"output_path": str(output_path), "sample_rate": rate, "duration": len(audio) / rate}


def main():
    import torch
    banner = {"ready": True, "sample_rate": 32000}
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
