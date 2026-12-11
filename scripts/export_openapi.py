"""Write the API's OpenAPI document to apps/web/openapi.json (input for the generated TypeScript client).

uv run python scripts/export_openapi.py          # CI fails if the committed file is out of date
"""

import json
from pathlib import Path

from autoresearch_api.main import create_app
from autoresearch_core.settings import Settings

# The document only describes routes; nothing connects to these. Placeholders keep the script independent of .env
# (CI has none) and make the output identical on every machine.
settings = Settings(
    _env_file=None,  # type: ignore[call-arg]
    database_url="postgresql+psycopg://openapi:openapi@127.0.0.1:5432/openapi",
    redis_url="redis://127.0.0.1:6379/0",
    s3_access_key_id="openapi-export",
    s3_secret_access_key="openapi-export",
    secret_key="openapi-export-only-" + "x" * 32,
)

out = Path(__file__).resolve().parent.parent / "apps" / "web" / "openapi.json"
spec = create_app(settings, readiness_checks=[]).openapi()
out.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n")
print(f"wrote {out.relative_to(out.parents[2])} ({len(spec['paths'])} paths)")
