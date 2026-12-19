"""On-device text recognition: Apple Vision on a Mac, Tesseract elsewhere if it is installed."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SOURCE = Path(__file__).with_name("ocr.swift")
WARM_EVERY = 180


class Ocr:
    def __init__(self, folder: Path):
        self._tool = folder / "bin" / "iris-ocr"
        self._lock = threading.Lock()
        if sys.platform == "darwin" and shutil.which("swiftc"):
            self.engine: str | None = "apple-vision"
        else:
            self.engine = "tesseract" if shutil.which("tesseract") else None

    def _build(self) -> None:
        with self._lock:
            if self._tool.exists() and self._tool.stat().st_mtime >= SOURCE.stat().st_mtime:
                return
            self._tool.parent.mkdir(parents=True, exist_ok=True)
            fresh = self._tool.with_name(f"iris-ocr-{os.getpid()}")
            subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(fresh)], check=True, capture_output=True, timeout=600)
            fresh.replace(self._tool)  # in one move, so nobody ever runs a half-written tool

    def stay_ready(self, stop: threading.Event) -> None:
        """Build the tool, then use it every few minutes. macOS can take most of a minute to load its text
        recognition after a break, and nobody should have to wait for that during an upload."""
        if self.engine != "apple-vision":
            return
        try:
            self._build()
        except (OSError, subprocess.SubprocessError):
            self.engine = None
            return
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "warm.png"
            image = Image.new("RGB", (600, 200), "white")
            ImageDraw.Draw(image).text((40, 60), "IRIS is ready", fill="black", font=ImageFont.load_default(60))
            image.save(page)
            while not stop.is_set():
                try:
                    self.read(page)
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    pass
                stop.wait(WARM_EVERY)

    def read(self, image: Path) -> str:
        if self.engine == "apple-vision":
            self._build()
            command = [str(self._tool), str(image)]
        elif self.engine == "tesseract":
            command = ["tesseract", str(image), "stdout"]
        else:
            return ""
        done = subprocess.run(command, capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise RuntimeError(f"Text recognition failed: {done.stderr.strip()[:200]}")
        return done.stdout.strip()
