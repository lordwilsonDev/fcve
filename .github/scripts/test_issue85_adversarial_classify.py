#!/usr/bin/env python3
"""Permanent regression tests for the issue #85 adversarial classifier.

These tests create synthetic artifact directories.  They cover five failure
modes that the classifier at 84849eda did not reject:

1. zero or unexpected declaration counts
2. contradictory positive and negative diagnostics
3. missing required telemetry fields
4. executable-not-found treated as proof rejection
5. fuel exhaustion and generic panic treated as proof rejection
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


HERE = pathlib.Path(__file__).resolve().parent
CLASSIFIER = HERE / "issue85_adversarial_classify.py"
TOOLS = ("nanoda", "conleche", "lean")
KINDS = ("valid", "other", "illtyped", "missing", "numeric-index", "target-as-axiom")


def case_defaults(tool: str, kind: str) -> tuple[int, str, str]:
    """Return exit code, stdout and stderr for a normal fixture case."""
    if tool == "nanoda":
        if kind in ("valid", "other"):
            return 0, "Checked 11767 declarations with no errors\n", ""
        if kind == "missing":
            return 0, "Checked 11766 declarations with no errors\n", ""
        if kind == "illtyped":
            return 101, "", (
                "thread 'thread_0' panicked at src/tc.rs:985:71:\n"
                "assertion failed: self.def_eq(u, v)\n"
            )
        if kind == "numeric-index":
            return 101, "", (
                "thread 'main' panicked at src/parser.rs:582:9:\n"
                "assertion failed: (idx as usize) < self.dag.exprs.len()\n"
            )
        return 1, "", 'Error: export file declares unpermitted axiom "target"\n'
    if tool == "conleche":
        if kind in ("valid", "other"):
            return 0, "con-leche: accepted 10875 declarations (--verified)\n", ""
        if kind == "missing":
            return 0, "con-leche: accepted 10874 declarations (--verified)\n", ""
        if kind == "illtyped":
            return 1, "", "con-leche: invalid: type mismatch in theorem target\n"
        if kind == "numeric-index":
            return 3, "", "con-leche: export: undefined expr index 999999999\n"
        return 2, "", "con-leche: not implemented yet: non-standard axiom (target)\n"
    if kind in ("valid", "other", "missing", "target-as-axiom"):
        return 0, "Lean default kernel accepts the solution\n", ""
    if kind == "illtyped":
        return 1, (
            "Lean default kernel rejects the solution: while replaying declaration target:\n"
            "(kernel) declaration type mismatch, target has type Prop\n"
        ), ""
    return 1, "", "uncaught exception: Expr not found 999999999\n"


def make_fixture(root: pathlib.Path) -> pathlib.Path:
    root.mkdir(parents=True, exist_ok=True)
    structure = [
        {
            "test": "structural target type identity across original and two builds",
            "passed": True,
            "detail": {"original": "a" * 64, "candidate": "a" * 64, "other": "a" * 64},
        },
        {"test": "illtyped control preserves statement", "passed": True, "detail": "a" * 64},
        {"test": "reject export missing", "passed": True, "detail": "target missing, duplicate or not final"},
        {"test": "reject export numeric-index", "passed": True, "detail": "999999999"},
        {"test": "reject export target-as-axiom", "passed": True, "detail": "target not theorem"},
    ]
    (root / "structure-results.json").write_text(json.dumps(structure, indent=2))
    for tool in TOOLS:
        for kind in KINDS:
            name = f"{tool}-{kind}"
            rc, stdout, stderr = case_defaults(tool, kind)
            (root / f"{name}.json").write_text(json.dumps({
                "case": name,
                "command": ["/bin/true"],
                "memory_mode": "systemd-run cgroup v2 MemoryMax",
                "memory_mib": 512,
                "limit_seconds": 180,
                "env": {"LEAN_NUM_THREADS": "1", "LEAN_STACK_SIZE_KB": None},
                "timed_out": False,
                "wall_seconds": 1.0,
                "maxrss_kb": 100000,
                "exit_code": rc,
                "signal": None,
                "error": None,
                "result_lines": [],
            }, indent=2))
            (root / f"{name}.stdout").write_text(stdout)
            (root / f"{name}.stderr").write_text(stderr)
    return root


def run_classifier(root: pathlib.Path) -> tuple[int, dict[str, dict], dict]:
    cp = subprocess.run(
        [sys.executable, str(CLASSIFIER), str(root)],
        text=True,
        capture_output=True,
        timeout=60,
    )
    rows_path = root / "kernel-results.json"
    summary_path = root / "classifier-summary.json"
    if not rows_path.exists() or not summary_path.exists():
        raise AssertionError(
            f"classifier did not write results (exit {cp.returncode}): {cp.stdout}\n{cp.stderr}"
        )
    rows = {r["case"]: r for r in json.loads(rows_path.read_text())}
    summary = json.loads(summary_path.read_text())
    return cp.returncode, rows, summary


def read_case(root: pathlib.Path, name: str) -> dict:
    return json.loads((root / f"{name}.json").read_text())


def write_case(root: pathlib.Path, name: str, data: dict) -> None:
    (root / f"{name}.json").write_text(json.dumps(data, indent=2))


class TestClassifierHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name) / "adversarial"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_baseline_fixture_passes(self) -> None:
        make_fixture(self.root)
        rc, rows, summary = run_classifier(self.root)
        self.assertEqual(rc, 0, summary)
        self.assertEqual(len(rows), 18)
        self.assertEqual(summary["failed"], 0)

    # 1. zero or unexpected declaration counts
    def test_zero_declaration_count_rejected(self) -> None:
        make_fixture(self.root)
        (self.root / "nanoda-valid.stdout").write_text(
            "Checked 0 declarations with no errors\n"
        )
        rc, rows, summary = run_classifier(self.root)
        row = rows["nanoda-valid"]
        self.assertNotEqual(rc, 0)
        self.assertIs(row["passed"], False)
        self.assertIn("classification", row)
        self.assertEqual(row["classification"], "COUNT_MISMATCH")
        self.assertEqual(row["declaration_count"], 0)
        self.assertIs(row["declaration_count_ok"], False)
        self.assertIn("nanoda-valid", summary.get("count_mismatch_cases", []))

    def test_unexpected_declaration_count_rejected(self) -> None:
        make_fixture(self.root)
        (self.root / "conleche-valid.stdout").write_text(
            "con-leche: accepted 99999 declarations (--verified)\n"
        )
        rc, rows, summary = run_classifier(self.root)
        row = rows["conleche-valid"]
        self.assertNotEqual(rc, 0)
        self.assertIs(row["passed"], False)
        self.assertEqual(row.get("classification"), "COUNT_MISMATCH")
        self.assertEqual(row.get("declaration_count"), 99999)
        self.assertEqual(row.get("declaration_count_expected"), 10875)
        self.assertIs(row.get("declaration_count_ok"), False)
        self.assertIn("conleche-valid", summary.get("count_mismatch_cases", []))

    # 2. contradictory positive and negative diagnostics
    def test_contradictory_accept_and_reject_diagnostics_rejected(self) -> None:
        make_fixture(self.root)
        (self.root / "lean-valid.stdout").write_text("Lean default kernel accepts the solution\n")
        (self.root / "lean-valid.stderr").write_text(
            "Lean default kernel rejects the solution: declaration type mismatch\n"
        )
        rc, rows, summary = run_classifier(self.root)
        row = rows["lean-valid"]
        self.assertNotEqual(rc, 0)
        self.assertIs(row["passed"], False)
        self.assertIs(row.get("contradictory_diagnostics"), True)
        self.assertIn("lean-valid", summary.get("contradictory_diagnostic_cases", []))

    def test_contradictory_negative_case_diagnostics_rejected(self) -> None:
        make_fixture(self.root)
        (self.root / "conleche-illtyped.stdout").write_text(
            "con-leche: accepted 10875 declarations (--verified)\n"
        )
        (self.root / "conleche-illtyped.stderr").write_text(
            "con-leche: invalid: type mismatch in theorem target\n"
        )
        rc, rows, summary = run_classifier(self.root)
        row = rows["conleche-illtyped"]
        self.assertNotEqual(rc, 0)
        self.assertIs(row["passed"], False)
        self.assertIs(row.get("contradictory_diagnostics"), True)
        self.assertIn("conleche-illtyped", summary.get("contradictory_diagnostic_cases", []))

    # 3. missing required telemetry fields
    def test_missing_maxrss_rejected(self) -> None:
        make_fixture(self.root)
        data = read_case(self.root, "nanoda-valid")
        del data["maxrss_kb"]
        write_case(self.root, "nanoda-valid", data)
        rc, rows, summary = run_classifier(self.root)
        row = rows["nanoda-valid"]
        self.assertNotEqual(rc, 0)
        self.assertIs(row["passed"], False)
        self.assertIs(row.get("telemetry_complete"), False)
        self.assertIn("maxrss_kb", row.get("telemetry_missing_fields", []))
        self.assertIn("nanoda-valid", summary.get("missing_telemetry_cases", []))

    def test_missing_timing_env_and_scope_keys_rejected(self) -> None:
        mutations = (
            ("wall_seconds", lambda d: d.pop("wall_seconds")),
            ("limit_seconds", lambda d: d.pop("limit_seconds")),
            ("env.LEAN_NUM_THREADS", lambda d: d["env"].pop("LEAN_NUM_THREADS")),
            ("env.LEAN_STACK_SIZE_KB", lambda d: d["env"].pop("LEAN_STACK_SIZE_KB")),
            ("memory_mib", lambda d: d.pop("memory_mib")),
            ("memory_mode", lambda d: d.pop("memory_mode")),
            ("exit_code", lambda d: d.pop("exit_code")),
            ("signal", lambda d: d.pop("signal")),
            ("error", lambda d: d.pop("error")),
        )
        for field, mutate in mutations:
            with self.subTest(field=field):
                case_root = self.root / field.replace(".", "-")
                make_fixture(case_root)
                data = read_case(case_root, "lean-valid")
                mutate(data)
                write_case(case_root, "lean-valid", data)
                rc, rows, summary = run_classifier(case_root)
                row = rows["lean-valid"]
                self.assertNotEqual(rc, 0)
                self.assertIs(row["passed"], False)
                self.assertIs(row.get("telemetry_complete"), False)
                self.assertTrue(
                    any(field == m or field.endswith("." + m) for m in row.get("telemetry_missing_fields", [])),
                    (field, row.get("telemetry_missing_fields")),
                )
                self.assertIn("lean-valid", summary.get("missing_telemetry_cases", []))

    # 4. executable-not-found must not count as proof rejection
    def test_executable_not_found_is_tool_error_not_rejection(self) -> None:
        make_fixture(self.root)
        (self.root / "lean-illtyped.stdout").write_text("")
        (self.root / "lean-illtyped.stderr").write_text(
            "bash: /home/runner/leanchecker: command not found\n"
        )
        data = read_case(self.root, "lean-illtyped")
        data["exit_code"] = 127
        write_case(self.root, "lean-illtyped", data)
        rc, rows, summary = run_classifier(self.root)
        row = rows["lean-illtyped"]
        self.assertNotEqual(rc, 0)
        self.assertIs(row["passed"], False)
        self.assertIs(row.get("executable_not_found"), True)
        self.assertIs(row.get("kernel_rejected"), False)
        self.assertEqual(row.get("classification"), "TOOL_ERROR_EXECUTABLE_NOT_FOUND")
        self.assertIn("lean-illtyped", summary.get("executable_not_found_cases", []))

    # 5. fuel exhaustion and generic panic are inconclusive unless independently rejected
    def test_fuel_and_panic_without_independent_rejection_fail(self) -> None:
        make_fixture(self.root)
        # Replace all three illtyped checks with limit/panic outputs so no checker
        # establishes a genuine proof rejection.
        (self.root / "nanoda-illtyped.stderr").write_text(
            "thread 'main' panicked at src/main.rs:1:1:\nassertion failed: generic panic\n"
        )
        (self.root / "conleche-illtyped.stderr").write_text(
            "con-leche: fuel exhausted: whnf loop\n"
        )
        (self.root / "lean-illtyped.stdout").write_text("")
        (self.root / "lean-illtyped.stderr").write_text(
            "leanchecker: fuel exhausted while checking target\n"
        )
        for name, rc in (("conleche-illtyped", 3), ("lean-illtyped", 1)):
            data = read_case(self.root, name)
            data["exit_code"] = rc
            write_case(self.root, name, data)
        rc, rows, summary = run_classifier(self.root)
        self.assertNotEqual(rc, 0)
        for name in ("nanoda-illtyped", "conleche-illtyped", "lean-illtyped"):
            row = rows[name]
            self.assertIn("classification", row)
            self.assertIs(row["passed"], False)
            self.assertIs(row["kernel_rejected"], False)
            self.assertIs(row.get("inconclusive"), True)
            self.assertIs(row.get("independent_proof_rejection"), False)
        self.assertEqual(rows["conleche-illtyped"]["classification"], "INCONCLUSIVE_FUEL_EXHAUSTION")
        self.assertEqual(rows["lean-illtyped"]["classification"], "INCONCLUSIVE_FUEL_EXHAUSTION")
        self.assertEqual(rows["nanoda-illtyped"]["classification"], "INCONCLUSIVE_GENERIC_PANIC")
        self.assertGreaterEqual(len(summary.get("inconclusive_cases", [])), 3)

    def test_fuel_with_independent_rejection_is_classified_inconclusive_but_case_can_pass(self) -> None:
        make_fixture(self.root)
        # Lean still gives a genuine proof rejection for the same illtyped export.
        (self.root / "conleche-illtyped.stderr").write_text(
            "con-leche: fuel exhausted: whnf loop\n"
        )
        data = read_case(self.root, "conleche-illtyped")
        data["exit_code"] = 3
        write_case(self.root, "conleche-illtyped", data)
        rc, rows, summary = run_classifier(self.root)
        row = rows["conleche-illtyped"]
        self.assertEqual(rc, 0, summary)
        self.assertEqual(row.get("classification"), "INCONCLUSIVE_FUEL_EXHAUSTION")
        self.assertIs(row.get("kernel_rejected"), False)
        self.assertIs(row.get("inconclusive"), True)
        self.assertIs(row.get("independent_proof_rejection"), True)
        self.assertIs(row.get("passed"), True)

    def test_panic_with_independent_rejection_keeps_inconclusive_classification(self) -> None:
        make_fixture(self.root)
        rc, rows, summary = run_classifier(self.root)
        row = rows["nanoda-illtyped"]
        self.assertEqual(rc, 0, summary)
        self.assertEqual(row.get("classification"), "INCONCLUSIVE_GENERIC_PANIC")
        self.assertIs(row.get("kernel_rejected"), False)
        self.assertIs(row.get("inconclusive"), True)
        self.assertIs(row.get("independent_proof_rejection"), True)
        self.assertIs(row.get("passed"), True)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    if result.wasSuccessful():
        print("CLASSIFIER_REGRESSION_TESTS_PASS")
        raise SystemExit(0)
    print("CLASSIFIER_REGRESSION_TESTS_FAIL")
    raise SystemExit(1)
