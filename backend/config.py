"""Settings. Every value can be set in the environment or in backend/.env."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env_file(BASE / ".env")


def _list(name: str, default: str) -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


VERSION = "1.0.0"
DATA_DIR = Path(os.environ.get("IRIS_DATA_DIR", BASE / "data")).resolve()

# "ollama" or "openai" (any OpenAI-compatible server on your own network, such as vLLM)
PROVIDER = os.environ.get("IRIS_PROVIDER", "ollama")
MODEL_URL = os.environ.get("IRIS_MODEL_URL", "http://127.0.0.1:11434").rstrip("/")
MODELS = {
    "chat": os.environ.get("IRIS_MODEL_CHAT", "qwen3.5:2b"),
    "reason": os.environ.get("IRIS_MODEL_REASON", "qwen3.5:2b"),
    "code": os.environ.get("IRIS_MODEL_CODE", "qwen2.5-coder:1.5b"),
    "vision": os.environ.get("IRIS_MODEL_VISION", "qwen3.5:2b"),
    "embed": os.environ.get("IRIS_MODEL_EMBED", "nomic-embed-text:latest"),
}
CONTEXT_TOKENS = int(os.environ.get("IRIS_CONTEXT_TOKENS", "8192"))
MODEL_TIMEOUT = float(os.environ.get("IRIS_MODEL_TIMEOUT", "300"))

# Hosts IRIS may connect to besides this machine, such as your own GPU server's IP. Empty = none.
ALLOWED_HOSTS = set(_list("IRIS_ALLOWED_HOSTS", ""))
CORS_ORIGINS = _list("IRIS_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
# Names this backend answers to. Add one only if you serve IRIS to other machines.
SERVER_NAMES = _list("IRIS_SERVER_NAMES", "localhost,127.0.0.1")

MAX_UPLOAD_BYTES = int(os.environ.get("IRIS_MAX_UPLOAD_MB", "25")) * 1024 * 1024
# Browsers give up on a request after about 5 minutes, so stop a little sooner.
AGENT_TIMEOUT = float(os.environ.get("IRIS_AGENT_TIMEOUT", "285"))
AGENT_MAX_STEPS = int(os.environ.get("IRIS_AGENT_MAX_STEPS", "14"))
