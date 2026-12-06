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
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to the backend on port 5001.

The Docker Compose frontend is available at http://localhost:8081.
