"""The tests use a stand-in model server so they are fast and need no downloads.
It exists only here: the app itself never invents an answer. tests/live_check.py uses the real models."""
import json
import re
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import create_app  # noqa: E402
from models.runtime import OllamaRuntime  # noqa: E402


class FakeOllama:
    def __init__(self):
        self.installed = ["qwen3.5:2b", "qwen2.5-coder:1.5b", "nomic-embed-text:latest"]
        self.down, self.requests, self.script = False, [], []
        self.answer = "Hello from the test model."

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n, "size": 1000} for n in self.installed]})
        body = json.loads(request.content)
        if path == "/api/show":
            can = {"qwen3.5:2b": ["completion", "vision", "tools"], "qwen2.5-coder:1.5b": ["completion", "tools"]}
            return httpx.Response(200, json={"capabilities": can.get(body["model"], ["embedding"])})
        self.requests.append(body)
        if body["model"] not in self.installed:
            return httpx.Response(404, json={"error": "not found"})
        if path == "/api/embed":  # words become directions, so texts that share words are alike
            return httpx.Response(200, json={"embeddings": [self.vector(t) for t in body["input"]]})
        answer = self.script.pop(0) if self.script else self.answer
        answer = answer(body) if callable(answer) else answer
        answer = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx.Response(200, json={"message": {"content": answer}})

    @staticmethod
    def vector(text: str) -> list[float]:
        v = [0.01] * 64
        for word in re.findall(r"\w+", text.lower()):
            v[sum(map(ord, word)) % 64] += 1
        return v


@pytest.fixture
def ollama():
    return FakeOllama()


@pytest.fixture
def client(tmp_path, ollama):
    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(ollama))
    with TestClient(create_app(tmp_path, runtime, warm=False), base_url="http://localhost") as c:
        yield c


@pytest.fixture
def upload(client):
    def send(name: str, data: bytes | str):
        data = data.encode() if isinstance(data, str) else data
        return client.post("/api/documents/upload", files={"file": (name, data)})
    return send
