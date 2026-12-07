# packages/engine — ML execution engine (`autoresearch_engine`)

Pure Python, no web/database/queue dependencies. Input: a validated `ExperimentConfig` (schema v1) and a dataset
file. Output: typed results, findings and artifacts. Executes only allowlisted models and preprocessing.

Phase 3 moves the existing, tested prototype package `autoresearch/` here rather than rewriting it (see ADR-004).
