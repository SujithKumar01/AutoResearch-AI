# apps/worker — Celery workers

Separate processes from the API. Queues: `ml` (training, concurrency 1 per container), `agent` (LangGraph steps),
`default` (profiling, reports, housekeeping). Publishes progress to Redis and persists events to PostgreSQL.

Built from Phase 1 (health task) and Phase 3 (experiment execution).
