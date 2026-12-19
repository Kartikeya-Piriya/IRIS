# IRIS workbench, frontend

React + Vite + Tailwind frontend for SHORE Hackathon CH-19. This branch owns the user-facing application; the FastAPI backend and open-weight model runtime are developed separately.

## Start the frontend

Requirements: Node.js 20.19+ or 22.12+, npm. Start the backend and local inference runtime using the backend team's setup first.

```bash
cd frontend
npm install
# Copy .env.example to .env.local, or change endpoint in Settings
npm run dev
```

Open http://localhost:5173. Default endpoint: http://localhost:8000. The frontend only reports model readiness from backend health and model discovery. No automatic mock fallback.

## Integration

The shared [API contract](../API_CONTRACT.md) is the source of truth. It covers all seven endpoints and exact request/response shapes. Backend must enable CORS for the frontend development server and return real model IDs and capabilities. Use `VITE_API_BASE_URL` at build time or enter an endpoint in Settings. Empty base uses same-origin routing.

## Run / verify

```bash
npm test
npm run build
npm run preview
```

- Unit tests validate request paths, exact JSON/multipart payloads, validation, cancellation, and error handling.
- In Settings, confirm real mode and a reachable backend. Verify model readiness.
- Start a conversation, send a question, and inspect backend output. Verify a disconnected backend gives an explicit error.
- Open Documents, add one or more files, and ask. Each file is read as soon as it is added. Check the returned page references against the file.
- Open Vision, add a picture, and ask about it.
- Open Agents, execute a bounded task, and verify the returned actual steps and result.
- Try light/dark appearance, new sessions/history, cancelling a request, invalid files, network failure, and model switching.
- In Settings, explicitly enable UI preview to inspect workflows without backend. Fixture text clearly states no inference was performed. Switching modes clears conversation and attachments to avoid confusing evidence.
- Browser history is session memory only. Theme preference is stored locally; the backend controls its own retention.

## Deployment

`npm run build` outputs `dist/`. Serve it through a static host or backend reverse proxy. For the hackathon's public demo URL, use a secured sample-data backend (same origin preferred); keep personal documents, credentials, and local machine services private. A public static site alone cannot reach a backend running only on a judge's inaccessible localhost. Do not advertise true inference until end-to-end tests pass.

## Layout

```
frontend/
  index.html
  public/iris.svg
  src/
    App.jsx       state, requests and page layout
    parts.jsx     answers, files, steps and small controls
    Orb.jsx       the moving glass orb
    content.js    the words on each opening screen
    main.jsx
    styles.css    both themes, all sizes
    api.js
    mock.js
  tests/api.test.js
  .env.example
  vite.config.js
  tailwind.config.js
  postcss.config.js
  package.json
```

## Design notes

- The glass orb stands for work that stays inside. It ripples as people type, swirls while IRIS works, swells when a file is dragged in, and pulses when an answer arrives. It rests when the window is not in use, and the large one holds still during a job, so the AI gets the graphics power. It stops for people who ask their computer for less motion.
- The header always shows how many outbound connections the backend has seen. It turns red if there are any.
- The Instrument Sans typeface is bundled with the app, so nothing loads from the internet. Its licence (SIL Open Font License) is in the npm package.

## Implementation notes

- Synchronous API requests show actual pending status and returned execution traces. Client cancellation does not guarantee the backend stops.
- PDF preview uses the browser's native PDF renderer; image preview is local. Frontend file validation is a convenience, not a security boundary. Backend must validate files independently.
- Privacy/readiness claims reflect actual backend-reported state and do not certify model locality, access control, or retention.
- AI assistance: source developed with ChatGPT and redesigned with Claude; team is responsible for reviewing and explaining it. Backend teammate contributes separate implementation.

## CH-19 addendum

The official brief also requires automatic model selection, local OCR, sandboxed Python/spreadsheet tools, SOP retrieval, tangible Word/PPTX/Excel/code artifacts and network audit evidence. See [API_CONTRACT_EXTENSIONS.md](../API_CONTRACT_EXTENSIONS.md) on main. The frontend displays an Auto selector if reported by the backend, lets an agent choose the output format, downloads backend-produced artifacts via IDs, and exposes a live audit refresh in Settings. No telemetry values or successful artifacts are fabricated. These capabilities depend on the backend implementation and independent proof of actual network isolation.

Browser checks: after `npm run build`, run `npx playwright install chromium` and `npm run test:browser`. CI captures actual screenshots of the compiled app with explicit preview fixtures under `test-results/screenshots/`. The pinned Playwright version hangs on Node 26; use Node 22, as CI does.
