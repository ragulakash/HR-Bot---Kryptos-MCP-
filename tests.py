"""
Unified test runner for HR-Bot.
Allows running all test scripts located in the tests/ directory.
Usage:
    python tests.py
    python tests.py test_chunker
"""

import sys
import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
TESTS_DIR = PROJECT_ROOT / "tests"

# Ensure PROJECT_ROOT is on sys.path
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def run_test_file(test_file: Path) -> bool:
    print(f"\n{'=' * 70}")
    print(f"RUNNING: {test_file.name}")
    print(f"{'=' * 70}")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    result = subprocess.run(
        [sys.executable, str(test_file)],
        cwd=str(PROJECT_ROOT),
        env=env
    )
    return result.returncode == 0


def main():
    test_files = sorted(TESTS_DIR.glob("test_*.py"))
    
    if len(sys.argv) > 1:
        target = sys.argv[1]
        if not target.endswith(".py"):
            target += ".py"
        target_path = TESTS_DIR / target
        if not target_path.exists():
            print(f"Error: Test file not found: {target_path}")
            sys.exit(1)
        success = run_test_file(target_path)
        sys.exit(0 if success else 1)

    print(f"Found {len(test_files)} test files in {TESTS_DIR}:")
    for tf in test_files:
        print(f"  - {tf.name}")

    failed = []
    passed = []

    for tf in test_files:
        success = run_test_file(tf)
        if success:
            passed.append(tf.name)
        else:
            failed.append(tf.name)

    print(f"\n{'=' * 70}")
    print("TEST SUMMARY")
    print(f"{'=' * 70}")
    print(f"Passed: {len(passed)}/{len(test_files)}")
    if failed:
        print(f"Failed: {len(failed)} ({', '.join(failed)})")
        sys.exit(1)
    else:
        print("All tests completed successfully!")
        sys.exit(0)


if __name__ == "__main__":
    main()

