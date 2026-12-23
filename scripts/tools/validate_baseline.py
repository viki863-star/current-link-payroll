"""Every entry in tests/known-failures.txt must be a real, collectable test.

A typo there silently weakens the gate: the deselect simply does not match,
so the test runs, fails, and the build goes red for the wrong reason - or
worse, a renamed test is never gated at all.

Run:  python scripts/tools/validate_baseline.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BASELINE = REPO / "tests" / "known-failures.txt"


def load_baseline() -> list[str]:
    nodeids = []
    for raw in BASELINE.read_text(encoding="utf-8").splitlines():
        entry = raw.split("#", 1)[0].strip()
        if entry:
            nodeids.append(entry)
    return nodeids


def collected_nodeids() -> set[str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "--no-header"],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    # `--collect-only -q` prints one nodeid per line, then a blank line and a
    # count line like "193 tests collected".
    nodeids = set()
    for line in proc.stdout.splitlines():
        line = line.strip()
        if "::" in line and not line.startswith(("=", "E ")):
            nodeids.add(line)
    return nodeids


def main() -> int:
    baseline = load_baseline()
    collected = collected_nodeids()

    print(f"  baseline entries : {len(baseline)}")
    print(f"  tests collected  : {len(collected)}")

    stale = [n for n in baseline if n not in collected]
    if stale:
        print(f"\n  {len(stale)} stale entr(ies) - not collected, so never gated:")
        for n in stale:
            print(f"    {n}")
        return 1

    # Duplicates would mean the deselect list is longer than it looks.
    dupes = {n for n in baseline if baseline.count(n) > 1}
    if dupes:
        print(f"\n  {len(dupes)} duplicated entr(ies):")
        for n in sorted(dupes):
            print(f"    {n}")
        return 1

    print("\n  OK - every baseline entry matches a real test.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
