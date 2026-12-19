"""Runs AI-written Python in a locked box: no network, no reading your files, no writing outside its own folder.

Uses the sandbox built into macOS. On other systems `engine()` is None and IRIS refuses to run code
instead of running it unprotected.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import config

TIMEOUT, MAX_MEMORY_MB, MAX_OUTPUT = 30, 768, 4000
PROFILE = """(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny appleevent-send)
(deny mach-lookup)
(deny signal (target others))
(deny file-write*)
(allow file-write* (subpath (param "WORK")) (literal "/dev/null"))
(deny file-read-data (subpath "/Users") (subpath "/Volumes") (subpath "/Library/Keychains")
  (subpath "/private/var/folders") (subpath "/private/tmp") (subpath (param "DATA")) (subpath (param "APP")))
(allow file-read-data (subpath (param "WORK")) (subpath (param "VENV")))
"""
BOOT = """import resource as r, runpy
r.setrlimit(r.RLIMIT_CPU, ({cpu}, {cpu})); r.setrlimit(r.RLIMIT_FSIZE, (20_000_000, 20_000_000))
r.setrlimit(r.RLIMIT_CORE, (0, 0)); r.setrlimit(r.RLIMIT_NOFILE, (64, 64))
runpy.run_path("main.py", run_name="__main__")"""


@dataclass
class Result:
    ok: bool
    output: str
    seconds: float


def _command(work: Path, python: list[str]) -> list[str]:
    values = {"WORK": work, "DATA": config.DATA_DIR, "APP": config.BASE, "VENV": Path(sys.prefix).resolve()}
    return ["/usr/bin/sandbox-exec", "-p", PROFILE, *(x for k, v in values.items() for x in ("-D", f"{k}={v}")), sys.executable, "-I", "-B", *python]


@lru_cache
def engine() -> str | None:
    if sys.platform != "darwin" or not os.path.exists("/usr/bin/sandbox-exec"):
        return None
    with tempfile.TemporaryDirectory() as folder:
        done = subprocess.run(_command(Path(folder).resolve(), ["-c", "print('ok')"]), capture_output=True, text=True, cwd=folder, timeout=30)
    return "macos-seatbelt" if done.stdout.strip() == "ok" else None


def run(code: str, inputs: dict[str, Path] | None = None, timeout: float = TIMEOUT) -> Result:
    if not engine():
        return Result(False, "Code was not run: there is no sandbox on this computer.", 0)
    work = Path(tempfile.mkdtemp(prefix="iris-")).resolve()
    started = time.monotonic()
    try:
        for name, path in (inputs or {}).items():
            shutil.copyfile(path, work / Path(name).name)
        (work / "main.py").write_text(code, encoding="utf-8")
        log = work / ".output"
        with log.open("wb") as out:
            process = subprocess.Popen(
                _command(work, ["-c", BOOT.format(cpu=int(timeout) + 1)]), cwd=work, stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.STDOUT, start_new_session=True,
                env={"PATH": "/usr/bin:/bin", "HOME": str(work), "TMPDIR": str(work), "LANG": "en_US.UTF-8"},
            )
            stopped = _watch(process, started + timeout)
        text = log.read_bytes()[:200_000].decode("utf-8", "replace").strip()
        if "Traceback" in text and 'File "main.py"' in text:  # hide our own start-up lines
            head, tail = text.split("Traceback", 1)
            text = f"{head}Traceback (most recent call last):\n  " + tail[tail.index('File "main.py"'):]
        if len(text) > MAX_OUTPUT:
            text = f"{text[: MAX_OUTPUT // 2]}\n...\n{text[-MAX_OUTPUT // 2 :]}"
        if stopped:
            text = f"{text}\nStopped: {stopped}".strip()
        return Result(not stopped and process.returncode == 0, text, round(time.monotonic() - started, 2))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _memory_mb(pid: int) -> float:
    """Memory the process really uses. `ps` leaves out what macOS has compressed, so ask the kernel."""
    info = (ctypes.c_uint64 * 64)()
    if ctypes.CDLL(None).proc_pid_rusage(pid, 0, ctypes.byref(info)) != 0:
        return 0
    return info[9] / 1048576  # rusage_info_v0: 16-byte id, seven counters, then ri_phys_footprint


def _watch(process: subprocess.Popen, deadline: float) -> str | None:
    """Wait for the code to finish. Returns why it was stopped, if it was."""
    reason = None
    while reason is None:
        try:
            process.wait(timeout=0.1)
            break
        except subprocess.TimeoutExpired:
            if time.monotonic() > deadline:
                reason = "it ran for too long."
            elif _memory_mb(process.pid) > MAX_MEMORY_MB:
                reason = "it used too much memory."
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    process.wait()
    return reason
