"""AudioStudio.exe launcher.

Architecture follows the proven pattern: one backend process serves both the
UI and the API on one localhost port; the launcher opens the system default
browser and stays alive until the app exits (the page's power button calls
POST /api/shutdown). A file lock makes repeated double-clicks reopen the
existing instance instead of starting a second backend. If the preferred port
is taken, an OS-assigned free port is used and the browser is opened at the
real address; other programs are never touched.

Logs: .runtime/launcher.log and .runtime/logs/backend.log.
"""

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "Audio Studio"
PREFERRED_PORT = 5302
CREATE_NO_WINDOW = 0x08000000
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def runtime_dir():
    path = base_dir() / ".runtime"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log(message):
    try:
        with open(runtime_dir() / "launcher.log", "a", encoding="utf-8") as stream:
            stream.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except OSError:
        pass


def message(text):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
    except Exception:
        pass


# ---------------------------------------------------------------- health ---

def health_json(url, timeout=1.0):
    try:
        with OPENER.open(url + "/api/health", timeout=timeout) as response:
            if response.status != 200:
                return None
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        return None


def healthy(url, timeout=1.0):
    data = health_json(url, timeout)
    if not data:
        return False
    return data.get("app") == APP_NAME or ("engines" in data and "db_size_bytes" in data)


# ------------------------------------------------------------------ port ---

def free_port(preferred):
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", preferred))
            return preferred
    except OSError:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]


# ------------------------------------------------------------------ lock ---

def lock_file(path):
    import msvcrt
    handle = open(path, "a+b")
    handle.seek(0, 2)
    if handle.tell() == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return None
    return handle


def read_info(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_info(path, info):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


# --------------------------------------------------------------- backend ---

def start_backend(root, port):
    python = root / "backend" / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError("后端环境缺失：%s" % python)
    logs = root / ".runtime" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handle = open(logs / "backend.log", "a", encoding="utf-8", buffering=1)
    handle.write("\n==== %s backend start (port %d) ====\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), port))
    process = subprocess.Popen(
        [str(python), "-B", "-u", "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(root / "backend"), creationflags=CREATE_NO_WINDOW,
        stdout=handle, stderr=subprocess.STDOUT,
    )
    log("backend spawned pid %d on port %d" % (process.pid, port))
    return process, handle


def kill_tree(pid):
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                       capture_output=True, timeout=20, creationflags=CREATE_NO_WINDOW)
    except Exception:
        pass


def stop_backend(url, process):
    try:
        request = urllib.request.Request(url + "/api/shutdown", method="POST")
        with OPENER.open(request, timeout=5) as response:
            response.read()
    except Exception:
        pass
    if process is None:
        return
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        kill_tree(process.pid)


# ------------------------------------------------------------------ main ---

def open_url(url):
    opened = False
    try:
        opened = webbrowser.open(url)
    except Exception:
        pass
    log("browser open %s -> %s" % (url, opened))
    return opened


def main():
    root = base_dir()
    info_path = runtime_dir() / "desktop-runtime.json"
    handle = lock_file(runtime_dir() / "desktop.lock")
    if handle is None:
        for _ in range(120):
            info = read_info(info_path)
            if info and healthy(info.get("url", ""), 1):
                open_url(info["url"])
                log("second launch: reused %s" % info["url"])
                return 0
            time.sleep(0.5)
        message("已有启动器正在运行但服务未就绪。\n请稍后重试，或运行 stop_all.cmd。")
        return 1

    process = None
    log_handle = None
    url = ""
    try:
        preferred = "http://127.0.0.1:%d" % PREFERRED_PORT
        if healthy(preferred, 1):
            url = preferred
            log("reusing healthy backend at %s" % url)
        else:
            port = free_port(PREFERRED_PORT)
            url = "http://127.0.0.1:%d" % port
            process, log_handle = start_backend(root, port)
            deadline = time.monotonic() + 90
            while not healthy(url, 1):
                if process.poll() is not None:
                    raise RuntimeError("后端未能启动，请查看 .runtime\\logs\\backend.log")
                if time.monotonic() > deadline:
                    raise RuntimeError("启动超时，请查看 .runtime\\logs\\backend.log")
                time.sleep(0.3)
            log("backend ready at %s" % url)

        write_info(info_path, {"url": url, "pid": os.getpid()})
        if not open_url(url):
            message("服务已启动，但无法自动打开浏览器。\n请手动访问：%s" % url)

        while healthy(url, 2):
            if process is not None and process.poll() is not None:
                break
            time.sleep(1)
        log("backend stopped; launcher exiting")
        return 0
    except Exception:
        log("launcher failed:\n" + traceback.format_exc())
        message("启动失败，详情见 .runtime\\launcher.log")
        return 1
    finally:
        if process is not None:
            stop_backend(url, process)
        try:
            info_path.unlink()
        except OSError:
            pass
        if log_handle is not None:
            try:
                log_handle.close()
            except Exception:
                pass
        try:
            handle.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
