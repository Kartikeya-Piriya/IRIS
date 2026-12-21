"""Local-only IRIS launcher. Requires Python 3.12+ and Ollama."""
from __future__ import annotations
import functools
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
DIST = ROOT / "frontend" / "dist"
LOGS = ROOT / "logs"
MODELS = ("qwen3.5:2b", "qwen2.5-coder:1.5b", "nomic-embed-text:latest")
HOST = "127.0.0.1"
OLLAMA_PORT, API_PORT, WEB_PORT = 11435, 8000, 5173
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def find_ollama():
    candidate = shutil.which("ollama")
    if not candidate and os.name == "nt":
        candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
    if candidate and Path(candidate).is_file():
        return str(candidate)
    raise RuntimeError("Install Ollama from https://ollama.com/download and reopen IRIS.")


def json_get(port, path):
    with OPENER.open(f"http://{HOST}:{port}{path}", timeout=3) as response:
        return json.load(response)


def free_port(port):
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex((HOST, port)) == 0:
            raise RuntimeError(f"Port {port} is already in use. Close the other local app, then restart IRIS.")


def wait_for(port, path, process, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"A service stopped during startup. See logs in {LOGS}.")
        try:
            return json_get(port, path)
        except (OSError, ValueError):
            time.sleep(1)
    raise RuntimeError(f"Service on port {port} did not start. See {LOGS}.")


def prepare_python():
    directory = ROOT / ".venv"
    python = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Setting up Python environment...")
        venv.EnvBuilder(with_pip=True).create(directory)
    requirements = BACKEND / "requirements.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = directory / ".iris-installed"
    if not marker.exists() or marker.read_text().strip() != digest:
        print("Installing backend dependencies. Internet is required on first setup.")
        subprocess.run([str(python), "-m", "pip", "install", "-r", str(requirements)], check=True, cwd=BACKEND)
        marker.write_text(digest)
    return python


def stop_process(process):
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start():
    if sys.version_info < (3, 12):
        raise RuntimeError("Python 3.12 or newer is required.")
    if not (DIST / "index.html").exists():
        raise RuntimeError("Extract the entire IRIS ZIP before starting.")
    ollama = find_ollama()
    for port in (OLLAMA_PORT, API_PORT, WEB_PORT):
        free_port(port)
    python = prepare_python()
    LOGS.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.update(OLLAMA_HOST=f"{HOST}:{OLLAMA_PORT}", OLLAMA_NO_CLOUD="1",
               OLLAMA_MAX_LOADED_MODELS="1", OLLAMA_NUM_PARALLEL="1")
    children = []
    server = None
    handles = []
    thread = None

    def spawn(cmd, filename, cwd=None, service_env=env):
        handle = (LOGS / filename).open("w", encoding="utf-8")
        handles.append(handle)
        child = subprocess.Popen(cmd, cwd=cwd, env=service_env, stdout=handle, stderr=subprocess.STDOUT)
        children.append(child)
        return child

    try:
        print("Starting Ollama in local-only mode...")
        runtime = spawn([ollama, "serve"], "ollama.log")
        tags = wait_for(OLLAMA_PORT, "/api/tags", runtime)
        installed = {m.get("name") for m in tags.get("models", [])}
        for model in MODELS:
            if model not in installed:
                print(f"Downloading {model} (first run only)...", flush=True)
                subprocess.run([ollama, "pull", model], env=env, check=True)
        backend_env = dict(env)
        backend_env.update(IRIS_PROVIDER="ollama", IRIS_MODEL_URL=f"http://{HOST}:{OLLAMA_PORT}",
                           IRIS_MODEL_CHAT=MODELS[0], IRIS_MODEL_REASON=MODELS[0], IRIS_MODEL_VISION=MODELS[0],
                           IRIS_MODEL_CODE=MODELS[1], IRIS_MODEL_EMBED=MODELS[2],
                           IRIS_SERVER_NAMES="127.0.0.1,localhost", IRIS_ALLOWED_HOSTS="",
                           IRIS_CORS_ORIGINS=f"http://{HOST}:{WEB_PORT},http://localhost:{WEB_PORT}",
                           IRIS_DATA_DIR=str(ROOT / "local-data"))
        print("Starting IRIS backend...")
        api = spawn([str(python), "-m", "uvicorn", "main:app", "--host", HOST, "--port", str(API_PORT)],
                    "backend.log", cwd=BACKEND, service_env=backend_env)
        health = wait_for(API_PORT, "/health", api)
        if not health.get("model_ready"):
            raise RuntimeError(f"The backend is running but the model is not ready. Check {LOGS}.")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST))
        server = http.server.ThreadingHTTPServer((HOST, WEB_PORT), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://{HOST}:{WEB_PORT}"
        print(f"IRIS is ready: {url}\nKeep this window open. Press Ctrl+C here to stop IRIS.")
        webbrowser.open(url)
        while all(p.poll() is None for p in children):
            time.sleep(1)
        raise RuntimeError(f"An IRIS service stopped. See {LOGS}.")
    finally:
        if server:
            if thread and thread.is_alive():
                server.shutdown()
            server.server_close()
        for child in reversed(children):
            stop_process(child)
        for handle in handles:
            handle.close()


if __name__ == "__main__":
    if "--check" in sys.argv:
        print(f"Python: {sys.version.split()[0]} | Frontend: {(DIST / 'index.html').exists()}")
        sys.exit(0 if sys.version_info >= (3, 12) and (DIST / "index.html").exists() else 1)
    try:
        start()
    except KeyboardInterrupt:
        print("\nIRIS stopped.")
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"\nIRIS could not start: {error}")
        sys.exit(1)
