"""Engine process management.

Each TTS engine runs as a persistent child process under its own Python
interpreter (the two model environments are incompatible, so they stay
isolated). The backend talks to workers over a stdio JSON-lines protocol:

    request:  {"id": 1, "op": "synthesize", "params": {...}}
    response: {"id": 1, "ok": true, "result": {...}} | {"id": 1, "ok": false, "error": "..."}

Workers print one JSON banner line {"ready": true, ...} once they accept
requests (model loading is lazy, on first synthesize). A single reader thread
owns the stdout pipe. Crashed workers are restarted on the next request. With
STUDIO_ENGINE_MOCK=1 a fake engine generates a tone so the whole API can be
exercised without a GPU.
"""

import json
import math
import os
import struct
import subprocess
import threading
import time
import wave

from . import config


class EngineError(RuntimeError):
    pass


class _Worker:
    def __init__(self, model_id, spec):
        self.model_id = model_id
        self.spec = spec
        self.proc = None
        self.info = {}
        self.pending = {}       # request id -> {"event": Event, "result": ..., "error": ...}
        self.counter = 0
        self.lock = threading.Lock()
        self.ready_event = threading.Event()
        self.last_activity = 0.0
        self.last_error = None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        with self.lock:
            if self.running():
                return
            self._spawn()
        if not self.ready_event.wait(config.ENGINE_START_TIMEOUT):
            self.kill()
            raise EngineError("%s 引擎启动超时" % self.spec["name"])
        self.last_activity = time.monotonic()

    def _spawn(self):
        work_dir = config.RUNTIME_DIR / ("work_%s" % self.model_id)
        work_dir.mkdir(parents=True, exist_ok=True)
        (config.RUNTIME_DIR / "tmp").mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.update({
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "GRADIO_ANALYTICS_ENABLED": "False",
            "PYTHONUTF8": "1",
            "STUDIO_GPT_ROOT": str(config.GPT_ROOT),
            "STUDIO_QWEN_MODEL_DIR": str(config.QWEN_BASE_MODEL_DIR),
            "STUDIO_QWEN_CUSTOM_MODEL_DIR": str(config.QWEN_CUSTOM_MODEL_DIR),
            "STUDIO_QWEN_DESIGN_MODEL_DIR": str(config.QWEN_DESIGN_MODEL_DIR),
            "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
            "STUDIO_WORK_DIR": str(work_dir),
            "HF_HOME": str(config.RUNTIME_DIR / "cache" / "huggingface"),
            "NUMBA_CACHE_DIR": str(config.RUNTIME_DIR / "cache" / "numba"),
            "TEMP": str(config.RUNTIME_DIR / "tmp"),
            "TMP": str(config.RUNTIME_DIR / "tmp"),
        })
        self.ready_event.clear()
        self.proc = subprocess.Popen(
            [str(self.spec["python"]), "-B", "-u", str(self.spec["worker"])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            cwd=str(self.spec.get("cwd") or work_dir), env=env,
            text=True, encoding="utf-8", errors="replace",
            bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        threading.Thread(target=self._reader, args=(self.proc.stdout,), daemon=True).start()

    def _reader(self, stream):
        for line in iter(stream.readline, ""):
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("ready"):
                with self.lock:
                    self.info = message
                self.ready_event.set()
                continue
            if message.get("op") != "response":
                continue
            with self.lock:
                pending = self.pending.get(message.get("id"))
            if pending is not None:
                pending["result" if message.get("ok") else "error"] = message
                pending["event"].set()

    def request(self, op, params, timeout):
        self.start()
        with self.lock:
            self.counter += 1
            request_id = self.counter
            event = threading.Event()
            self.pending[request_id] = {"event": event}
            line = json.dumps({"id": request_id, "op": op, "params": params}, ensure_ascii=False) + "\n"
            try:
                self.proc.stdin.write(line)
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                self.pending.pop(request_id, None)
                self.kill()
                raise EngineError("%s 引擎进程中断: %s" % (self.spec["name"], exc))
        if not event.wait(timeout):
            self.kill()
            raise EngineError("%s 合成超时（%.0f 秒无响应）" % (self.spec["name"], timeout))
        with self.lock:
            pending = self.pending.pop(request_id, {"error": {"error": "no response"}})
        self.last_activity = time.monotonic()
        if "error" in pending:
            self.last_error = pending["error"].get("error", "unknown engine error")
            raise EngineError("%s: %s" % (self.spec["name"], self.last_error))
        return pending["result"].get("result", {})

    def kill(self):
        with self.lock:
            proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def stop(self):
        if self.running():
            try:
                self.request("shutdown", {}, 10)
            except EngineError:
                pass
        self.kill()


class MockWorker:
    """Fake engine for tests and API development; writes a short 24 kHz tone."""

    def __init__(self, model_id, spec):
        self.model_id = model_id
        self.spec = spec
        self.info = {"ready": True, "gpu": "mock", "sample_rate": 24000}

    def request(self, op, params, timeout):
        if op == "shutdown":
            return {}
        if op not in ("synthesize", "custom_voice", "voice_design"):
            raise EngineError("mock engine does not support %s" % op)
        if not str(params.get("text") or "").strip():
            raise EngineError("mock engine requires text")
        rate = 24000
        if op == "synthesize":
            duration = 1.2 + (len(params.get("text", "")) % 40) * 0.05
        else:
            # Generated reference clips must satisfy the 3–30s voice upload rule.
            duration = 3.2 + (len(params.get("text", "")) % 20) * 0.05
        frames = int(rate * duration)
        with wave.open(str(params["output_path"]), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            data = bytearray()
            for i in range(frames):
                tone = 0.35 * math.sin(2 * math.pi * 440 * i / rate)
                data += struct.pack("<h", int(tone * 32767))
            wav.writeframes(bytes(data))
        return {"output_path": str(params["output_path"]), "sample_rate": rate, "duration": duration}

    def stop(self):
        pass


SYNTH_LOCK = threading.Lock()

_WORKERS = {}


def get_engine(model_id):
    if model_id not in config.ENGINES:
        raise EngineError("未知模型: %s" % model_id)
    if model_id not in _WORKERS:
        spec = config.ENGINES[model_id]
        worker = MockWorker(model_id, spec) if config.MOCK else _Worker(model_id, spec)
        _WORKERS[model_id] = worker
    return _WORKERS[model_id]


def engine_status():
    status = {}
    for model_id, spec in config.ENGINES.items():
        if model_id in _WORKERS:
            worker = _WORKERS[model_id]
            running = worker.running() if isinstance(worker, _Worker) else True
            status[model_id] = {
                "state": "idle" if running else "offline",
                "gpu": worker.info.get("gpu", ""),
                "last_error": getattr(worker, "last_error", None),
            }
        else:
            status[model_id] = {"state": "offline", "gpu": "", "last_error": None}
    return status


def synthesize(model_id, params, output_path):
    """Run one synthesis job; returns (sample_rate, duration)."""
    params = dict(params)
    params["output_path"] = str(output_path)
    with SYNTH_LOCK:
        result = get_engine(model_id).request("synthesize", params, config.ENGINE_REQUEST_TIMEOUT)
    return int(result.get("sample_rate", 0)), float(result.get("duration", 0))


def voice_sample(model_id, op, params, output_path):
    """Generate a CustomVoice/VoiceDesign reference clip; returns (rate, duration)."""
    if op not in ("custom_voice", "voice_design"):
        raise EngineError("不支持的音色生成方式: %s" % op)
    params = dict(params)
    params["output_path"] = str(output_path)
    with SYNTH_LOCK:
        result = get_engine(model_id).request(op, params, config.ENGINE_REQUEST_TIMEOUT)
    return int(result.get("sample_rate", 0)), float(result.get("duration", 0))


def stop_all():
    for worker in list(_WORKERS.values()):
        try:
            worker.stop()
        except Exception:
            pass
    _WORKERS.clear()


def idle_seconds(model_id):
    worker = _WORKERS.get(model_id)
    if worker is None or not isinstance(worker, _Worker):
        return 0.0
    return time.monotonic() - worker.last_activity
