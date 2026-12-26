"""Reduce local pytest JUnit to public counts. Never include messages, IDs or captured streams."""

import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path("reports")
REQUIRED = {
    "host": 93,
    "integration": 163,
    "policy": 44,
    "sensitivity": 3,
    "inventory": 1,
    "excluded": 29,
    "races": 6,
}
TRACE = {
    "AUTH-01/02": "test_tokens, test_access (binding, revocation and active user)",
    "AUTHZ-01/02, NFR-01": "test_inventory_and_headers, test_unregistered, test_matrix in test_matrix.py",
    "TXN-01": "test_money, test_inputs, test_wire_contract",
    "TXN-02/03/04, NFR-02": "test_concurrent_transfers, test_competing, test_offsetting_wrong_amount",
    "TXN-05/06": "test_success_and_replay, test_lifecycle, test_competing_distinct_loans",
    "AUDIT-01, ERR-01, NFR-04/08": "test_audit_rollback, test_internal_errors, test_redacted_exception_and_log",
    "NFR-07": "test_bounds_and_validation, test_lock_timeout, test_concurrent_quota",
    "TEST-01/02, NFR-05": "test_matrix, test_sensitivity, JUnit gate",
}


def main() -> None:
    results: dict[str, Counter[str]] = {k: Counter() for k in REQUIRED}
    seen: set[tuple[str, str]] = set()
    functions: Counter[str] = Counter()
    valid = True
    for suite in ("host", "integration"):
        for case in ET.parse(ROOT / f"{suite}.xml").iter("testcase"):  # noqa: S314 - locally generated pytest output only
            module = case.attrib["classname"]
            name = case.attrib["name"]
            functions[module + "." + name.partition("[")[0]] += 1
            if (module, name) in seen:
                valid = False
            seen.add((module, name))
            state = next(
                (
                    label
                    for tag, label in (
                        ("error", "errors"),
                        ("failure", "failed"),
                        ("skipped", "skipped"),
                    )
                    if case.find(tag) is not None
                ),
                "passed",
            )
            results[suite][state] += 1
            group = {
                "test_sensitivity": "sensitivity",
                "test_inventory_and_headers": "inventory",
                "test_unregistered": "excluded",
                "test_concurrent_transfers": "races",
                "test_competing": "races",
            }.get(name.partition("[")[0])
            if module == "tests.integration.test_matrix" and name.startswith("test_matrix["):
                group = "policy"
            if group:
                results[group][state] += 1
    required_functions = json.loads(Path("tests/required.json").read_text(encoding="utf8"))
    valid = valid and dict(functions) == required_functions
    lines = [
        "# Sentinel verification",
        "",
        "Host and integration are disjoint. The other rows are subsets. Races count parameterized cases, each running 20 rounds. Local synthetic results only.",
        "",
        "| Suite | Required | Passed | Failed | Skipped | Errors |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    counts = {}
    for group, required in REQUIRED.items():
        row = {s: results[group][s] for s in ("passed", "failed", "skipped", "errors")}
        valid = valid and row["passed"] == required and sum(row.values()) == required
        counts[group] = {"required": required, **row}
        lines.append(f"| {group} | {required} | " + " | ".join(map(str, row.values())) + " |")
    lines.extend(
        [
            "",
            "## Requirement coverage",
            "",
            *(f"- **{key}** via {value}" for key, value in TRACE.items()),
            "",
            f"Gate passed = {valid}",
            "",
        ]
    )
    (ROOT / "security.md").write_text("\n".join(lines), encoding="utf8")
    (ROOT / "security.json").write_text(
        json.dumps({"passed": valid, "counts": counts, "trace": TRACE}, indent=2) + "\n",
        encoding="utf8",
    )
    if not valid:
        raise SystemExit("Required verification missing, duplicated or unsuccessful")


if __name__ == "__main__":
    main()
