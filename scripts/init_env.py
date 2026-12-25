"""Create lab credentials once, without printing or replacing them."""

import os
from pathlib import Path
from secrets import token_hex

target = Path(__file__).resolve().parents[1] / ".env"
with open(
    target, "x", encoding="ascii", opener=lambda path, flags: os.open(path, flags, 0o600)
) as output:
    for name in ("POSTGRES_PASSWORD", "SENTINEL_DB_PASSWORD"):
        output.write(f"{name}={token_hex(32)}\n")
