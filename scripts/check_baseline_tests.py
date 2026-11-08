"""Run the original test files from before the policy-engine work against today's code.

Acceptance criterion 2 ("all 112 existing tests pass"). The test files are taken verbatim from the
baseline commit, put in a temporary package next to today's tests (with today's conftest, which
seeds the rule store), run, and removed. Nothing is committed or left behind.

    python scripts/check_baseline_tests.py            (from the repository root, any OS)

Expected today: 108 passed, 4 failed (3 in test_engine assert the old 2-week answer
for unknown guests/money/alcohol, changed deliberately on 2026-11-08). The failure is
test_api.py::test_existing_data_picks_up_new_sources_without_losing_events, which looks up
`policy_rules` by rule ID; since Phase 6 that table holds one row per rule *version* (integer key),
so the old lookup returns nothing. The behaviour it protects (old databases keep their events and
pick up new sources) is tested by today's rewritten version of the same test.
"""

import shutil
import subprocess
import sys
from pathlib import Path

BASELINE = "230f946"
ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TARGET = BACKEND / "app" / "tests_baseline_tmp"
FILES = [
    "test_api", "test_assistant", "test_calendar", "test_documents", "test_engine",
    "test_provider", "test_retention", "test_security_audit",
]  # fmt: skip


def python() -> str:
    for venv in (".venv-win/Scripts/python.exe", ".venv/bin/python"):
        if (BACKEND / venv).exists():
            return str(BACKEND / venv)
    return sys.executable


def main() -> int:
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir()
    try:
        (TARGET / "__init__.py").write_text("")
        shutil.copy(BACKEND / "app" / "tests" / "conftest.py", TARGET / "conftest.py")
        for name in FILES:
            source = subprocess.run(
                ["git", "show", f"{BASELINE}:backend/app/tests/{name}.py"],
                cwd=ROOT, capture_output=True, check=True,
            ).stdout  # fmt: skip
            (TARGET / f"{name}.py").write_bytes(source)
        return subprocess.run(
            [python(), "-m", "pytest", str(TARGET.relative_to(BACKEND)), "-q",
             "-p", "no:cacheprovider"],
            cwd=BACKEND,
            check=False,  # report pytest's own exit code
        ).returncode  # fmt: skip
    finally:
        shutil.rmtree(TARGET, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
