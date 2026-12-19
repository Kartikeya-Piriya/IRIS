"""IRIS backend. Start it with: uvicorn main:app --port 8000

The nine endpoints and their formats follow API_CONTRACT.md.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

import config
from agents import sandbox
from agents.loop import Agent
from assistant import Assistant
from errors import ApiError
from models.router import AUTO, Router
from models.runtime import Runtime, make_runtime
from rag import extract
from rag.index import Index
from rag.ocr import Ocr
from rag.vision import look
from store import Store
from telemetry import NetworkMonitor, is_local

log = logging.getLogger("iris")
MEDIA = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "code": "text/x-python",
}


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=50_000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    model: str | None = AUTO
    history: list[Turn] = Field(default=[], max_length=500)


class QueryIn(BaseModel):
    document_id: str
    question: str = Field(min_length=1, max_length=4000)
    model: str | None = AUTO


class TaskIn(BaseModel):
    task: str = Field(min_length=3, max_length=4000)
    model: str | None = AUTO
    document_ids: list[str] = Field(default=[], max_length=20)
    output_format: Literal["docx", "pptx", "xlsx", "code", "text"] | None = None


class Gate:
    """Innermost layer: turns away oversized uploads early, and keeps crashes readable for the browser."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def track(message):
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        size = dict(scope["headers"]).get(b"content-length", b"0")
        if size.isdigit() and int(size) > config.MAX_UPLOAD_BYTES + 100_000:
            return await fail(too_large())(scope, receive, send)
        try:
            await self.app(scope, receive, track)
        except Exception:
            log.exception("Unexpected error")
            if started:
                raise
            await fail(ApiError(500, "Something went wrong inside IRIS. See the backend log."))(scope, receive, send)


def too_large() -> ApiError:
    return ApiError(413, f"The file is over {config.MAX_UPLOAD_BYTES // 1048576} MB.")


def fail(error: ApiError) -> JSONResponse:
    return JSONResponse({"detail": error.message}, error.status)


def since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


async def read_upload(file: UploadFile) -> bytes:
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise too_large()
    return data


def create_app(data_dir: Path = config.DATA_DIR, runtime: Runtime | None = None, warm: bool = True) -> FastAPI:
    monitor = NetworkMonitor(config.ALLOWED_HOSTS)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        monitor.install_guard()
        monitor.start()
        s = app.state
        s.store, s.ocr = Store(data_dir), Ocr(config.DATA_DIR)
        s.runtime = runtime or make_runtime(config.PROVIDER, config.MODEL_URL, config.CONTEXT_TOKENS, config.MODEL_TIMEOUT)
        s.runtime.on_request = monitor.model_request
        s.router = Router(s.runtime, config.MODELS)
        s.index = Index(s.store, s.router, s.ocr)
        s.assistant, s.agent = Assistant(s.router, s.index), Agent(s.index, s.store)
        s.sandbox = await asyncio.to_thread(sandbox.engine)
        stop = threading.Event()
        if warm:
            threading.Thread(target=s.ocr.stay_ready, args=(stop,), daemon=True).start()
        yield
        stop.set()
        await s.runtime.close()
        monitor.stop()
        s.store.close()

    app = FastAPI(title="IRIS", version=config.VERSION, lifespan=lifespan)
    # The last one added runs first.
    app.add_middleware(Gate)
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.SERVER_NAMES)
    s = app.state

    @app.exception_handler(ApiError)
    async def api_error(_, exc: ApiError):
        return fail(exc)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc: RequestValidationError):
        first = exc.errors()[0]
        field = ".".join(str(p) for p in first["loc"] if p not in ("body", "query", "path"))
        return fail(ApiError(422, f"{field or 'Request'}: {first['msg']}"))

    @app.exception_handler(HTTPException)
    async def http_error(_, exc: HTTPException):
        return fail(ApiError(exc.status_code, str(exc.detail)))

    @app.get("/health")
    async def health():
        try:
            installed = await s.runtime.installed()
        except ApiError:
            installed = {}
        ready = all(s.router.models[role] in installed for role in ("chat", "reason"))
        return {
            "status": "ok" if ready else "degraded", "runtime": s.runtime.provider, "model_ready": ready,
            "local": is_local(urlsplit(s.runtime.url).hostname), "version": config.VERSION,
        }

    @app.get("/api/models")
    async def models():
        return {"models": await s.router.describe()}

    @app.post("/api/chat")
    async def chat(body: ChatIn):
        started = time.monotonic()
        response, model = await s.assistant.chat(body.message, [t.model_dump() for t in body.history], body.model)
        return {"response": response, "model": model, "duration_ms": since(started)}

    @app.post("/api/documents/upload")
    async def upload(file: UploadFile = File()):
        extract.kind_of(file.filename or "")
        doc = await s.index.add(file.filename or "", await read_upload(file))
        return {**{k: doc[k] for k in ("document_id", "filename", "pages", "chunks")}, "status": "ready"}

    @app.post("/api/documents/query")
    async def query(body: QueryIn):
        started = time.monotonic()
        response, sources, model = await s.assistant.ask(body.document_id, body.question, body.model)
        return {
            "response": response, "model": model,
            "sources": [{"page": x["page"] or 1, "snippet": x["snippet"][:400]} for x in sources],  # files without pages count as page 1
            "duration_ms": since(started),
        }

    @app.post("/api/images/analyze")
    async def analyze(file: UploadFile = File(), prompt: str = Form("Describe this image for an engineer.", max_length=4000), model: str = Form(AUTO)):
        started = time.monotonic()
        if extract.kind_of(file.filename or "") != "image":
            raise ApiError(415, "Send an image, such as PNG, JPG, WebP or HEIC.")
        image = await asyncio.to_thread(extract.open_image, await read_upload(file))
        seen = await look(s.router, s.ocr, image, prompt, model)
        return {"response": seen["answer"], "model": seen["model"], "duration_ms": since(started)}

    @app.post("/api/agents/run")
    async def run_agent(body: TaskIn, request: Request):
        started = time.monotonic()
        work = asyncio.create_task(s.agent.run(body.task, body.document_ids, body.model, body.output_format))
        while not (await asyncio.wait([work], timeout=1))[0]:
            if await request.is_disconnected():  # the page was closed, so stop instead of keeping the model busy
                work.cancel()
        if work.cancelled():
            raise ApiError(499, "The request was cancelled.")
        run = work.result()
        plan = [{"name": "Plan the task", "status": "completed", "detail": "\n".join(run["plan"])}] if run["plan"] else []
        return {
            "response": run["answer"], "model": run["model"], "status": run["status"],
            "steps": plan + [{"name": x["summary"], "status": x["status"], "detail": x["output"]} for x in run["steps"]],
            "artifacts": [{"id": f["file_id"], "filename": f["filename"], "mime_type": MEDIA[f["kind"]], "size_bytes": f["size_bytes"]} for f in run["files"]],
            "duration_ms": since(started),
        }

    @app.get("/api/artifacts/{artifact_id}")
    async def artifact(artifact_id: str):
        row = s.store.one("SELECT * FROM files WHERE file_id=?", (artifact_id,))
        if not row or not Path(row["path"]).exists():
            raise ApiError(404, "That file does not exist.")
        return FileResponse(row["path"], media_type=MEDIA[row["kind"]], filename=row["filename"])

    @app.get("/api/audit")
    async def audit():
        return monitor.report()

    return app


app = create_app()
