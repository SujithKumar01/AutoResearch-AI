# apps/web — Next.js frontend

Next.js 16 (App Router), TypeScript 5.9, Tailwind CSS 4, shadcn/ui, TanStack Query, React Hook Form + Zod, Recharts.
Talks to the backend only through the versioned REST API (`/api/v1`) and SSE streams. No ML logic here.
The typed API client is generated from the backend OpenAPI document.

Built in Phase 1 (skeleton, auth pages) and Phase 6 (product screens). See `docs/ARCHITECTURE.md`.

## Run

```bash
npm install            # once
npm run dev            # http://localhost:3100 (expects the API on :8100; `make api` from the repo root)
npm run gen:api        # regenerate src/lib/api/schema.d.ts after API changes (`uv run python scripts/export_openapi.py` first)
npm run lint && npm run typecheck && npm run build
```

`/api/v1/*` is proxied to `API_INTERNAL_URL` (default `http://127.0.0.1:8100`). Rewrites are resolved at build time,
so the Docker image is built with `API_INTERNAL_URL=http://api:8000`.

Note: this Next.js version differs from older releases (see `AGENTS.md`). Read `node_modules/next/dist/docs/` before
using an unfamiliar API. Cache Components is on, so request-time data must sit inside `<Suspense>` (see `src/app/status`).
