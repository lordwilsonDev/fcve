from __future__ import annotations

import tempfile
from pathlib import Path
import unittest

from issue85_intake_gate import CROSS_VERSION_STAGES, REQUIRED_STAGES, inspect_run


class IntakeGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.tmp.name)
        for stage in REQUIRED_STAGES:
            (self.run_dir / f"{stage}.exit").write_text("0\n")
            (self.run_dir / f"{stage}.log").write_text("stage output\n")
            (self.run_dir / f"{stage}.seconds").write_text("1.0\n")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_all_successful_stages_pass(self) -> None:
        self.assertEqual(inspect_run(self.run_dir)["result"], "PASS")

    def test_claim_sigterm_fails_closed(self) -> None:
        (self.run_dir / "claim.exit").write_text("SIGTERM\n")
        result = inspect_run(self.run_dir)
        self.assertEqual(result["result"], "FAIL")
        self.assertFalse(next(x for x in result["stages"] if x["stage"] == "claim")["passed"])

    def test_f1_timeout_fails_closed(self) -> None:
        (self.run_dir / "f1.exit").write_text("timeout\n")
        self.assertEqual(inspect_run(self.run_dir)["result"], "FAIL")

    def test_missing_status_fails_closed(self) -> None:
        (self.run_dir / "claim.exit").unlink()
        self.assertEqual(inspect_run(self.run_dir)["result"], "FAIL")

    def test_missing_log_fails_closed(self) -> None:
        (self.run_dir / "f1.log").unlink()
        self.assertEqual(inspect_run(self.run_dir)["result"], "FAIL")

    def test_empty_log_fails_closed(self) -> None:
        (self.run_dir / "f1.log").write_text("")
        self.assertEqual(inspect_run(self.run_dir)["result"], "FAIL")

    def test_invalid_duration_fails_closed(self) -> None:
        (self.run_dir / "canonical.seconds").write_text("nan\n")
        self.assertEqual(inspect_run(self.run_dir)["result"], "FAIL")

    def test_stage_subset_allows_incremental_gates(self) -> None:
        (self.run_dir / "f1.exit").write_text("SIGTERM\n")
        result = inspect_run(self.run_dir, ("claim",))
        self.assertEqual(result["result"], "PASS")
        self.assertEqual(result["required_stages"], ["claim"])

    def test_unknown_stage_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            inspect_run(self.run_dir, ("claim", "not-a-stage"))

    def _write_cross_version_stages(self) -> None:
        for stage in CROSS_VERSION_STAGES:
            (self.run_dir / f"{stage}.exit").write_text("0\n")
            (self.run_dir / f"{stage}.log").write_text("stage output\n")
            (self.run_dir / f"{stage}.seconds").write_text("1.0\n")

    def test_cross_version_stages_pass(self) -> None:
        self._write_cross_version_stages()
        result = inspect_run(self.run_dir, CROSS_VERSION_STAGES)
        self.assertEqual(result["result"], "PASS", result["stages"])

    def test_cross_version_build_failure_fails_closed(self) -> None:
        self._write_cross_version_stages()
        (self.run_dir / "lean436-build-baseline.exit").write_text("1\n")
        result = inspect_run(self.run_dir, CROSS_VERSION_STAGES)
        self.assertEqual(result["result"], "FAIL")
        failed = next(x for x in result["stages"] if x["stage"] == "lean436-build-baseline")
        self.assertFalse(failed["passed"])

    def test_cross_version_stage_killed_by_timeout_fails_closed(self) -> None:
        self._write_cross_version_stages()
        (self.run_dir / "lean436-build-baseline.exit").write_text("124\n")
        self.assertEqual(inspect_run(self.run_dir, ("lean436-build-baseline",))["result"], "FAIL")


if __name__ == "__main__":
    unittest.main()
