# IRIS — CH-19 API extension (v1.1)

The official brief additionally requires automatic multi-model routing, local OCR, sandboxed Python/spreadsheet tools, local SOP retrieval, tangible documents and network telemetry evidence. Preserve every v1 endpoint and response.

## Automatic routing
GET /api/models may include a virtual selector {"id":"auto","name":"Auto · task-based routing","capabilities":["chat","documents","vision","agents"],"ready":true}; only expose this when backend implements actual task-based routing. Requests with model:"auto" use backend routing. Return the actual selected model in each response's model field. If not implemented, omit this selector.

## Agent-produced artifacts
POST /api/agents/run supports optional output_format: "docx", "pptx", "xlsx", "code", or "text". Omitted means backend decides. Respond with actual generated files only:
{"response":"Created the file.","model":"actual-local-model","status":"completed","steps":[{"name":"Generate deliverable","status":"completed","detail":"Wrote approval.docx"}],"artifacts":[{"id":"opaque-artifact-id","filename":"approval.docx","mime_type":"application/vnd.openxmlformats-officedocument.wordprocessingml.document","size_bytes":18433}],"duration_ms":1234}
Never report artifacts that do not exist. Unsupported formats return 400 or partial with explanatory detail. Code tools may only execute in a real bounded sandbox; do not claim safety without isolation. OCR, SOP RAG and spreadsheet operations are genuine tools, with real steps. Do not execute uploaded binaries.

GET /api/artifacts/{artifact_id} returns valid binary file attachment with Content-Type and Content-Disposition. Resolve opaque IDs using controlled workspace storage, check authorization, reject traversal and do not expose arbitrary filesystem paths. 404 unknown ID. Frontend uses configured API base only, never arbitrary URLs supplied by model.

## Network audit
GET /api/audit returns an actual observation for the current runtime/workspace:
{"scope":"agent and inference process traffic","source":"OS firewall logs / capture / instrumented HTTP clients","started_at":"2026-12-19T04:00:00Z","observed_outbound_requests":0,"blocked_outbound_requests":0,"verified":false,"events":[{"timestamp":"2026-12-19T04:00:03Z","action":"model inference","destination":"127.0.0.1:11434","disposition":"local"}],"limitations":"Application-level counters only; cannot verify OS-level isolation."}
disposition: local, blocked, outbound, unknown. Return actual data, nullable counters if unavailable. verified=true only when monitored scope and network enforcement/capture substantiate zero outbound calls. Application-level logs alone are not proof of air gap. If telemetry is not implemented return 501/404, and frontend displays unavailable. No synthetic zero or fake evidence.

The public demo must use sample data and truthful locality wording. Full air-gap evidence should be demonstrated offline in a controlled environment; provide separate hosted judging preview with safe sample data. Inference and tools must never silently fall back to external cloud APIs.
