"""Talks to the local model server. Two kinds work: Ollama, and anything OpenAI-compatible (vLLM)."""
from __future__ import annotations

import asyncio

import httpx

import config
from errors import ApiError


def full_name(model: str) -> str:
    return model if ":" in model else f"{model}:latest"


class Runtime:
    """Shared plumbing. One request at a time, so a small machine never loads two models at once."""

    provider = ""

    def __init__(self, url: str, context_tokens: int = 8192, timeout: float = 300, transport=None, on_request=None):
        self.url, self.context_tokens = url, context_tokens
        # trust_env=False: never pick up a proxy from the environment.
        self.http = httpx.AsyncClient(
            base_url=url, trust_env=False, transport=transport, timeout=httpx.Timeout(timeout, connect=5),
            event_hooks={"request": [self._record]},
        )
        self.on_request = on_request
        self._abilities: dict[str, set[str]] = {}
        self.turn = asyncio.Lock()

    async def _record(self, request: httpx.Request) -> None:
        action = {"chat": "model inference", "completions": "model inference", "embed": "document embedding", "embeddings": "document embedding"}
        if self.on_request and (name := action.get(request.url.path.rsplit("/", 1)[-1])):
            self.on_request(name, f"{request.url.host}:{request.url.port or 80}")

    async def close(self) -> None:
        await self.http.aclose()

    def _offline(self) -> ApiError:
        return ApiError(503, f"The model server at {self.url} is not running. Start it and try again.")

    async def _fail(self, response: httpx.Response, model: str) -> None:
        if response.status_code < 400:
            return
        await response.aread()
        if response.status_code == 404:
            raise ApiError(503, f"The model {model} is not installed on the model server.")
        raise ApiError(502, f"The model server returned an error: {response.text[:300]}")

    async def _post(self, path: str, body: dict) -> dict:
        async with self.turn:
            try:
                response = await self.http.post(path, json=body)
                await self._fail(response, body["model"])
                return response.json()
            except (httpx.ConnectError, httpx.ConnectTimeout):
                raise self._offline() from None
            except (httpx.HTTPError, ValueError) as exc:
                raise ApiError(502, f"The model did not finish answering ({type(exc).__name__}).") from None



class OllamaRuntime(Runtime):
    provider = "ollama"

    def _body(self, model, messages, schema, images, temperature, max_tokens) -> dict:
        messages = [dict(m) for m in messages]
        if images:
            messages[-1]["images"] = images
        body = {
            "model": model, "messages": messages, "stream": False, "think": False, "keep_alive": "10m",
            "options": {"num_ctx": self.context_tokens, "temperature": temperature, "num_predict": max_tokens},
        }
        if schema:
            body["format"] = schema
        return body

    async def chat(self, model, messages, *, schema=None, images=None, temperature=0.2, max_tokens=1200) -> str:
        data = await self._post("/api/chat", self._body(model, messages, schema, images, temperature, max_tokens))
        return data.get("message", {}).get("content", "")

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        data = await self._post("/api/embed", {"model": model, "input": texts, "truncate": True})
        return data["embeddings"]

    async def installed(self) -> dict[str, int]:
        try:
            response = await self.http.get("/api/tags", timeout=5)
            response.raise_for_status()
            return {m["name"]: m.get("size", 0) for m in response.json()["models"]}
        except (httpx.HTTPError, ValueError, KeyError):
            raise self._offline() from None


    async def abilities(self, model: str) -> set[str]:
        """What Ollama itself says the model can do, such as completion, vision or embedding."""
        if model not in self._abilities:
            try:
                response = await self.http.post("/api/show", json={"model": model}, timeout=10)
                response.raise_for_status()
                self._abilities[model] = set(response.json().get("capabilities", []))
            except (httpx.HTTPError, ValueError):
                raise self._offline() from None
        return self._abilities[model]


class OpenAIRuntime(Runtime):
    provider = "openai"

    def _body(self, model, messages, schema, images, temperature, max_tokens) -> dict:
        messages = [dict(m) for m in messages]
        if images:
            messages[-1]["content"] = [{"type": "text", "text": messages[-1]["content"]}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{i}"}} for i in images
            ]
        body = {"model": model, "messages": messages, "stream": False, "temperature": temperature, "max_tokens": max_tokens}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}
        return body

    async def chat(self, model, messages, *, schema=None, images=None, temperature=0.2, max_tokens=1200) -> str:
        body = self._body(model, messages, schema, images, temperature, max_tokens)
        data = await self._post("/v1/chat/completions", body)
        return data["choices"][0]["message"].get("content") or ""

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        data = await self._post("/v1/embeddings", {"model": model, "input": texts})
        return [item["embedding"] for item in data["data"]]

    async def installed(self) -> dict[str, int]:
        try:
            response = await self.http.get("/v1/models", timeout=5)
            response.raise_for_status()
            return {m["id"]: 0 for m in response.json()["data"]}
        except (httpx.HTTPError, ValueError, KeyError):
            raise self._offline() from None

    async def abilities(self, model: str) -> set[str]:
        """This kind of server does not say, so go by the job each model was given in the settings."""
        jobs = {role for role, name in config.MODELS.items() if name == model}
        return {"embedding"} if jobs == {"embed"} else {"completion"} | ({"vision"} if "vision" in jobs else set())


def make_runtime(provider: str, url: str, context_tokens: int, timeout: float, on_request=None) -> Runtime:
    kinds = {"ollama": OllamaRuntime, "openai": OpenAIRuntime}
    if provider not in kinds:
        raise ValueError(f"IRIS_PROVIDER must be one of {', '.join(kinds)}")
    return kinds[provider](url, context_tokens, timeout, on_request=on_request)
