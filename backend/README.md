# IRIS backend

The FastAPI backend for IRIS (SHORE Hackathon 2026, CH-19). It runs open-weight AI models on your own computer and makes no internet calls.

## What you need

- Python 3.12 or newer
- [Ollama](https://ollama.com/download)
- About 5 GB of free disk and at least 8 GB of memory

| Feature | Mac | Windows or Linux |
|---|---|---|
| Chat, documents, images, agent, Office files | Yes | Should work, not tested yet |
| Reading scans (OCR) | Built in. Needs Xcode or its command line tools | Needs Tesseract installed, not tested yet |
| Running AI-written code | Yes, in the macOS sandbox | Off. IRIS refuses to run code without a sandbox |
| Live network watcher | Yes | Needs `lsof`. The guard inside IRIS works everywhere |

## Set up

Do this once, while you are online.

```bash
ollama pull qwen3.5:2b
ollama pull qwen2.5-coder:1.5b
ollama pull nomic-embed-text
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On Windows, use `.venv\Scripts\pip` and `.venv\Scripts\python` instead.

## Run

Start Ollama with its cloud features off:

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
```

Then, in another terminal:

```bash
cd backend
.venv/bin/python -m uvicorn main:app --port 8000
```

Open <http://localhost:8000/health>. `"status": "ok"` means the main model is ready. Try every endpoint at <http://localhost:8000/docs>. That page loads its styling from the internet, so it only works while you are online. The API itself does not.

Do not install `uvicorn[standard]`. Its faster event loop opens connections in a way the network guard cannot see.

## The API

The nine endpoints follow `API_CONTRACT.md` in the main folder of the repo. A few details it leaves open:

- **Files:** PDF, Word, Excel, PowerPoint, CSV, HTML, images and any plain text or code file, up to 25 MB. On a Mac also `.doc`, `.rtf`, `.odt` and iPhone photos (`.heic`). Programs, archives, sound and video are refused. The agent ranks bids from a spreadsheet, or from a table in a Word file, PowerPoint, web page, scanned PDF or image. A table in a PDF with selectable text is not recognised yet, so use the spreadsheet or a scan for that. Files without pages report page 1.
- **General questions:** "explain this" or "summarise the key points" reads pieces spread across the whole document. A specific question is searched.
- **Agent with several files:** the endpoint takes many `document_ids`. `samples/purchase_sop.docx` with `samples/vendor_bids.xlsx` is the most reliable demo. On a Mac, `samples/bid_pack.pdf` holds everything in one scan.
- **Agent:** one task at a time (a second gets error 409). It answers when the whole task is done, which takes 1 to 2 minutes here, so the frontend must not time out early. If a task fails, `status` is `"failed"`, `response` says why, and `steps` shows what was tried.
- **Auto:** `"model": "auto"` sends code to the code model, images to the vision model and the rest to the main model.
- **Audit:** `verified` is always `false`. IRIS watches its connections, which is strong evidence but not proof of isolation.

## Settings

Copy `.env.example` to `.env` and edit it. To move to a GPU server running vLLM, set `IRIS_PROVIDER=openai`, `IRIS_MODEL_URL` and `IRIS_ALLOWED_HOSTS`. This path is written but has not been tried on a real vLLM server.

## Test

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

These use a stand-in for the model, so they are quick. To check the real models, start Ollama and the backend, then run the demo story:

```bash
.venv/bin/python tests/live_check.py
```

It creates sample files in `samples/`. All names and figures in them are invented.

## How it works

| Folder or file | Job |
|---|---|
| `main.py` | The API |
| `models/` | Talks to Ollama or vLLM, and picks a model for each job |
| `rag/` | Reads files, recognises text in scans, searches documents |
| `agents/` | The agent loop, its allowed tools, the code sandbox, and the Office file makers |
| `telemetry.py` | Blocks and records network connections |

**The agent** picks from a fixed list of nine tools in `agents/tools.py` and cannot do anything else. It must read every attached file before it writes one. Numbers that are not in your files or in a calculation are sent back to be fixed, and any that remain are listed for you in the final answer. Claims such as "the highest score" are checked against the ranking table in the same way. Each finished file is opened again to check it.

**The zero-internet proof** has two layers. The guard stops the Python process from connecting to, or looking up, any other computer. The watcher asks the operating system every two seconds what connections IRIS and Ollama have open. Both feed `/api/audit`. A connection shorter than that could be missed, so for the strongest proof also turn Wi-Fi off during the demo.

## Limits

- One model request and one agent task run at a time, so a small computer stays responsive.
- Small models make mistakes. Read every document before you sign it.
- There are no user accounts. IRIS only answers on this computer by default.
