"""Write the API's OpenAPI document to apps/web/openapi.json (input for the generated TypeScript client).

uv run python scripts/export_openapi.py          # CI fails if the committed file is out of date
"""

import json
from pathlib import Path

from autoresearch_api.main import create_app

out = Path(__file__).resolve().parent.parent / "apps" / "web" / "openapi.json"
spec = create_app(readiness_checks=[]).openapi()
out.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n")
print(f"wrote {out.relative_to(out.parents[2])} ({len(spec['paths'])} paths)")
