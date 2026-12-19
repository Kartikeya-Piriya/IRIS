"""CI ONLY: serve the real FastAPI app with the backend's existing stand-in Ollama transport.
Never run this as a demo or production server; it performs no model inference.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

backend = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(backend))
sys.path.insert(0, str(backend / "tests"))
from conftest import FakeOllama
from main import create_app
from models.runtime import OllamaRuntime


def fixture_answer(body):
    schema = body.get("format", {})
    fields = schema.get("properties", {})
    if "steps" in fields:
        return {"steps": ["Prepare a test note", "Write it", "Finish"], "files_to_make": ["docx"]}
    if "tool" in fields:
        allowed = fields["tool"]["enum"]
        return {"tool": "write_word" if "write_word" in allowed else "finish" if "finish" in allowed else allowed[0]}
    if "args" in fields:
        args = fields["args"].get("properties", {})
        if "title" in args:
            return {"args": {"title": "CI contract fixture", "to": "Test reviewer", "subject": "Fixture only",
                             "sections": [{"heading": "Purpose", "text": "This file tests artifact transport."}],
                             "recommendation": "Review the test file.", "table": ""}}
        if "answer" in args:
            return {"args": {"answer": "CI fixture finished; no model inference."}}
        raise AssertionError(f"Unrecognized fixture schema: {args}")
    return "CI fixture response [1]; no model inference."


if __name__ == "__main__":
    fake = FakeOllama()
    fake.answer = fixture_answer
    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(fake))
    with TemporaryDirectory(prefix="iris-ci-") as folder:
        print("CI ONLY: fake model transport; real FastAPI endpoints", flush=True)
        uvicorn.run(create_app(Path(folder), runtime, warm=False), host="127.0.0.1", port=8000, loop="asyncio")
