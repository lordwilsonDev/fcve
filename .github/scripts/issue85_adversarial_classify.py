#!/usr/bin/env python3
"""Fail-closed classifier for the 18 issue #85 adversarial kernel controls."""
import json
import pathlib
import re
import sys


TOOLS = ("nanoda", "conleche", "lean")
KINDS = ("valid", "other", "illtyped", "missing", "numeric-index", "target-as-axiom")
POSITIVE = {
    "nanoda": re.compile(r"Checked [0-9]+ declarations with no (?:typechecker )?errors"),
    "conleche": re.compile(r"con-leche: accepted [0-9]+ declarations \(--verified\)"),
    "lean": re.compile(r"Lean default kernel accepts the solution"),
}
REJECTION_RE = re.compile(
    r"type mismatch|declaration type mismatch|def_eq|invalid proof|invalid declaration|"
    r"unpermitted axiom|con-leche:\s*invalid|Lean default kernel rejects|"
    r"index out of bounds|out of range|assertion failed|panicked at|invalid expression|"
    r"invalid reference|unknown (?:declaration|constant|expression)|"
    r"undefined expr|non-standard axiom|expression index|not found|does not exist|"
    r"parse error|malformed|rejects the solution",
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
GATE_TESTS = {
    "missing": "reject export missing",
    "numeric-index": "reject export numeric-index",
    "target-as-axiom": "reject export target-as-axiom",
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

    rows = []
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
                log = ""
                load_error = str(exc)
            exit_code = d.get("exit_code")
            signal = d.get("signal")
            timed_out = bool(d.get("timed_out"))
            run_error = d.get("error")
            resource = bool(
                load_error
                or timed_out
                or run_error
                or d.get("memory_mode") != "systemd-run cgroup v2 MemoryMax"
                or d.get("memory_mib") != 512
                or signal not in (None, 0)
                or exit_code is None
                or exit_code in (134, 137)
                or RESOURCE_RE.search(log)
            )
            success = bool(
                not resource and exit_code == 0 and POSITIVE[tool].search(log)
            )
            kernel_rejected = bool(
                not resource and exit_code not in (None, 0) and REJECTION_RE.search(log)
            )
            gate = identity.get(kind, {"rejected": False, "diagnostic": "not a gate control"})
            gate_diag = gate["diagnostic"] if gate["rejected"] else ""
            kernel_diag_match = REJECTION_RE.search(log)
            kernel_diag = kernel_diag_match.group(0) if kernel_diag_match else ""

            if kind in ("valid", "other"):
                ok = success
                diagnostic_present = True
                rejection_reason = "accepted" if success else "not accepted"
            elif kind == "illtyped":
                ok = bool(not resource and preserves_statement and kernel_rejected)
                diagnostic_present = bool(kernel_rejected)
                rejection_reason = kernel_diag or "no rejection diagnostic"
            elif kind == "numeric-index":
                ok = bool(not resource and gate["rejected"] and gate_diag and kernel_rejected)
                diagnostic_present = bool(gate_diag and kernel_rejected)
                rejection_reason = kernel_diag or gate_diag or "no rejection diagnostic"
            else:  # missing and target-as-axiom: identity gate must reject; kernel may accept a valid subset
                clean_kernel = bool(success or kernel_rejected)
                ok = bool(not resource and gate["rejected"] and gate_diag and clean_kernel)
                diagnostic_present = bool(gate_diag)
                rejection_reason = gate_diag if gate["rejected"] else "identity gate did not reject"
            if resource:
                ok = False
            if not diagnostic_present:
                ok = False
            rows.append({
                "case": name,
                "passed": ok,
                "kernel_accepted": success,
                "resource_failure": resource,
                "identity_rejected": gate["rejected"],
                "diagnostic_present": diagnostic_present,
                "rejection_reason": rejection_reason,
                "exit": exit_code,
                "signal": signal,
                "timed_out": timed_out,
                "error": run_error or load_error,
                "seconds": d.get("wall_seconds"),
                "maxrss_kib": d.get("maxrss_kb"),
                "memory_mib": d.get("memory_mib"),
                "memory_mode": d.get("memory_mode"),
                "env": d.get("env"),
            })
    out = {
        "rows": rows,
        "summary": {
            "case_count": len(rows),
            "failed": sum(1 for r in rows if not r["passed"]),
            "resource_failures": sum(1 for r in rows if r["resource_failure"]),
            "fail_open_passes": sum(1 for r in rows if r["passed"] and r["resource_failure"]),
            "structure_error": structure_error,
            "rule": "any resource failure or missing diagnostic forces passed=false; no resource failure may be treated as proof rejection or acceptance",
        },
    }
    (p / "kernel-results.json").write_text(json.dumps(rows, indent=2))
    (p / "classifier-summary.json").write_text(json.dumps(out["summary"], indent=2))
    print(json.dumps(out, indent=2))
    return 0 if len(rows) == 18 and all(r["passed"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
