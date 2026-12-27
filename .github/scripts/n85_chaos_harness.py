#!/usr/bin/env python3
"""Bounded, non-destructive Nanoda chaos checks for the issue 85 candidate."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED = "Checked 11766 declarations with no errors"
PERMITTED = ["propext", "Quot.sound", "Classical.choice"]


def accepted(rc: int, output: str) -> bool:
    return (
        rc == 0
        and re.search(r"^" + re.escape(EXPECTED) + r"$", output, re.MULTILINE) is not None
        and re.search(r"Maximum resident set size \(kbytes\): \d+", output) is not None
        and re.search(r"Elapsed \(wall clock\) time", output) is not None
    )


def invoke(binary: Path, export: Path, scratch: Path, label: str,
           cap_kib: int = 8 * 1024 * 1024, timeout: str = "15s") -> tuple[int, str]:
    cfg = scratch / f"{label}.json"
    cfg.write_text(json.dumps({
        "export_file_path": str(export),
        "permitted_axioms": PERMITTED,
        "unpermitted_axiom_hard_error": False,
        "num_threads": 1,
        "stack_size_bytes": 1073741824,
        "nat_extension": True,
        "string_extension": True,
        "print_success_message": True,
        "print_axioms": False,
    }))
    cmd = [
        "bash", "-c",
        'ulimit -c 0; ulimit -v "$1"; exec /usr/bin/time -v timeout --signal=TERM --kill-after=2s "$2" "$3" "$4"',
        "_", str(cap_kib), timeout, str(binary), str(cfg),
    ]
    try:
        p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=130)
        output = p.stdout
        rc = p.returncode
    except subprocess.TimeoutExpired as e:
        output = (e.stdout or "")
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        output += "\nHARNESS_TIMEOUT: subprocess exceeded 130 seconds\n"
        rc = 124
    (scratch / f"{label}.log").write_text(output, errors="replace")
    return rc, output


def record(rows: list[dict], name: str, rc: int, output: str,
           expected_accept: bool) -> None:
    actual = accepted(rc, output)
    ok = actual == expected_accept
    rows.append({
        "case": name,
        "process_exit": rc,
        "gate_accepts": actual,
        "expected_gate_accepts": expected_accept,
        "result": "PASS" if ok else "FAIL",
    })


def main() -> int:
    if len(sys.argv) != 4:
        raise SystemExit("usage: n85_chaos_harness.py NANODA EXPORT OUT_DIR")
    binary, original, out_dir = map(Path, sys.argv[1:])
    if not binary.is_file() or not original.is_file():
        raise SystemExit("missing Nanoda binary or candidate export")
    out_dir.mkdir(parents=True, exist_ok=True)
    original_bytes = original.read_bytes()
    export_sha = hashlib.sha256(original_bytes).hexdigest()
    rows: list[dict] = []

    with tempfile.TemporaryDirectory(prefix="n85-chaos-", dir=out_dir) as td:
        scratch = Path(td)

        rc, output = invoke(binary, original, scratch, "positive-baseline", timeout="60s")
        record(rows, "positive baseline: intact export", rc, output, True)

        missing = scratch / "missing.export"
        rc, output = invoke(binary, missing, scratch, "missing-export")
        record(rows, "missing export", rc, output, False)

        empty = scratch / "empty.export"
        empty.write_bytes(b"")
        rc, output = invoke(binary, empty, scratch, "empty-export")
        record(rows, "empty export / zero-declaration false pass", rc, output, False)

        truncated = scratch / "truncated.export"
        truncated.write_bytes(original_bytes[: len(original_bytes) // 2])
        rc, output = invoke(binary, truncated, scratch, "truncated-export")
        record(rows, "half-truncated export", rc, output, False)

        malformed = scratch / "malformed.export"
        malformed.write_bytes(b"!not-json!\n" + original_bytes.split(b"\n", 1)[1])
        rc, output = invoke(binary, malformed, scratch, "malformed-export")
        record(rows, "malformed first JSONL record", rc, output, False)

        rc, output = invoke(binary, original, scratch, "tight-memory", cap_kib=64 * 1024)
        record(rows, "64 MiB address-space pressure", rc, output, False)

        rc, output = invoke(binary, original, scratch, "forced-timeout", timeout="0.01s")
        record(rows, "forced 10 ms timeout", rc, output, False)

        good = EXPECTED + "\nElapsed (wall clock) time (h:mm:ss or m:ss): 0:04.00\nMaximum resident set size (kbytes): 170000\n"
        for label, code, text in [
            ("contradictory success marker with nonzero exit", 1, good),
            ("wrong declaration count", 0, good.replace("11766", "11765")),
            ("missing success marker", 0, "no checker verdict\n"),
            ("success marker without resource telemetry", 0, EXPECTED + "\n"),
        ]:
            (scratch / (label.replace(" ", "-") + ".log")).write_text(text)
            rows.append({
                "case": label,
                "process_exit": code,
                "gate_accepts": accepted(code, text),
                "expected_gate_accepts": False,
                "result": "PASS" if not accepted(code, text) else "FAIL",
            })

    result = {
        "scope": "isolated temporary copies; target repository and source export unchanged",
        "export_sha256": export_sha,
        "cases": rows,
        "passed": sum(r["result"] == "PASS" for r in rows),
        "failed": sum(r["result"] == "FAIL" for r in rows),
        "all_pass": all(r["result"] == "PASS" for r in rows),
    }
    (out_dir / "chaos-results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
