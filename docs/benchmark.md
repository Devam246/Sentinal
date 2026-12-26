# Local PostgreSQL evaluation

[Raw sanitized observations](benchmark.json) · [Harness](../tests/integration/benchmark.py) · [Analysis](../scripts/summarize_benchmark.py)

Run after the [local setup](../README.md) from the repository root. The override replaces only the disposable integration command. Stop on a nonzero exit.

```powershell
New-Item -ItemType Directory -Force reports
$dc = @('--env-file','.env','--env-file','.env.db','-f','compose.yaml','-f','compose.db.yaml','-f','compose.benchmark.yaml','--profile','integration')
docker compose @dc up --build --force-recreate --abort-on-container-exit --exit-code-from integration --attach integration integration pgtest
docker compose @dc cp integration:/tmp/benchmark.json reports/benchmark.json
uv run --locked python scripts/summarize_benchmark.py
```

## Experiment

One Uvicorn worker on loopback in the test container. Python 3.12.16, PostgreSQL 16.16 in a separate container on tmpfs, Read Committed, one-second lock and three-second statement timeouts. SQLAlchemy pool five, zero overflow. Docker engine reported 16 CPUs and 8,180,625,408 bytes, x86_64 WSL2 kernel 6.18.33.1. Resources shared with other processes. No production storage or WAN simulation.

Each row below pools 20 fresh financial trials of ten synchronized clients. Test fixture resets balances, financial rows and account eligibility. Login sessions, caches, sequence counters and the connection pool persist. UUIDs vary. Requests are built before the barrier. perf_counter_ns surrounds client.send through body receipt. Setup, hashing, verification and report writes are outside. First measured request included. Percentiles use nearest rank in milliseconds. Every trial reached five concurrent runtime checkouts while only the ten HTTP requests were active. Each handler holds at most one connection at once. This demonstrates overlapping server work. The separate regression suite deliberately observes lock waiters. No lock gate delays benchmark requests.

| Workload | HTTP results | All p50 / p95 ms | 2xx p50 / p95 ms |
|---|---|---:|---:|
| Account read | 200 OK × 200 | 125.244 / 164.700 | 125.244 / 164.700 |
| Spend all, distinct keys | 20 created, 180 insufficient funds | 187.386 / 244.689 | 131.260 / 168.563 |
| Same key | 20 created effects, 180 replays, all 201 | 181.088 / 309.715 | 181.088 / 309.715 |
| Same pending loan | 20 approved, 180 terminal conflicts | 159.341 / 216.680 | 122.212 / 186.458 |
| Five transfers each direction | 200 created | 239.843 / 342.306 | 239.843 / 342.306 |
| Deferred audit failure | 200 intentional 500s | 236.435 / 369.711 | — |

120/120 trials, 1,200 calls. All expected 360 conflicts and 200 injected SQLSTATE 23514 errors observed. No unexpected responses, transport failures, retryable SQLSTATEs or invariant failures observed. The harness records SQLAlchemy error events, not a generic retry counter. Current retries require one of those transient states. Failures stop the run with an unverified row when recorded. The isolated pytest target passed in 35.78 s including setup. Successful read and transfer p95 met the local 250/500 ms goals in this run. Replay receipts are included separately from unique-payment scenarios.

After each burst an independent verifier checked opening plus journal deltas, paired legs, account totals, movement identities, intents and audit correspondence. The loan path also verified the approving actor and treasury source. Rollback trials required unchanged balances and zero financial records. No crash-recovery guarantee follows from an injected constraint failure.

## Profile and implications

Mean observed FOR UPDATE execution was 57.773 ms for opposite directions (200 statements) versus 23.618 ms for full balance (200). Duplicate-intent reservation averaged 25.581 ms versus 9.946 ms for opposite directions. These client-side SQL timings include waits, transport and scheduling. They exclude commit and failed statement durations. They suggest contention on shared accounts and unique keys. They do not isolate CPU cost or add up to elapsed wall time.

Next experiments could compare disjoint account pairs, measure checkout delay separately, and measure batching post-lock writes without moving success audit outside the transaction. Increasing the pool alone could add waiters. Preserve ordering, constraints and reconciliation. Fixed scenario order, shared host load, small successful subsets and tmpfs limit generalization. No production throughput claim.
