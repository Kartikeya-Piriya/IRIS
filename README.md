# IRIS — Sovereign AI Workbench

SHORE Hackathon · CH-19 · A local-first AI workbench that combines a React/Vite frontend with a FastAPI service and open-weight models via Ollama.

## IRIS in your browser

[Open IRIS in your browser](https://kartikeya-piriya.github.io/IRIS/). No application installation or account required. Choose a model and send a message: the first request downloads model assets (hundreds of MB or more) and uses WebGPU in a browser worker. Use an up-to-date WebGPU-capable browser with hardware acceleration enabled. Chat and selectable-text PDF/text question answering run locally. Model quality, storage and speed depend on the device. Advanced vision, OCR, agent tasks and artifacts require the optional local backend below. The browser edition does not measure network-wide activity.

## IRIS Mobile (experimental)

[Open IRIS Mobile](https://kartikeya-piriya.github.io/IRIS/mobile/) in an updated WebGPU-capable browser such as Chrome on Android. Load one of the Qwen2.5 quantized models; the first load fetches model files from the WebLLM model distribution sources. Inference takes place in a browser worker. Chat and local selectable-text PDF/text document retrieval are available. The app can be added to the home screen; cached resources may work offline, subject to browser storage and device support. The full desktop agent, OCR and vision features remain desktop-only. Real Android GPU inference requires device testing before it can be called verified.

## Download IRIS for Windows

[Download the Windows preview ZIP](https://kartikeya-piriya.github.io/IRIS/downloads/IRIS-Windows-Preview.zip) or visit the [installation guide](https://kartikeya-piriya.github.io/IRIS/install/). Extract all files, install Python 3.12 and Ollama, then run `Start-IRIS.cmd`. On first launch IRIS installs Python dependencies and downloads the three open-weight models. The packaged frontend does not require Node.js. This is a preview release: the launcher has been exercised with a test-only model transport on Linux, and actual Windows GPU inference requires validation. All services bind to loopback. Do not expose the backend to the internet.

## Quick start (run both services on the same computer)

**1. Set up the model runtime and backend once, while online.** Install Python 3.12+, Node.js 22+ and Ollama. Follow [backend setup](backend/README.md), including all three model pulls. Start Ollama with its cloud features disabled, then run FastAPI on port 8000.

**2. In a new terminal, run the frontend from this repository:**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173, keep UI preview **off**, and confirm that Health reports a ready local model. The frontend defaults to http://localhost:8000. If needed, use Settings to set the backend URL.

## Demo flow

1. Open Conversation, keep **Auto model**, and ask a question.
2. Open Documents and add the sample `purchase_sop.docx` and `vendor_bids.xlsx` spreadsheet from `backend/samples/`. Several files can be added at once, and each is read straight away. Most document, presentation, text, code and image files work. Ask a document question and inspect returned sources.
3. Switch to Agents. Both files are already there. Choose **Compare bids** and send it. Inspect the actual trace; download and open the resulting file.
4. Open Vision, attach the sample pressure gauge PNG, and request analysis.
5. Select the outbound connections count in the header to open the network log: observed audit counters are evidence, not a certification of isolation. For stronger demo evidence use an offline machine after downloading the models.

## Verification

- `frontend/`: `npm test`, `npm run build`, and `npm run test:browser`.
- `backend/`: `python -m pytest` after installing development requirements; tests use a stand-in model.
- CI integration exercises the real HTTP endpoints, document indexing, artifact generation and frontend API client with a **test-only** model transport.
- For real inference, start Ollama and FastAPI and run `python backend/tests/live_check.py` from the repository root with the backend environment activated. Independently check answers and artifacts.

The backend was developed for a Mac. Sandboxed code execution is disabled without the macOS sandbox; Windows/Linux support for real inference requires machine testing. Linux CI with Tesseract reads scanned text, but the combined scanned bid-pack ranking test currently fails because the table is not recovered. That test is reported separately as a non-blocking portability limitation. Use separate SOP DOCX and vendor XLSX inputs for a reliable comparison; do not claim that combined scanned bid tables work cross-platform. IRIS is a hackathon prototype with local storage and no user authentication. Never expose it to an untrusted network or submit sensitive files to an unverified server.

## Repository layout

- [frontend/](frontend/) — React interface and API client
- [backend/](backend/) — FastAPI, model routing, RAG, OCR, agent tools and artifact storage
- [API contract](API_CONTRACT.md) and [extensions](API_CONTRACT_EXTENSIONS.md) — shared schemas
