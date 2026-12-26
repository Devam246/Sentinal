"""Summarize only complete, verified trial sets."""

import json
from collections import Counter
from math import ceil
from pathlib import Path
from typing import Any


def percentile(values: list[float], fraction: float) -> float:
    return sorted(values)[ceil(len(values) * fraction) - 1]


def main() -> None:
    data = json.loads(Path("reports/benchmark.json").read_text(encoding="utf8"))
    rows: list[dict[str, Any]] = data["trials"]
    if len(rows) != 120 or not all(
        r["verified"] and r["peak"] >= 2 and len(r["ms"]) == 10 for r in rows
    ):
        raise SystemExit("Incomplete or unverified trial")
    print(data["environment"])
    for name in ("read", "full", "duplicate", "approval", "opposite", "rollback"):
        group = [r for r in rows if r["scenario"] == name]
        if sorted(r["round"] for r in group) != list(range(1, 21)):
            raise SystemExit("Missing or duplicate trial")
        pairs = [(s, t) for r in group for s, t in zip(r["status"], r["ms"], strict=True)]
        times = [t for _, t in pairs]
        ok = [t for s, t in pairs if s < 300]
        print(
            name,
            dict(Counter(s for s, _ in pairs)),
            min(r["peak"] for r in group),
            "all",
            percentile(times, 0.5),
            percentile(times, 0.95),
            "2xx",
            len(ok),
            percentile(ok, 0.5) if ok else "-",
            percentile(ok, 0.95) if ok else "-",
        )
        for key in ("lock", "reserve", "other"):
            count = sum(r["statements"].get(key, 0) for r in group)
            if count:
                print(key, count, round(sum(r["sql_ms"].get(key, 0) for r in group) / count, 3))
    print(
        "SQLSTATE",
        Counter(
            {
                state: sum(r["sqlstates"].get(state, 0) for r in rows)
                for state in {k for r in rows for k in r["sqlstates"]}
            }
        ),
    )


if __name__ == "__main__":
    main()
