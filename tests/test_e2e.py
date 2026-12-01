"""End-to-end over real HTTP on the test-only port 6302 with the mock engine:
start the backend (it also serves the UI), run a full task, then shut down."""

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
PY = BACKEND / "backend" / ".venv" / "Scripts" / "python.exe"


def _fetch(url, method="GET", body=None, timeout=5):
    request = urllib.request.Request(url, method=method)
    if body is not None:
        request.add_header("Content-Type", "application/json")
        request.data = json.dumps(body).encode("utf-8")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read()


def _wait_port(url, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, _ = _fetch(url, timeout=1)
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


def test_full_http_flow():
    env = dict(os.environ)
    env["STUDIO_ENGINE_MOCK"] = "1"
    env["STUDIO_BACKEND_PORT"] = "6302"
    backend = subprocess.Popen(
        [str(PY), "-B", "-u", "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", "6302"],
        cwd=str(BACKEND / "backend"), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        assert _wait_port("http://127.0.0.1:6302/api/health")
        status, body = _fetch("http://127.0.0.1:6302/")
        assert status == 200 and b"Audio Studio" in body

        _, session_raw = _fetch("http://127.0.0.1:6302/api/sessions",
                                method="POST", body={"model": "qwen"})
        session = json.loads(session_raw)
        _, task_raw = _fetch("http://127.0.0.1:6302/api/sessions/%s/tasks" % session["id"],
                             method="POST", body={"text": "端到端测试"})
        task = json.loads(task_raw)
        deadline = time.time() + 30
        while time.time() < deadline:
            _, raw = _fetch("http://127.0.0.1:6302/api/tasks/" + task["id"])
            current = json.loads(raw)
            if current["status"] in ("done", "failed"):
                break
            time.sleep(0.2)
        assert current["status"] == "done", current
        status, audio = _fetch("http://127.0.0.1:6302/api/audio/" + current["audio"]["id"])
        assert status == 200 and len(audio) > 1000
    finally:
        try:
            _fetch("http://127.0.0.1:6302/api/shutdown", method="POST", timeout=3)
        except Exception:
            pass
        try:
            backend.wait(timeout=6)
        except subprocess.TimeoutExpired:
            backend.kill()
