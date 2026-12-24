#!/usr/bin/env python3
"""Fail-closed classifier for the 18 issue #85 adversarial kernel controls.

Hardening added after work on commit 84849eda:
- reject zero or unexpected declaration counts
- reject contradictory positive and negative diagnostics
- reject missing or invalid required telemetry fields
- classify executable-not-found as a tool error, not proof rejection
- classify fuel exhaustion and generic panic as inconclusive unless another
  checker independently establishes a genuine proof rejection
"""
import json
import pathlib
import re
import sys


TOOLS = ("nanoda", "conleche", "lean")
KINDS = ("valid", "other", "illtyped", "missing", "numeric-index", "target-as-axiom")
EXPECTED_COUNTS = {
    "nanoda": {
        "valid": 11767,
        "other": 11767,
        "missing": 11766,
        "illtyped": 11767,
        "numeric-index": 11767,
        "target-as-axiom": 11767,
    },
    "conleche": {
        "valid": 10875,
        "other": 10875,
        "missing": 10874,
        "illtyped": 10875,
        "numeric-index": 10875,
        "target-as-axiom": 10875,
    },
}
POSITIVE = {
    "nanoda": re.compile(r"Checked ([0-9]+) declarations with no (?:typechecker )?errors"),
    "conleche": re.compile(r"con-leche: accepted ([0-9]+) declarations \(--verified\)"),
    "lean": re.compile(r"Lean default kernel accepts the solution"),
}
GENUINE_REJECTION_RE = re.compile(
    r"type mismatch|declaration type mismatch|not definitionally equal|"
    r"invalid proof|invalid declaration|unpermitted axiom|non-standard axiom|"
    r"con-leche:\s*invalid|Lean default kernel rejects|"
    r"invalid expression|invalid reference|unknown (?:declaration|constant|expression)|"
    r"undefined expr|expression index|rejects the solution",
    re.I,
)
NEGATIVE_DIAG_RE = re.compile(
    r"type mismatch|declaration type mismatch|def_eq|not definitionally equal|"
    r"invalid proof|invalid declaration|unpermitted axiom|non-standard axiom|"
    r"con-leche:\s*invalid|Lean default kernel rejects|"
    r"invalid expression|invalid reference|unknown (?:declaration|constant|expression)|"
    r"undefined expr|expression index|rejects the solution|"
    r"panicked at|assertion failed|fuel exhausted|out of fuel|"
    r"uncaught exception|Expr not found|out of memory|bad_alloc",
    re.I,
)
RESOURCE_RE = re.compile(
    r"out of memory|bad_alloc|allocation.*failed|cannot allocate memory|"
    r"failed to create thread|stack overflow|oom-kill|oom_kill|"
    r"Finished with result:\s*(?:timeout|oom-kill)|result '(?:timeout|oom-kill)'|"
    r"RuntimeMaxSec|timed out|timeout exceeded|killed by signal|Segmentation fault|"
    r"uncaught exception.*(?:thread|memory)",
    re.I,
)
FUEL_RE = re.compile(r"fuel exhausted|out of fuel|fuel limit", re.I)
PANIC_RE = re.compile(r"panicked at|assertion failed|generic panic", re.I)
EXEC_NOT_FOUND_RE = re.compile(
    r"FileNotFoundError|command not found|executable .*not found|"
    r"cannot execute|Permission denied|failed to start.*(?:not found|No such file)|"
    r"No such file or directory",
    re.I,
)
TOOL_ERROR_RE = re.compile(
    r"failed to read file.*\.ir|unknown module facet|No `?\.ir`? generated|"
    r"failed to start",
    re.I,
)
MALFORMED_EXPORT_RE = re.compile(r"Expr not found|uncaught exception|parse error|malformed", re.I)
REQUIRED_TELEMETRY = (
    "memory_mode",
    "memory_mib",
    "limit_seconds",
    "env",
    "timed_out",
    "wall_seconds",
    "maxrss_kb",
    "exit_code",
    "signal",
    "error",
)
EXPECTED_MEMORY_MODE = "systemd-run cgroup v2 MemoryMax"
EXPECTED_MEMORY_MIB = 512
GATE_TESTS = {
    "missing": "reject export missing",
    "numeric-index": "reject export numeric-index",
    "target-as-axiom": "reject export target-as-axiom",
}


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_telemetry(d, load_error):
    missing = []
    invalid = []
    if load_error:
        missing = list(REQUIRED_TELEMETRY) + [
            "env.LEAN_NUM_THREADS",
            "env.LEAN_STACK_SIZE_KB",
        ]
        return missing, invalid

    for key in REQUIRED_TELEMETRY:
        if key not in d:
            missing.append(key)

    env = d.get("env")
    if "env" in d:
        if not isinstance(env, dict):
            invalid.append("env")
        else:
            for key in ("LEAN_NUM_THREADS", "LEAN_STACK_SIZE_KB"):
                if key not in env:
                    missing.append("env." + key)
            if "LEAN_NUM_THREADS" in env and env.get("LEAN_NUM_THREADS") != "1":
                invalid.append("env.LEAN_NUM_THREADS")
            if "LEAN_STACK_SIZE_KB" in env and env.get("LEAN_STACK_SIZE_KB") is not None:
                invalid.append("env.LEAN_STACK_SIZE_KB")

    if "memory_mode" in d and d.get("memory_mode") != EXPECTED_MEMORY_MODE:
        invalid.append("memory_mode")
    if "memory_mib" in d:
        if d.get("memory_mib") is None:
            missing.append("memory_mib")
        elif not isinstance(d.get("memory_mib"), int) or isinstance(d.get("memory_mib"), bool) or d.get("memory_mib") != EXPECTED_MEMORY_MIB:
            invalid.append("memory_mib")
    if "limit_seconds" in d:
        if d.get("limit_seconds") is None:
            missing.append("limit_seconds")
        elif not isinstance(d.get("limit_seconds"), int) or isinstance(d.get("limit_seconds"), bool) or d.get("limit_seconds") <= 0:
            invalid.append("limit_seconds")
    if "timed_out" in d and not isinstance(d.get("timed_out"), bool):
        invalid.append("timed_out")
    if "wall_seconds" in d:
        if d.get("wall_seconds") is None:
            missing.append("wall_seconds")
        elif not number(d.get("wall_seconds")) or d.get("wall_seconds") < 0:
            invalid.append("wall_seconds")
    if "maxrss_kb" in d:
        if d.get("maxrss_kb") is None:
            missing.append("maxrss_kb")
        elif not isinstance(d.get("maxrss_kb"), int) or isinstance(d.get("maxrss_kb"), bool) or d.get("maxrss_kb") <= 0:
            invalid.append("maxrss_kb")
    if "exit_code" in d:
        if d.get("exit_code") is None:
            missing.append("exit_code")
        elif not isinstance(d.get("exit_code"), int) or isinstance(d.get("exit_code"), bool):
            invalid.append("exit_code")
    if "signal" in d and d.get("signal") is not None:
        if not isinstance(d.get("signal"), int) or isinstance(d.get("signal"), bool) or d.get("signal") < 0:
            invalid.append("signal")
    if "error" in d and d.get("error") is not None and not isinstance(d.get("error"), str):
        invalid.append("error")
    return sorted(set(missing)), sorted(set(invalid))


def positive_info(tool, kind, log):
    expected = EXPECTED_COUNTS.get(tool, {}).get(kind)
    if tool == "lean":
        present = bool(POSITIVE[tool].search(log))
        return {
            "present": present,
            "count": None,
            "expected": None,
            "ok": True,
            "multiple": False,
        }
    matches = POSITIVE[tool].findall(log)
    if not matches:
        return {
            "present": False,
            "count": None,
            "expected": expected,
            "ok": True,
            "multiple": False,
        }
    counts = [int(m) for m in matches]
    unique = sorted(set(counts))
    count = unique[0] if len(unique) == 1 else None
    ok = (
        len(unique) == 1
        and count is not None
        and count > 0
        and expected is not None
        and count == expected
    )
    return {
        "present": True,
        "count": count,
        "expected": expected,
        "ok": bool(ok),
        "multiple": len(unique) > 1,
    }


def main():
    p = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "adversarial")
    structure = {}
    structure_error = None
    try:
        for row in json.loads((p / "structure-results.json").read_text()):
            structure[row.get("test", "")] = row
    except Exception as exc:  # noqa: BLE001
        structure_error = str(exc)
    preserves_statement = bool(
        structure.get("illtyped control preserves statement", {}).get("passed")
    )
    identity = {}
    for kind, test in GATE_TESTS.items():
        row = structure.get(test)
        diagnostic = str(row.get("detail", "")) if row else "missing structural test"
        identity[kind] = {
            "rejected": bool(row and row.get("passed")),
            "diagnostic": diagnostic,
        }

    raw_rows = []
    for tool in TOOLS:
        for kind in KINDS:
            name = tool + "-" + kind
            try:
                d = json.loads((p / (name + ".json")).read_text())
                out = (p / (name + ".stdout")).read_text(errors="replace") if (p / (name + ".stdout")).exists() else ""
                err = (p / (name + ".stderr")).read_text(errors="replace") if (p / (name + ".stderr")).exists() else ""
                log = out + "\n" + err
                load_error = None
            except Exception as exc:  # noqa: BLE001
                d = {}
                out = ""
                err = ""
                log = ""
                load_error = str(exc)
            exit_code = d.get("exit_code")
            signal = d.get("signal")
            timed_out = bool(d.get("timed_out"))
            run_error = d.get("error")
            missing_telemetry, invalid_telemetry = validate_telemetry(d, load_error)
            telemetry_complete = not missing_telemetry and not invalid_telemetry
            wrong_scope = bool(
                d.get("memory_mode") not in (None, EXPECTED_MEMORY_MODE)
                or (d.get("memory_mib") is not None and d.get("memory_mib") != EXPECTED_MEMORY_MIB)
                or (isinstance(d.get("env"), dict) and (
                    d["env"].get("LEAN_NUM_THREADS") not in (None, "1")
                    or d["env"].get("LEAN_STACK_SIZE_KB") is not None
                ))
            )
            exec_text = log + "\n" + str(run_error or "")
            executable_not_found = bool(EXEC_NOT_FOUND_RE.search(exec_text))
            tool_error = bool(
                load_error
                or run_error
                or TOOL_ERROR_RE.search(log)
                or executable_not_found
            )
            fuel = bool(FUEL_RE.search(log))
            panic = bool(PANIC_RE.search(log))
            inconclusive = fuel or panic
            positive = positive_info(tool, kind, log)
            positive_present = positive["present"]
            negative_diag = NEGATIVE_DIAG_RE.search(log)
            contradictory = bool(positive_present and negative_diag)
            resource = bool(
                load_error
                or timed_out
                or run_error
                or wrong_scope
                or d.get("memory_mode") != EXPECTED_MEMORY_MODE
                or d.get("memory_mib") != EXPECTED_MEMORY_MIB
                or signal not in (None, 0)
                or exit_code is None
                or exit_code in (134, 137)
                or RESOURCE_RE.search(log)
            )
            genuine_rejection = bool(GENUINE_REJECTION_RE.search(log))

            classification = None
            if load_error:
                classification = "TOOL_ERROR_MISSING_CASE"
            elif executable_not_found:
                classification = "TOOL_ERROR_EXECUTABLE_NOT_FOUND"
            elif timed_out:
                classification = "TIMEOUT"
            elif resource:
                classification = "RESOURCE_OR_LIMIT_ABORT"
            elif fuel:
                classification = "INCONCLUSIVE_FUEL_EXHAUSTION"
            elif panic:
                classification = "INCONCLUSIVE_GENERIC_PANIC"
            elif contradictory:
                classification = "CONTRADICTORY_DIAGNOSTICS"
            elif positive_present:
                if not positive["ok"]:
                    classification = "COUNT_MISMATCH"
                elif exit_code != 0:
                    classification = "NONZERO_WITH_ACCEPT"
                else:
                    classification = "ACCEPTED"
            elif exit_code not in (None, 0) and genuine_rejection:
                classification = "REJECTED_WITH_DIAGNOSTIC"
            elif TOOL_ERROR_RE.search(log):
                classification = "TOOL_ERROR"
            elif MALFORMED_EXPORT_RE.search(log):
                classification = "INVALID_EXPORT_DIAGNOSTIC"
            elif exit_code == 0:
                classification = "NO_ACCEPT_LINE"
            else:
                classification = "NONZERO_NO_DIAGNOSTIC"

            kernel_accepted = classification == "ACCEPTED"
            kernel_rejected = classification == "REJECTED_WITH_DIAGNOSTIC"
            diag_match = GENUINE_REJECTION_RE.search(log)
            raw_rows.append({
                "case": name,
                "tool": tool,
                "kind": kind,
                "passed": False,
                "classification": classification,
                "kernel_accepted": kernel_accepted,
                "kernel_rejected": kernel_rejected,
                "resource_failure": resource,
                "identity_rejected": identity.get(kind, {}).get("rejected", False) if kind in GATE_TESTS else False,
                "contradictory_diagnostics": contradictory,
                "executable_not_found": executable_not_found,
                "tool_error": tool_error,
                "fuel_exhausted": fuel,
                "generic_panic": panic,
                "inconclusive": inconclusive,
                "positive_line_present": positive_present,
                "declaration_count": positive["count"],
                "declaration_count_expected": positive["expected"],
                "declaration_count_ok": positive["ok"],
                "multiple_declaration_counts": positive["multiple"],
                "telemetry_complete": telemetry_complete,
                "telemetry_missing_fields": missing_telemetry,
                "telemetry_invalid_fields": invalid_telemetry,
                "wrong_scope": wrong_scope,
                "diagnostic_present": False,
                "rejection_reason": "",
                "independent_proof_rejection": False,
                "independent_proof_rejection_sources": [],
                "independent_gate_rejection": identity.get(kind, {}).get("rejected", False) if kind in GATE_TESTS else False,
                "exit": exit_code,
                "signal": signal,
                "timed_out": timed_out,
                "error": run_error or load_error,
                "seconds": d.get("wall_seconds"),
                "maxrss_kib": d.get("maxrss_kb"),
                "memory_mib": d.get("memory_mib"),
                "memory_mode": d.get("memory_mode"),
                "env": d.get("env"),
                "log_diagnostic": diag_match.group(0) if diag_match else "",
            })

    genuine_by_kind = {}
    for row in raw_rows:
        if row["kernel_rejected"]:
            genuine_by_kind.setdefault(row["kind"], set()).add(row["tool"])

    rows = []
    for raw in raw_rows:
        row = dict(raw)
        kind = row["kind"]
        tool = row["tool"]
        others = sorted(genuine_by_kind.get(kind, set()) - {tool})
        independent_proof = bool(others)
        row["independent_proof_rejection"] = independent_proof
        row["independent_proof_rejection_sources"] = others
        gate = identity.get(kind, {"rejected": False, "diagnostic": "not a gate control"})
        gate_rejected = bool(gate["rejected"]) if kind in GATE_TESTS else False
        gate_diag = gate["diagnostic"] if gate_rejected else ""

        hard_fail = bool(
            row["resource_failure"]
            or not row["telemetry_complete"]
            or row["contradictory_diagnostics"]
            or row["executable_not_found"]
            or row["tool_error"]
            or not row["declaration_count_ok"]
        )
        if kind in ("valid", "other"):
            ok = (
                not hard_fail
                and row["classification"] == "ACCEPTED"
                and row["kernel_accepted"]
            )
            diagnostic_present = True
        elif kind == "illtyped":
            substantive_rejection = row["kernel_rejected"] or independent_proof
            ok = (
                not hard_fail
                and preserves_statement
                and not row["kernel_accepted"]
                and substantive_rejection
            )
            diagnostic_present = bool(row["kernel_rejected"] or independent_proof)
        elif kind == "numeric-index":
            substantive_rejection = row["kernel_rejected"] or independent_proof
            ok = (
                not hard_fail
                and gate_rejected
                and bool(gate_diag)
                and not row["kernel_accepted"]
                and substantive_rejection
            )
            diagnostic_present = bool(gate_diag and substantive_rejection)
        else:  # missing and target-as-axiom: identity gate must reject; kernel may accept a valid subset
            clean_kernel = row["classification"] in ("ACCEPTED", "REJECTED_WITH_DIAGNOSTIC")
            ok = (
                not hard_fail
                and gate_rejected
                and bool(gate_diag)
                and clean_kernel
                and (
                    row["classification"] == "ACCEPTED"
                    or row["kernel_rejected"]
                    or independent_proof
                )
            )
            diagnostic_present = bool(gate_diag and (row["kernel_rejected"] or independent_proof or row["classification"] == "ACCEPTED"))

        if row["resource_failure"] or not row["telemetry_complete"] or row["contradictory_diagnostics"] or row["executable_not_found"] or row["tool_error"]:
            ok = False
        if not diagnostic_present:
            ok = False
        row["passed"] = bool(ok)
        row["diagnostic_present"] = bool(diagnostic_present)

        if row["classification"] == "ACCEPTED":
            row["rejection_reason"] = "accepted"
        elif row["kernel_rejected"]:
            row["rejection_reason"] = row["log_diagnostic"] or "kernel rejection diagnostic"
        elif gate_rejected and gate_diag:
            row["rejection_reason"] = "identity gate: " + gate_diag
        elif independent_proof:
            row["rejection_reason"] = "independent proof rejection by " + ", ".join(others)
        elif row["classification"] == "COUNT_MISMATCH":
            row["rejection_reason"] = (
                f"declaration count {row['declaration_count']} does not equal expected "
                f"{row['declaration_count_expected']}"
            )
        elif not row["telemetry_complete"]:
            row["rejection_reason"] = (
                "missing telemetry: " + ", ".join(row["telemetry_missing_fields"] + row["telemetry_invalid_fields"])
            )
        elif row["executable_not_found"]:
            row["rejection_reason"] = "tool error: executable not found"
        elif row["contradictory_diagnostics"]:
            row["rejection_reason"] = "contradictory positive and negative diagnostics"
        elif row["classification"].startswith("INCONCLUSIVE_"):
            row["rejection_reason"] = "inconclusive: " + row["classification"]
        else:
            row["rejection_reason"] = row["classification"].lower()
        rows.append(row)

    out = {
        "rows": rows,
        "summary": {
            "case_count": len(rows),
            "failed": sum(1 for r in rows if not r["passed"]),
            "resource_failures": sum(1 for r in rows if r["resource_failure"]),
            "fail_open_passes": sum(
                1 for r in rows
                if r["passed"] and (
                    r["resource_failure"]
                    or not r["telemetry_complete"]
                    or r["contradictory_diagnostics"]
                    or r["executable_not_found"]
                    or r["tool_error"]
                    or not r["declaration_count_ok"]
                )
            ),
            "inconclusive_cases": [r["case"] for r in rows if r["inconclusive"]],
            "contradictory_diagnostic_cases": [r["case"] for r in rows if r["contradictory_diagnostics"]],
            "missing_telemetry_cases": [r["case"] for r in rows if not r["telemetry_complete"]],
            "executable_not_found_cases": [r["case"] for r in rows if r["executable_not_found"]],
            "count_mismatch_cases": [
                r["case"] for r in rows
                if r["positive_line_present"] and not r["declaration_count_ok"]
            ],
            "tool_error_cases": [r["case"] for r in rows if r["tool_error"]],
            "structure_error": structure_error,
            "rule": (
                "any resource failure, missing/invalid telemetry, contradictory diagnostic, "
                "executable-not-found tool error, missing diagnostic, or declaration count "
                "mismatch forces passed=false; fuel exhaustion and generic panic are "
                "inconclusive and cannot count as rejection without an independent genuine "
                "proof rejection"
            ),
        },
    }
    (p / "kernel-results.json").write_text(json.dumps(rows, indent=2))
    (p / "classifier-summary.json").write_text(json.dumps(out["summary"], indent=2))
    print(json.dumps(out, indent=2))
    ok = (
        structure_error is None
        and len(rows) == 18
        and all(r["passed"] for r in rows)
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
