"""Generate independent lab-only role and test secrets once."""

import os
from pathlib import Path
from secrets import token_hex

target = Path(__file__).resolve().parents[1] / ".env.db"
with open(
    target, "x", encoding="ascii", opener=lambda path, flags: os.open(path, flags, 0o600)
) as stream:
    for name in ("MIGRATOR_PASSWORD", "VERIFIER_PASSWORD", "TEST_ADMIN_PASSWORD"):
        stream.write(f"{name}={token_hex(32)}\n")
