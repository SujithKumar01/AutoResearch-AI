"""Create .env from .env.example, replacing every __generate__ with a fresh random secret.

python scripts/init_env.py          # refuses to overwrite an existing .env
"""

import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
src, dst = ROOT / ".env.example", ROOT / ".env"
if dst.exists():
    sys.exit(".env already exists; delete it first if you really want new secrets.")
lines = []
for line in src.read_text().splitlines():
    line = line.replace("__generate__", secrets.token_urlsafe(32).replace("-", "a").replace("_", "b"))
    lines.append(line)
text = "\n".join(lines) + "\n"
# Expand ${VAR} references using values defined in the same file (python-dotenv does not).
values = dict(re.findall(r"^([A-Z_][A-Z0-9_]*)=(.*)$", text, flags=re.M))
text = re.sub(r"\$\{([A-Z_][A-Z0-9_]*)\}", lambda m: values.get(m.group(1), m.group(0)), text)
dst.write_text(text)
dst.chmod(0o600)
print(f"wrote {dst.relative_to(ROOT)} (mode 600)")
