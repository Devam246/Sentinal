# Lesson 9 · A release gate that demands evidence

## 1. Learning Objectives

Rebuild a candidate from declared inputs, explain what a workflow can authorize, trace a failed check and distinguish local evidence from an observed hosted run. Use [CONTRIBUTING.md](../../CONTRIBUTING.md) as the command reference.

## 2. Problem Statement

A developer's workstation can pass because of a previously migrated database, cached modules or a locally generated key. A new checkout lacks those assumptions. A pipeline must install compatible dependencies, exercise fresh data and fail if required tests disappear. It must also avoid turning diagnostic artifacts into a secondary store of passwords or tokens.

## 3. Computer Science Fundamentals

A process returns an exit status to its parent. Zero usually denotes success. A pipeline is a dependency graph of such operations. If a later command masks an earlier exit, the graph can incorrectly mark a build green. An immutable revision identifies source content while a mutable release tag can move. A lockfile records resolved package choices and distribution hashes. A digest identifies an image. Each pin covers one input. Runner images and current advisory feeds can still change.

Least privilege limits a process to the authority needed for its task. A pull request can change executed code. A verification job should have no deployment secrets and no write grant. Secret masking alone cannot safely publish arbitrary subprocess output.

## 4. System Design and Architecture

```mermaid
flowchart TD
    Checkout --> Lock --> Static --> Advisory --> Host
    Host --> Fixtures --> PostgreSQL --> Gate
    Host --> Gate
    Gate --> Summary --> Artifact
```

.github/workflows/foundation.yml uses push and pull_request. A single Ubuntu job runs sequentially. Host tests and a separate tools container create independent JUnit files. A temporary PostgreSQL service has no host port. The report builder sees local evidence and emits only counts and fixed trace labels. There is no deployment path.

## 5. Architectural Decisions and Trade-offs

Reusing Compose keeps local migrations, grants and race fixtures aligned with hosted execution. A separate Actions service definition could simplify some jobs but risks two database initialization paths. One job trades parallelism for simple evidence handling. A 20-minute bound prevents indefinite execution. A live runtime advisory query adds a network dependency. Fail closed on missing results and diagnose availability separately. The benchmark remains a separate experiment because shared runner latency is not a stable release threshold.

## 6. Codebase Walkthrough

Follow a pull request. The workflow grants contents read, checks out without persisting credentials and installs the pinned uv tool. The first commands include

```sh
uv sync --locked
uv pip check
uv run --locked ruff format --check .
```

Sync rejects lock drift. pip check validates installed dependency compatibility. Ruff lint, mypy and Alembic head discovery follow. uv audit --locked --no-dev checks runtime packages. pytest writes reports/host.xml. scripts/init_env.py and init_db_env.py use exclusive creation. init_auth_env.py generates separate signing and synthetic login material without printing it.

compose.db.yaml selects the tools stage of Dockerfile. tests/integration/conftest.py engines requires sentinel_test, provisions roles, migrates up, down and up again and seeds twice. The service command treats warnings as errors. Compose forwards the integration exit code. The stopped container retains /tmp/integration.xml until recreation. The workflow copies that file before generating a summary.

scripts/evidence.py main uses Counter to group the two streams. The reviewed tests/required.json maps qualified functions to case counts. The actual gate includes

```python
valid = valid and dict(functions) == required_functions
```

A missing function therefore fails even if a different function gains a case. The script also checks duplicates, expected totals and failed, skipped and errored cases. A failing result exits before artifact upload. Only reports/security.md and reports/security.json enter the seven-day artifact. See [pinned workflow](../../.github/workflows/foundation.yml).

## 7. Internals and Under-the-Hood Behavior

Docker builds layers from a restricted context. The tools target copies tests and migrations. The final runtime stage starts from the base without those files. Health polling delays pytest until PostgreSQL accepts connections. The fixture separately verifies schema readiness. Docker Compose can stop dependent containers after a process exits. Selecting integration as the exit-code source preserves pytest's outcome. Captured integration logs stay on the ephemeral runner. Each run starts with new test credentials. The temporary database uses memory-backed storage.

## 8. Security Analysis

A commit pin limits silent upstream tag changes. It does not establish that the pinned code is harmless. Release checks queried the official tag and commit verification metadata for [checkout](https://github.com/actions/checkout/commit/3d3c42e5aac5ba805825da76410c181273ba90b1), [setup-uv](https://github.com/astral-sh/setup-uv/commit/36300bab3f61b84e19f32b6bd26b7897f3c7e951) and [upload-artifact](https://github.com/actions/upload-artifact/commit/cf430e030ddbb5b0abf93d22962f4752f3646cd9). Review workflow changes as executable code. Do not grant secrets to unreviewed contributions. Count manifests cannot detect a test whose assertions were silently removed. Human review remains necessary.

## 9. Testing and Debugging

The clean candidate used a fresh virtual environment, generated synthetic credentials and isolated Compose project. Locked installation selected 43 packages locally. Host pytest passed 93 cases. The runtime audit covered 26 packages without known matches. See [status](../../DEVELOPMENT_STATUS.md) for final container evidence. The XML checks reject missing policy and skipped control tests. When diagnosing a failure, identify the first failing command. A missing Docker report after a failed service is a symptom. Reproduce locally and inspect private logs. Do not publish raw XML. Neither local command success nor successful YAML parsing establishes a GitHub runner result.

## 10. Interview Preparation

### Fundamentals

1. **What is continuous integration?** Frequent changes are integrated with automated verification of shared behavior. **Follow-up — Does it imply deployment?** No. Release is a separate authority.

2. **What does a lockfile add?** It records a resolved dependency graph so installs can reproduce package choices. **Follow-up — Does it fix platform differences?** Platform markers can still select different distributions.

3. **What is an exit code?** A process communicates completion status through an integer to its parent. **Follow-up — Why propagate it?** A later successful command could hide the original failure.

4. **Why pin an action?** A full revision specifies reviewed source despite tag movement. **Follow-up — What still needs review?** Its behavior, external downloads and future updates.

5. **What is a secret boundary?** It defines which processes can read sensitive values. **Follow-up — Why generate lab credentials?** The test needs working values without production access.

6. **What does read-only repository access allow?** The job can retrieve code without needing to push or change settings. **Follow-up — Why disable credential persistence?** Later commands have no need for stored checkout credentials.

7. **What is a migration?** A versioned transformation from one schema state to another. **Follow-up — Why test backward steps?** Disposable downgrade reveals missing cleanup and ordering defects.

8. **Why separate test and runtime images?** They require different dependencies and permissions. Separation reduces runtime surface. **Follow-up — What controls inclusion?** Dockerfile stages and the build context.

9. **Why classify a skip as blocking?** A required property went unobserved. There is no evidence of success. **Follow-up — What if the suite otherwise passes?** The independent report gate rejects it.

10. **What does an advisory feed establish?** It compares package versions to recorded issues at query time. **Follow-up — What remains unknown?** Unreported issues and application-specific misuse.

### Sentinel implementation

11. **Why does Sentinel select integration's exit code?** That container runs pytest while PostgreSQL is a supporting service. **Follow-up — What if PostgreSQL fails first?** The job must fail or lack a valid complete report.

12. **What verifies actual migrations?** The engines fixture exercises Alembic and database structure on sentinel_test. **Follow-up — Is alembic heads enough?** It only reports the revision graph.

13. **Why 93 plus 163?** Those are disjoint host and PostgreSQL suites in the reviewed candidate. **Follow-up — Should 44 be added?** No. Policy cells already belong to integration.

14. **What does tests/required.json prevent?** It checks collected multiplicity per function to catch lost tests despite matching totals. **Follow-up — Can two parameters be substituted?** Equal-count changes within one function still need review.

15. **Why keep the performance harness separate?** Runner noise can distort latency goals. Correctness races still run on every change. **Follow-up — How many repeated race cases?** Six parameterized cases each exercise twenty rounds.

### Engineering scenarios

16. **An advisory server is unreachable. Can the job pass?** The audit command must succeed before later checks. An unavailable feed means missing evidence. **Follow-up — How to resolve it?** Restore access and rerun the same locked query.

17. **The database is healthy but tests fail on missing tables. Why?** A health probe checks connectivity before schema initialization. **Follow-up — Which step should you inspect?** The migrator fixture and revision graph.

18. **One test was renamed. How should the manifest change?** Review its behavior and collected cases before updating the corresponding qualified name. **Follow-up — Why avoid automatic regeneration in CI?** It would approve accidental deletions.

19. **A raw test report contains a token. What should happen?** Keep it private and assess exposure. Revoke affected credentials if exposed. **Follow-up — What is uploaded here?** Only fixed-label summaries after a successful gate.

20. **Local checks pass. Can you claim hosted success?** No. The runner, Actions, network and artifact service have separate failure modes. **Follow-up — Which evidence is needed?** A successful hosted run tied to the reviewed revision.

## 11. Hands-on Exercises

1. Compare the tools and runtime Docker stages and list files absent from runtime.
2. Use temporary JUnit copies to replace one function name while preserving the total. Predict the gate.
3. Trace a nonzero pytest exit through Compose and explain why upload cannot run.

## 12. Revision Notes

A reproducible build fixes inputs. A release gate checks outcomes and completeness. An artifact is a retained output, potentially sensitive. Avoid stale reports, mutable pins and hidden failures. Explain precisely which steps ran locally and which require a hosted runner.

## 13. Further Reading

- [GitHub secure use reference](https://docs.github.com/en/actions/reference/security/secure-use)
- [Docker Compose up options](https://docs.docker.com/reference/cli/docker/compose/up/)
- [uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/)
