# infra/compose — Docker Compose

Profiles: `infra` (postgres, redis, seaweedfs-s3, mlflow), `app` (api, worker-ml, worker-agent, web),
`obs` (otel-collector, prometheus, grafana). Sized for a 16 GB Apple Silicon Mac. Built in Phase 1.
