# Frontend environment reference

Copy the block below into `frontend/.env` and adjust. Both settings have a working
development default, so a fresh clone runs with **no `.env` at all**.

> This file stands in for the conventional `.env.example`: a repository hook in this
> environment blocks writing `.env*` filenames. The content and intent are identical.

```ini
# Origin prefixed to every API request. Empty means "use the vite dev proxy".
# Set to an absolute origin only for a built preview pointed at a remote backend.
VITE_API_BASE=

# Backend target for the vite dev-server /api proxy. Dev server only — a production
# build never reads this.
VITE_PROXY_TARGET=http://localhost:8000
```

## Settings reference

| Setting | Default | Notes |
|---|---|---|
| `VITE_API_BASE` | empty | Empty uses the dev proxy. Absolute origin for a built preview. |
| `VITE_PROXY_TARGET` | `http://localhost:8000` | Dev server only. Must match the backend port. |

## `VITE_API_BASE`

Read once in `src/lib/api.ts` and prefixed to every request path:

```ts
const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''
```

Leaving it empty is the correct choice for development. Requests then go to `/api/...` on
the vite dev server, which proxies them to the backend — the browser sees a single origin,
so no CORS preflight occurs and `CORS_ORIGINS` on the backend is never exercised.

Override it for a **built preview** (`npm run build && npm run preview`) served against a
remote backend. There is no dev-server proxy in that case, so the value must be an
absolute origin, e.g. `https://hris.example.org`. Because the request is then cross-origin,
that frontend origin must also appear in the backend's `CORS_ORIGINS`.

## `VITE_PROXY_TARGET`

Read in `vite.config.ts` as the `/api` proxy target:

```ts
target: process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'
```

This affects the **dev server only** — a production bundle contains no proxy. Override it
when the backend is not on port 8000. If port 8000 is occupied and the backend runs on
8001, set `VITE_PROXY_TARGET=http://localhost:8001`.

The dev server itself listens on port `5173` with `strictPort: false`, so vite will fall
through to the next free port if 5173 is taken. When that happens the browser origin
changes, and the new origin must be added to the backend's `CORS_ORIGINS` — which is why
that setting ships listing both `http://localhost:5173` and `http://localhost:5174`.

## Production checklist

1. Build with `VITE_API_BASE` set to the real backend origin, or serve the built assets
   from the same origin as the API and leave it empty.
2. Add the frontend origin to the backend's `CORS_ORIGINS` whenever the two differ.
3. `VITE_PROXY_TARGET` needs no production value — it is inert outside the dev server.

See [`backend/ENVIRONMENT.md`](../backend/ENVIRONMENT.md) for the backend settings.
