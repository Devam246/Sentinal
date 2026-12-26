"""Generate local signing keys and separate synthetic passwords without printing them."""

import os
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
for filename, names in (
    (".env.auth", ("SENTINEL_JWT_KEY", "SENTINEL_LIMITER_KEY")),
    (".env.customers", ("DEMO_ALICE", "DEMO_BOB", "DEMO_ADMIN")),
):
    path = root / filename
    if not path.exists():
        with open(
            path, "x", encoding="ascii", opener=lambda name, flags: os.open(name, flags, 0o600)
        ) as out:
            for name in names:
                out.write(f"{name}={token_hex(32)}\n")
