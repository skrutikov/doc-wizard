# DocWizard frontend

React, TypeScript, Vite and assistant-ui.

## Run in development mode

Start the backend stack from the repository root:

```bash
docker compose up -d backend
```

Then run the frontend (Node.js 22):

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to the backend on port 5001.

The Docker Compose frontend is available at http://localhost:8081.

## Update dependencies

Run `npm install` in `frontend/` when intentionally changing dependencies. Commit both `package.json` and `package-lock.json`. Local clean installs, CI and Docker builds use `npm ci` to install the locked dependency tree.

## Chat streaming

The frontend reads the POST `/api/response/stream` SSE response incrementally, preserves the session ID and passes cumulative text to assistant-ui. Assistant messages render Markdown and GFM tables. Stop cancels the browser request; an incomplete turn is not saved by the backend. Nginx disables proxy response buffering.

Completed responses include a server-supplied source list. The frontend displays each citation label, publication title, PDF page link and cosine similarity. Links for the bundled NIST corpus open the original PDF at the matching physical page. These are retrieved passages, not independently verified claims.
