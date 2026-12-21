# IRIS Mobile — experimental browser-local edition

Installable mobile web app for compatible Chrome/Android and other WebGPU browsers. No APK or backend server is required. Chat uses WebLLM 0.2.89 and quantized Qwen2.5 0.5B or 1.5B models. On first load, the runtime downloads model code and weights and stores these using its browser cache. Prompt data is passed to the worker, not sent to a remote inference endpoint. The shell is precached by the service worker; model caches can be evicted by the browser. Use airplane mode to verify offline inference after the model loads.

Document retrieval uses selectable text from PDFs (PDF.js) or text/code files, 800-character overlapping chunks, and a lexical relevance score. The best excerpts are sent to the local model with source labels. Source cards show retrieved text as evidence, not guaranteed factual verification. No scanned-document OCR, image understanding or tool-executing agents in the mobile edition. These remain in IRIS desktop.

## Development
`npm ci`, `npm test`, `npm run build`.

The deployment base is /IRIS/mobile/. The Pages workflow copies dist to the hosted workbench. A physical-device test is still required for Android actual inference, sustained memory and offline model availability.

## S25 Ultra acceptance test
1. Open the mobile link in Chrome, choose Qwen 0.5B, and wait for Model ready.
2. Ask "What is local AI? Explain in one sentence." Confirm a generated response, not a sample.
3. Attach a small selectable-text PDF or TXT file and ask a specific factual question; inspect source excerpts.
4. Disconnect mobile data and Wi-Fi, ask a new question with the model already loaded.
5. Reopen the home-screen app offline and attempt to load the model from cache. If it fails, record the error rather than claiming offline persistence.
6. Repeat with Qwen 1.5B only if the small model works; monitor heat and performance. Report the browser version, model, and any errors.
