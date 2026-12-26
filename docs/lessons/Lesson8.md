# Lesson 8 · Measuring contention without hiding errors

## 1. Learning Objectives

Design a reproducible burst, separate response latency from correctness, and interpret a profile without confusing correlation with causality. The [experiment record](../benchmark.md) includes all commands, configuration and results.

## 2. Problem Statement

Suppose a system returns ten quick responses to ten simultaneous requests for the entire account balance. If all ten spend the balance it is fast and incorrect. If nine requests fail at the connection pool the balance may look correct but availability failed. We need evidence for concurrency, exact outcomes, accounting and time in the same experiment.

## 3. Computer Science Fundamentals

Concurrency means overlapping lifetimes. Parallelism requires simultaneous execution. A thread waiting for a socket can overlap another thread even on one CPU. A barrier temporarily blocks participants until the whole group arrives. It aligns client starts but says nothing about what reached the server.

Latency is elapsed time for one operation. Throughput counts completions per unit time. A burst with a fixed number of clients is a closed workload. It does not model an open arrival stream during overload. A monotonic counter avoids wall-clock adjustments. For N sorted samples the nearest-rank p95 selects position ceil(0.95N) using one-based numbering. Twenty successes give rank 19. Two hundred give rank 190. Pooled percentiles cannot generally be recovered by averaging trial percentiles.

## 4. System Design and Architecture

```mermaid
flowchart LR
    Reset --> Barrier --> Clients[Ten HTTP clients]
    Clients --> Worker[One Uvicorn worker]
    Worker --> Pool[Five connections]
    Pool --> DB[(PostgreSQL)]
    Pool --> Meter[Checkout and SQL events]
    DB --> Verifier --> Evidence
    Meter --> Evidence
```

The owner resets disposable financial state. Only HTTP handlers use the instrumented runtime engine in the timed interval. The independent reader checks effects after all responses arrive. This keeps the verifier outside the timing and overlap measurements.

## 5. Architectural Decisions and Trade-offs

The existing pytest server avoids a second application implementation. Separate machines would isolate CPU interference but introduce uncontrolled network costs. Disposable tmpfs makes resets inexpensive but cannot represent durable disk latency. Reusing login sessions isolates transaction work. A login study would need an independent workload respecting quota windows. A barrier plus passive checkout observation avoids an artificial row lock in timed samples. The correctness suite deliberately forces contention separately.

## 6. Codebase Walkthrough

compose.benchmark.yaml selects tests/integration/benchmark.py explicitly. test_benchmark obtains server and engines from conftest.py. A settings query records the database and isolation. checkout increases active and peak, checkin decrements active. A short lock protects counters only. start and end timestamp cursor execution using the statement context. error groups driver SQLSTATEs without storing SQL or values.

For a full-balance round financial_lab.py reset restores 10,000 Alice cents and 5,000 Bob cents. Each constructed request spends 100 USD using its own key. timed waits at the barrier and surrounds only client.send with a monotonic timer. A transport exception maps to a failing status sentinel. Pool.map preserves association between responses and their durations.

```python
assert peak >= 2 and active == 0
```

One transfer commits and nine must return INSUFFICIENT_FUNDS. test_transfers.py check requires Alice zero, Bob 15,000, unchanged treasury, one movement, two entries, one intent and matching success audit. It compares returned and persisted movement IDs. test_loans.py state covers the approval variant. Before verification a provisional row is written. Only a successful round flips verified. scripts/summarize_benchmark.py main checks completeness, partitions by scenario and reports all-response and successful subsets.

```python
return sorted(values)[ceil(len(values) * fraction) - 1]
```

This percentile function takes milliseconds and a quantile. Its caller skips the success calculation for an all-failure workload.

## 7. Internals and Under-the-Hood Behavior

The kernel schedules client and server threads and moves bytes through loopback sockets. Each handler authenticates using a connection, releases it and later obtains a transaction connection. The pool can queue callers. PostgreSQL can then queue transactions on row or unique-index conflicts. These waits contribute to end-to-end latency. Cursor events time statements, while checkout peaks measure simultaneous leases. Commit-time constraints run outside the statement timing bucket. Concurrent durations overlap, so summing them cannot recover wall time.

## 8. Security Analysis

Unauthenticated shortcuts, disabling audit or dropping constraints would measure a different product. The owner-only late_failure trigger runs solely on sentinel_test and deliberately rejects audit at commit. No HTTP fault switch exists. Evidence contains numeric timing and status arrays plus environment metadata, excluding headers, credentials, SQL values and loan IDs. Resource saturation and crash persistence require distinct studies.

## 9. Testing and Debugging

All 120 trials reached five simultaneous runtime leases. Each of six scenarios issued 200 requests. Of 1,200 responses, 640 succeeded, 360 were expected conflicts and 200 were injected 500 responses with SQLSTATE 23514. Independent checks passed in every trial. No transient SQLSTATE was seen. Read p95 was 164.700 ms. Opposite-direction p95 was 342.306 ms. Mean locking SQL time was 57.773 ms in that workload. To diagnose a slow run separate the successful subset, statement groups and error distribution. Reproduce before changing the pool. A missing round must invalidate the summary even if earlier samples look excellent.

## 10. Interview Preparation

### Fundamentals

1. **What is a trial?** A controlled repeat starting with a known financial fixture and ending with verification. **Follow-up — Are trials fully independent statistically?** Shared caches and scheduler state can correlate them.

2. **Why a barrier?** It lets all client threads prepare before release to reduce startup skew. **Follow-up — Does it prove overlap?** Server-side observations are still necessary.

3. **What is latency?** Elapsed time from the chosen start until completion of one operation. **Follow-up — Which endpoint of timing matters?** Body receipt includes response transfer.

4. **Why a monotonic timer?** Elapsed durations must survive changes to calendar time. **Follow-up — Does nanosecond output imply nanosecond accuracy?** No, scheduling and clock resolution still matter.

5. **How is p95 computed?** Sort observations and choose the ceiling of 95 percent of the count as a one-based position. **Follow-up — For 20 values?** The nineteenth.

6. **Why separate successful samples?** Fast conflicts could make an aggregate hide slow commits. **Follow-up — Are replays successful?** Yes, but report them separately from new effects.

7. **What is a connection pool?** A bounded set of reusable database connections with checkout and return. **Follow-up — What if all are busy?** Requests may wait or time out.

8. **What is contention?** Concurrent operations compete for an exclusive or scarce resource. **Follow-up — How might it appear?** Locking statements can take longer even with identical SQL.

9. **Why is reconciliation necessary?** Correct HTTP counts can coexist with incorrect ledger writes. **Follow-up — What does the checker recompute?** Opening balances plus signed deltas and movement pairing.

10. **What is profiling?** Breaking time into measured components to generate bottleneck hypotheses. **Follow-up — Why avoid summing concurrent times?** Overlapping intervals would be counted several times.

### Sentinel implementation

11. **How does Sentinel establish overlap?** Engine events count simultaneous leases held by request handlers, and each handler uses one at a time. **Follow-up — How high was the peak?** Five in every trial.

12. **What differs between full and duplicate?** Full uses different keys spending all funds. Duplicate reuses a single key for ten dollars. **Follow-up — Why different responses?** Only duplicates can replay an existing result.

13. **Why use five transfers each way?** They compete on identical rows in reverse business directions and should restore balances. **Follow-up — Can a no-op pass?** Movement and journal counts prevent it.

14. **How is rollback injected?** A disposable deferred audit constraint raises after ordinary writes. **Follow-up — Which SQLSTATE is expected?** 23514, with no surviving financial effect.

15. **Which metadata is captured?** Database version, isolation, timeout settings, kernel, worker and pool configuration contextualize results. **Follow-up — What stays out?** Request contents and credentials.

### Engineering scenarios

16. **All clients return 201 for a duplicate. Is that enough?** No. Confirm one movement and nine replay headers with matching IDs. **Follow-up — What else?** Exactly one attributable payment audit.

17. **Only one worker reaches PostgreSQL. Is that a qualifying race?** No. The trial fails if peak leases stay below two. **Follow-up — What might cause it?** Pool configuration or serialized clients.

18. **The p95 rises but average SQL is stable. What next?** Measure checkout waits, worker scheduling and commit separately because they sit outside statement timing. **Follow-up — Should you disable auditing?** That changes the workload and correctness requirements.

19. **A lock timeout occurs. How is it classified?** Record its SQLSTATE separately even if the bounded retry later succeeds. **Follow-up — Does this benchmark silently ignore it?** Unexpected driver errors invalidate the trial.

20. **How would you test the contention hypothesis?** Compare otherwise identical trials using disjoint accounts and fixed resources. **Follow-up — What controls remain?** Same authentication, posting checks, journaling and reconciliation.

## 11. Hands-on Exercises

1. Recalculate rank 190 for reads from docs/benchmark.json.
2. Compare the 20 winning full-balance samples with all 200 responses.
3. Design a separate pool-size experiment and state which independent variables must stay fixed.

## 12. Revision Notes

Remember the sample unit, clock boundary and denominator. Separate expected conflicts from outages. Preserve failed rows and verify actual overlap. In interviews qualify every latency by workload, client count and environment. A percentile is an observation, never a universal service guarantee.

## 13. Further Reading

- [Python monotonic performance counter](https://docs.python.org/3.12/library/time.html#time.perf_counter_ns)
- [SQLAlchemy pool events](https://docs.sqlalchemy.org/en/20/core/events.html#pool-events)
- [PostgreSQL monitoring](https://www.postgresql.org/docs/16/monitoring-stats.html)
