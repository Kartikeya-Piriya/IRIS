# IRIS — API contract v1

SHORE CH-19 | Sovereign on-premises AI workbench

Frontend lives in `frontend/` (branch `frontend/iris`); backend lives in `backend/` (suggested branch `backend/iris`). Both branch from main. Avoid changing the other member's directory. This file is the shared contract. Coordinate schema changes before implementing them.

## Transport
- FastAPI default at http://localhost:8000. Frontend at http://localhost:5173. Enable CORS for http://localhost:5173 and http://127.0.0.1:5173. Production should use same-origin hosting or HTTPS/CORS as appropriate.
- JSON for all requests except uploads. Uploads are multipart/form-data; never set its Content-Type manually.
- All timestamps are ISO 8601 UTC. IDs are opaque nonempty strings. Errors use FastAPI HTTP errors, e.g. 503 {"detail":"Local model unavailable"}. No external model fallback. Never return a mock response from the backend.
- Request cancellation via client abort is best-effort; backend should bound generation, size and agent work. Reject unsupported file types/sizes and never execute uploaded files. Agent tools must be explicitly allowlisted and confined to the workspace; no arbitrary shell execution. Keep secrets off client, verify deployment privacy and access.

## GET /health
200 {"status":"ok","runtime":"ollama","model_ready":true,"local":true,"version":"1.0.0"}.
If reachable but runtime missing, return status "degraded", model_ready:false. "local" means inference stays on the configured trusted local/on-prem runtime, not the user's browser device. Report it truthfully. Never mark health as model-ready with fake inference.

## GET /api/models
200 {"models":[{"id":"qwen2.5:3b","name":"Qwen 2.5 3B","capabilities":["chat","documents","agents"],"ready":true},{"id":"llava:7b","name":"LLaVA 7B","capabilities":["chat","vision"],"ready":true}]}.
Use actual installed model IDs. capabilities subset of chat, documents, vision, agents. Return empty models if none installed.

## POST /api/chat
JSON {"message":"Explain gravity","model":"qwen2.5:3b","history":[{"role":"user","content":"Hello"},{"role":"assistant","content":"Hi"}]}.
200 {"response":"...","model":"qwen2.5:3b","duration_ms":1200}.
History excludes the current message. Response text or markdown. Optional duration_ms is measured, never invented.

## POST /api/documents/upload
Multipart with file field `file` (PDF). 200 {"document_id":"doc_123","filename":"report.pdf","pages":12,"chunks":42,"status":"ready"}.
Process PDF safely, store/index within workspace, return ready only after indexing finishes. Suggested max 20 MiB. Return 400/413/415 on invalid files. No fabricated chunk/page counts.

## POST /api/documents/query
JSON {"document_id":"doc_123","question":"Summarize section one.","model":"qwen2.5:3b"}.
200 {"response":"...","model":"qwen2.5:3b","sources":[{"page":1,"snippet":"Relevant extracted text"}],"duration_ms":1500}. Page numbers are 1-based. Return 404 for unknown document ID. Sources can be empty when no relevant text is found, and the answer must acknowledge insufficient evidence.

## POST /api/images/analyze
Multipart fields `file` (PNG/JPEG/WebP, suggested max 10 MiB), `prompt`, `model`. 200 {"response":"...","model":"llava:7b","duration_ms":1000}. Reject incompatible models or unsupported images, no fake vision.

## POST /api/agents/run
JSON {"task":"Summarize this workspace document and list tasks","model":"qwen2.5:3b","document_ids":["doc_123"]}.
200 {"response":"...","model":"qwen2.5:3b","status":"completed","steps":[{"name":"Retrieve context","status":"completed","detail":"Retrieved 3 chunks"},{"name":"Plan","status":"completed","detail":"..."}],"duration_ms":3000}.
Step status: pending, running, completed, failed, skipped. Report actual tool execution, not fabricated traces. Final status: completed, failed, partial. This v1 is synchronous HTTP; frontend shows pending while awaiting it and reports the returned trace. Streaming/polling optional future enhancement.

## Privacy and demo
Mock mode exists only in the frontend, explicitly labeled and opt-in. Real mode default; failed requests must show an error, never silently switch to mock. Conversation text is held in browser session memory by default; optionally persist locally only when user opts in. File preview URLs are local and revoked. Backend teammate owns retention, access control, isolation, encryption and deletion; user-facing claims must be supported by real implementation. Provide a public demo with synthetic data only to meet the hackathon hosting requirement; do not expose a personal workstation model server to the internet without secure access controls.

## Integration checklist
1. Start local runtime, install an open-weight text and vision model.
2. Run FastAPI on port 8000 and verify health/models.
3. In frontend copy .env.example to .env.local, set VITE_API_BASE_URL, npm install, npm run dev.
4. Test chat, PDF upload/query with citations, vision and agent task; capture measured results.
5. Build with npm run build. Deploy against a secure backend; measure and document actual capabilities.
