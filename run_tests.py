"""
Single entrypoint that discovers and runs all scenario tests, captures
pass/fail per test with detailed error messages, and writes:
  - logs/test_run.log    (human-readable, per-test log lines)
  - reports/summary.json (machine-readable summary)
  - reports/summary.txt  (printable summary)
"""
from __future__ import annotations

import json
import sys
import time
import traceback
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from tests.support import log  # noqa: E402


class RecordingResult(unittest.TextTestResult):
    """Captures per-test outcome with full traceback."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records: list[dict] = []
        self._t0: float = 0.0

    def startTest(self, test):
        self._t0 = time.perf_counter()
        super().startTest(test)

    def _record(self, test, outcome, detail=""):
        self.records.append({
            "test": test.id(),
            "outcome": outcome,
            "duration_s": round(time.perf_counter() - self._t0, 4),
            "detail": detail,
        })

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record(test, "failed", "".join(traceback.format_exception(*err)))

    def addError(self, test, err):
        super().addError(test, err)
        self._record(test, "error", "".join(traceback.format_exception(*err)))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, "skipped", reason)


def main() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(ROOT / "tests"), pattern="test_scenario_*.py")

    log.info("=" * 72)
    log.info("Starting test run: Bedrock x Jira x FastAPI x Vue 3")
    log.info("=" * 72)

    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2,
                                     resultclass=RecordingResult)
    result: RecordingResult = runner.run(suite)  # type: ignore[assignment]

    # Build summary
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for r in result.records:
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1

    summary = {
        "total": len(result.records),
        "passed": counts["passed"],
        "failed": counts["failed"],
        "errors": counts["error"],
        "skipped": counts["skipped"],
        "results": result.records,
    }

    reports_dir = ROOT / "reports"
    reports_dir.mkdir(exist_ok=True)
    (reports_dir / "summary.json").write_text(json.dumps(summary, indent=2))

    lines = ["Test Summary", "=" * 60]
    lines.append(f"Total: {summary['total']}  "
                 f"Passed: {summary['passed']}  "
                 f"Failed: {summary['failed']}  "
                 f"Errors: {summary['errors']}  "
                 f"Skipped: {summary['skipped']}")
    lines.append("-" * 60)
    for r in result.records:
        marker = {"passed": "PASS", "failed": "FAIL",
                  "error": "ERR ", "skipped": "SKIP"}[r["outcome"]]
        lines.append(f"{marker}  {r['duration_s']:>7.4f}s  {r['test']}")
        if r["outcome"] in ("failed", "error"):
            for ln in r["detail"].rstrip().splitlines():
                lines.append(f"        {ln}")
    (reports_dir / "summary.txt").write_text("\n".join(lines) + "\n")

    log.info("=" * 72)
    log.info("Run finished: %d/%d passed (failed=%d, errors=%d, skipped=%d)",
             summary["passed"], summary["total"],
             summary["failed"], summary["errors"], summary["skipped"])
    log.info("Wrote reports/summary.json and reports/summary.txt")
    log.info("=" * 72)

    return 0 if summary["failed"] == 0 and summary["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
