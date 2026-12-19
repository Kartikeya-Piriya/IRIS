"""Proof that nothing leaves the machine.

Two independent layers:
1. A guard inside this Python process that stops any connection or DNS lookup to a
   host that is not this machine (or not listed in IRIS_ALLOWED_HOSTS).
2. A watcher that asks the operating system, every two seconds, which connections this
   process, the model runtime and all their child processes have open. It sees only what
   is open when it looks, so it backs up the guard and does not replace it.
"""
from __future__ import annotations

import ipaddress
import os
import shutil
import subprocess
import sys
import threading
from collections import deque
from datetime import datetime, timezone

RUNTIME_NAMES = {"ollama", "llama-server", "vllm"}
INTERVAL = 2.0
LIMITATIONS = (
    "Application-level monitoring only. The backend's own connections are blocked and counted. The model server's are checked every "
    "2 seconds, so a shorter one could be missed. AI-written code has no network access, and its blocked attempts are not counted here. "
    "This does not replace a firewall or an unplugged network."
)


class EgressBlocked(PermissionError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_local(host, allowed=frozenset()) -> bool:
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    if host is None or host in ("", "localhost") or host in allowed:
        return True
    try:
        ip = ipaddress.ip_address(str(host).strip("[]").split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_unspecified


class NetworkMonitor:
    def __init__(self, allowed=()):
        self.allowed = frozenset(allowed)
        self.since = now()
        self.enforced = False
        self.samples = self.blocked = self.local = 0
        self.watching: list[dict] = []
        self._outbound: set[tuple] = set()
        self._events: deque = deque(maxlen=200)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # layer 1: the guard
    def install_guard(self) -> None:
        """Python audit hooks cannot be removed, so stop() makes this one do nothing instead."""
        if not self.enforced:
            sys.addaudithook(self._audit)
            self.enforced = True

    def _audit(self, event: str, args: tuple) -> None:
        if not self.enforced:
            return
        if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            address = args[1]
            if not isinstance(address, tuple):  # unix sockets, or already connected
                return
            host, port = address[0], address[1]
        elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
            host, port = args[0], args[1] if len(args) > 1 else None
        else:
            return
        if is_local(host, self.allowed):
            if event == "socket.connect":
                with self._lock:
                    self.local += 1
            return
        with self._lock:
            self.blocked += 1
            self._log("iris-backend tried to connect", f"{host}:{port}" if port else str(host), "blocked")
        raise EgressBlocked(f"IRIS is air-gapped: connection to {host} was blocked")

    def _log(self, action: str, destination: str, disposition: str) -> None:
        self._events.append({"timestamp": now(), "action": action, "destination": destination, "disposition": disposition})

    def model_request(self, action: str, destination: str) -> None:
        """Called for every request to the model server."""
        with self._lock:
            self._log(action, destination, "local" if is_local(destination.rsplit(":", 1)[0]) else "allowed server")

    # layer 2: the watcher
    def start(self) -> None:
        if shutil.which("lsof") and shutil.which("ps") and not self._thread:
            self._stop.clear()
            self._thread = threading.Thread(target=self._watch, name="network-watch", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self.enforced = False
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None

    def _watch(self) -> None:
        while not self._stop.is_set():
            try:
                self.sample()
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
            self._stop.wait(INTERVAL)

    def _processes(self) -> dict[int, str]:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=10).stdout
        children: dict[int, list[int]] = {}
        names: dict[int, str] = {}
        for line in out.splitlines():
            pid, ppid, comm = line.split(None, 2)
            names[int(pid)] = os.path.basename(comm.strip())
            children.setdefault(int(ppid), []).append(int(pid))
        found: dict[int, str] = {}
        todo = [os.getpid()] + [p for p, n in names.items() if n.lower() in RUNTIME_NAMES]
        while todo:
            pid = todo.pop()
            if pid in found or names.get(pid) in ("ps", "lsof"):
                continue
            found[pid] = "iris-backend" if pid == os.getpid() else names.get(pid, "?")
            todo += children.get(pid, [])
        return found

    def sample(self) -> None:
        processes = self._processes()
        out = subprocess.run(
            ["lsof", "-nP", "-i", "-a", "-p", ",".join(map(str, processes)), "-F", "pn"],
            capture_output=True, text=True, timeout=15,
        ).stdout
        pid = 0
        with self._lock:
            for line in out.splitlines():
                if line.startswith("p"):
                    pid = int(line[1:])
                elif line.startswith("n") and "->" in line:
                    remote = line.split("->", 1)[1].split(" ")[0]
                    key = (pid, remote)
                    if key not in self._outbound and not is_local(remote.rsplit(":", 1)[0], self.allowed):
                        self._outbound.add(key)
                        self._log(f"{processes.get(pid, 'unknown process')} connected", remote, "outbound")
            self.watching = [{"pid": p, "name": n} for p, n in sorted(processes.items())]
            self.samples += 1

    def report(self) -> dict:
        with self._lock:
            sources = (["Python audit hook in the backend process (blocks and records)"] if self.enforced else []) + (
                [f"lsof check of {len(self.watching)} IRIS and model processes every {INTERVAL:.0f} s ({self.samples} so far)"] if self.samples else [])
            return {
                "scope": "agent and inference process traffic",
                "source": "; ".join(sources) or "none",
                "started_at": self.since,
                "observed_outbound_requests": len(self._outbound),
                "blocked_outbound_requests": self.blocked,
                "verified": False,  # watching connections is strong evidence, not proof of isolation
                "events": list(self._events)[::-1],
                "limitations": LIMITATIONS,
            }
