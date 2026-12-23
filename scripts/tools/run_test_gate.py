"""Run the test suite against the known-failure baseline.

This is CI's blocking step. It deselects every test listed in
``tests/known-failures.txt`` and fails the build if anything else fails, so a
regression is caught anywhere in the suite - including inside a file that is
already on the baseline. A file-level split could not do that: a *new* 31st
failure in test_workflows.py would slip straight through it.

Two modes:

    python scripts/tools/run_test_gate.py
        Everything except the baseline. Exit code is pytest's. This is the gate.

    python scripts/tools/run_test_gate.py --only-baseline
        Only the baseline tests, so you can see which ones still fail. Anything
        that passes here is stale and should be deleted from the baseline file.

Any extra arguments are passed through to pytest:

    python scripts/tools/run_test_gate.py tests/test_owner_fund_share.py -k copy

Works identically on Windows and POSIX, so CI and local runs cannot drift.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BASELINE = REPO / "tests" / "known-failures.txt"


def load_baseline() -> list[str]:
    """Read nodeids from the baseline, ignoring comments and blank lines."""
    if not BASELINE.exists():
        return []
    nodeids: list[str] = []
    for raw in BASELINE.read_text(encoding="utf-8").splitlines():
        entry = raw.split("#", 1)[0].strip()
        if entry:
            nodeids.append(entry)
    return nodeids


def main() -> int:
    argv = sys.argv[1:]
    only_baseline = "--only-baseline" in argv
    if only_baseline:
        argv.remove("--only-baseline")

    nodeids = load_baseline()

    if not nodeids:
        print("run_test_gate: baseline is empty - running the whole suite.")

    if only_baseline:
        if not nodeids:
            print("run_test_gate: nothing to report, baseline is empty.")
            return 0
        cmd = [sys.executable, "-m", "pytest", "-q", *nodeids, *argv]
        print(f"Baseline health: {len(nodeids)} known failures, expected to fail.\n")
    else:
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            *(f"--deselect={nodeid}" for nodeid in nodeids),
            *argv,
        ]
        print(
            f"Test gate: {len(nodeids)} known failures deselected "
            f"(tests/known-failures.txt); everything else must pass."
        )

    return subprocess.call(cmd, cwd=REPO)


if __name__ == "__main__":
    raise SystemExit(main())
