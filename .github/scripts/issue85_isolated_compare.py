#!/usr/bin/env python3
"""Issue 85 isolated theorem comparison: baseline vs candidate, one configuration.

Measures, for the one theorem stage_source_trace:
  - peak resident memory (KiB), wall time (s), export bytes, export sha256, both sides
  - the theorem type text verbatim from both source sides, compared char by char
  - the target type hash read from both export files (statement identity)
  - a negative control: the candidate export with its proof body replaced by its
    own type (a wrong lemma body, statement text unchanged). The checker must
    reject it with a non-zero exit. If the control passes, the whole measurement
    is discarded.

Same configuration for both sides: same Lean version, same checker binary and
commit, same config keys (only export_file_path differs), same declaration
scope (the single exported target theorem and its dependencies), same
address-space cap and timeout.

Reuses: the config keys and ulimit invocation of fcve-issue85-same-master-ab.yml,
the export-mutation shape of issue85-adversarial.py (illtyped control), and the
statement extraction of fcve-nanoda-85-generalized-proof-repeat.yml.

This script only reads its inputs and writes to --out-dir. No network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

TARGET = "IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace"
SUCCESS_RE = re.compile(r"^Checked ([0-9,]+) declarations with no (?:typechecker )?errors$", re.M)
ELAPSED_RE = re.compile(r"Elapsed \(wall clock\) time.*?:\s*([0-9:.]+)\s*$", re.M)
RSS_RE = re.compile(r"Maximum resident set size \(kbytes\):\s*(\d+)")
DIAGNOSTIC_RE = re.compile(r"(def_eq|type mismatch|assertion|panicked|uncaught|error)", re.I)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_elapsed(text: str):
    """GNU time prints m:ss.ss or h:mm:ss.ss; return seconds as float."""
    parts = text.split(":")
    try:
        parts = [float(p) for p in parts]
    except ValueError:
        return None
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def statement_text(path: Path) -> str:
    """Verbatim theorem type text: from 'theorem stage_source_trace (' up to ' := by'."""
    text = path.read_text()
    start = text.index("theorem stage_source_trace (")
    end = text.index(" := by", start)
    return text[start:end]


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def inspect_export(path: Path) -> dict:
    """Read a lean4export v3.1.0 JSONL file. Structural hash of the target type,
    declaration count, target occurrence count, final-record check, names of axioms.
    Same expression-DAG hashing approach as issue85-adversarial.py."""
    names = {0: ()}
    levels = {0: digest(["zero"])}
    expr = {}
    types = []
    count = 0
    decl_count = 0
    axioms = set()
    final = None
    last_line = b""
    with path.open("rb") as f:
        for lineno, raw in enumerate(f, 1):
            if not raw.endswith(b"\n"):
                raise ValueError(f"truncated export line {lineno}")
            last_line = raw
            d = json.loads(raw)
            final = d
            if "in" in d:
                k = "str" if "str" in d else "num"
                v = d[k]
                names[d["in"]] = names[v["pre"]] + ((k, v["str"] if k == "str" else v["i"]),)
            elif "il" in d:
                k = next(k for k in d if k != "il")
                v = d[k]
                if k == "succ":
                    v = levels[v]
                elif k in ("max", "imax"):
                    v = [levels[i] for i in v]
                elif k == "param":
                    v = names[v]
                else:
                    raise ValueError("unknown level " + k)
                levels[d["il"]] = digest([k, v])
            elif "ie" in d:
                k = next(k for k in d if k != "ie")
                v = d[k]
                if k == "sort":
                    v = levels[v]
                elif k == "const":
                    v = [names[v["name"]], [levels[i] for i in v["us"]]]
                elif k == "app":
                    v = [expr[v["fn"]], expr[v["arg"]]]
                elif k in ("lam", "forallE"):
                    v = [expr[v["type"]], expr[v["body"]], v["binderInfo"]]
                elif k == "letE":
                    v = [expr[v["type"]], expr[v["value"]], expr[v["body"]], v["nondep"]]
                elif k == "proj":
                    v = [names[v["typeName"]], v["idx"], expr[v["struct"]]]
                elif k == "mdata":
                    v = expr[v["expr"]]
                elif k not in ("bvar", "natVal", "strVal"):
                    raise ValueError("unknown expr " + k)
                expr[d["ie"]] = digest([k, v])
            elif any(k in d for k in ("thm", "axiom", "def", "opaque", "inductive", "quot")):
                decl_count += 1
                k = next(k for k in ("thm", "axiom", "def", "opaque", "inductive", "quot") if k in d)
                if k in ("inductive", "quot"):
                    continue
                v = d[k]
                name = ".".join(str(x[1]) for x in names[v["name"]])
                if k == "axiom":
                    axioms.add(name)
                if name == TARGET:
                    count += 1
                    if k != "thm":
                        raise ValueError("target is not a theorem")
                    types.append(digest([expr[v["type"]], [names[i] for i in v["levelParams"]]]))
    if count != 1:
        raise ValueError(f"target appeared {count} times, expected 1")
    if "thm" not in (final or {}):
        raise ValueError("final record is not a theorem")
    return {
        "path": str(path),
        "export_bytes": path.stat().st_size,
        "export_sha256": sha256_file(path),
        "declaration_records": decl_count,
        "target_occurrences": count,
        "target_is_final_record": True,
        "target_type_structural_sha256": types[0],
        "axiom_names": sorted(axioms),
        "last_line_sha256": sha256_bytes(last_line),
        "last_record": final,
    }


def make_illtyped_control(candidate_export: Path, out_path: Path) -> dict:
    """Wrong lemma body control. Copy the candidate export and replace the final
    target theorem's proof value with its own type expression: statement text
    unchanged, proof term ill-typed. Every other byte is preserved."""
    raw = candidate_export.read_bytes()
    if not raw.endswith(b"\n"):
        raise ValueError("candidate export does not end with a newline")
    lines = raw.splitlines(keepends=True)
    last = json.loads(lines[-1])
    if "thm" not in last:
        raise ValueError("final record is not a theorem")
    mutated = {"thm": dict(last["thm"], value=last["thm"]["type"])}
    out_path.write_bytes(b"".join(lines[:-1]) + json.dumps(mutated, separators=(",", ":")).encode() + b"\n")
    return {"mutated_record": "final theorem value := the theorem's own type expression (wrong proof body)"}


def nanoda_config(export_path: Path) -> dict:
    """Same keys as fcve-issue85-same-master-ab.yml; only export_file_path differs."""
    return {
        "export_file_path": str(export_path.resolve()),
        "use_stdin": False,
        "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"],
        "unpermitted_axiom_hard_error": False,
        "num_threads": 1,
        "stack_size_bytes": 1073741824,
        "nat_extension": True,
        "string_extension": True,
        "print_success_message": True,
        "print_axioms": False,
    }


def _limit_address_space(cap_mib: int):
    import resource

    def apply():
        cap = cap_mib * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply


def run_checker(nanoda: Path, cfg: Path, log: Path, cap_mib: int, timeout_s: int) -> dict:
    """Run the checker under the address-space cap. Peak RSS and wall time come
    from os.wait4 on the child (ru_maxrss KiB on Linux), the same measurement
    method as lean-system/tools/lean and the FCVE router harness."""
    import os
    import time

    cmd = ["timeout", "--signal=TERM", "--kill-after=10s", str(timeout_s), str(nanoda), str(cfg)]
    with log.open("wb") as f:
        start = time.monotonic()
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, preexec_fn=_limit_address_space(cap_mib))
        _pid, status, usage = os.wait4(p.pid, 0)
        wall = round(time.monotonic() - start, 3)
        rc = os.waitstatus_to_exitcode(status)
        p.returncode = rc
    text = log.read_text(errors="replace")
    m_succ = SUCCESS_RE.search(text)
    accepted = rc == 0 and m_succ is not None
    if accepted:
        outcome = "ACCEPTED"
    elif rc == 124:
        outcome = "TIMED_OUT_NOT_VERDICT"
    elif DIAGNOSTIC_RE.search(text):
        outcome = "FAILED_NONZERO_DIAGNOSTIC"
    else:
        outcome = "FAILED_NONZERO_NO_DIAGNOSTIC"
    tail = [ln for ln in text.splitlines() if ln.strip()][-6:]
    return {
        "exit_code": rc,
        "outcome": outcome,
        "accepted": accepted,
        "success_marker": m_succ.group(0) if m_succ else None,
        "declarations_checked": int(m_succ.group(1).replace(",", "")) if m_succ else None,
        "wall_seconds": wall,
        "peak_rss_kib": usage.ru_maxrss,
        "peak_rss_mib": round(usage.ru_maxrss / 1024, 2),
        "measurement_method": "os.wait4 ru_maxrss (KiB) and monotonic wall clock; RLIMIT_AS cap through preexec_fn",
        "has_diagnostic_text": bool(DIAGNOSTIC_RE.search(text)),
        "diagnostic_tail": tail,
        "log": str(log),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline-export", required=True, type=Path)
    ap.add_argument("--candidate-export", required=True, type=Path)
    ap.add_argument("--baseline-source", required=True, type=Path)
    ap.add_argument("--candidate-source", required=True, type=Path)
    ap.add_argument("--nanoda", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--cap-mib", type=int, default=8192)
    ap.add_argument("--timeout-seconds", type=int, default=240)
    ap.add_argument("--lean-version", required=True)
    ap.add_argument("--lean-commit", required=True)
    ap.add_argument("--nanoda-commit", required=True)
    ap.add_argument("--exporter-commit", required=True)
    ap.add_argument("--target-commit", required=True)
    ap.add_argument("--candidate-patch", required=True, type=Path)
    ap.add_argument("--export-command", required=True)
    a = ap.parse_args()

    out = a.out_dir
    out.mkdir(parents=True, exist_ok=True)
    result: dict = {"schema": "issue85-isolated-comparison-v1", "generated_at_utc": now_utc(), "target": TARGET}

    # ---- 1. configuration record ----
    cfg_base = nanoda_config(a.baseline_export)
    cfg_cand = nanoda_config(a.candidate_export)
    if {k: v for k, v in cfg_base.items() if k != "export_file_path"} != {k: v for k, v in cfg_cand.items() if k != "export_file_path"}:
        raise SystemExit("configuration mismatch between the two sides")
    (out / "config-baseline.json").write_text(json.dumps(cfg_base, indent=2) + "\n")
    (out / "config-candidate.json").write_text(json.dumps(cfg_cand, indent=2) + "\n")
    cfg_shared = {k: v for k, v in cfg_base.items() if k != "export_file_path"}
    result["configuration"] = {
        "lean_version": a.lean_version,
        "lean_commit": a.lean_commit,
        "nanoda_commit": a.nanoda_commit,
        "nanoda_sha256": sha256_file(a.nanoda),
        "exporter_commit": a.exporter_commit,
        "target_repo_commit": a.target_commit,
        "candidate_patch": str(a.candidate_patch),
        "candidate_patch_sha256": sha256_file(a.candidate_patch),
        "shared_config": cfg_shared,
        "shared_config_sha256": digest(cfg_shared),
        "config_files": {"baseline": str(out / "config-baseline.json"), "candidate": str(out / "config-candidate.json")},
        "only_config_difference": "export_file_path",
        "scope": "one theorem: " + TARGET + " (the export contains that theorem and its dependency closure)",
        "export_command": a.export_command,
        "address_space_cap_mib": a.cap_mib,
        "timeout_seconds": a.timeout_seconds,
        "cpu_count": __import__("os").cpu_count(),
    }

    # ---- 2. exports: bytes, hash, structural identity ----
    base_info = inspect_export(a.baseline_export)
    cand_info = inspect_export(a.candidate_export)
    base_info["last_record"] = None
    cand_info["last_record"] = None
    result["exports"] = {"baseline": base_info, "candidate": cand_info}

    # ---- 3. theorem type text, verbatim, char by char ----
    base_text = statement_text(a.baseline_source)
    cand_text = statement_text(a.candidate_source)
    diff_at = None
    if base_text != cand_text:
        for i, (x, y) in enumerate(zip(base_text, cand_text)):
            if x != y:
                diff_at = i
                break
        if diff_at is None:
            diff_at = min(len(base_text), len(cand_text))
    result["statement"] = {
        "baseline_text": base_text,
        "candidate_text": cand_text,
        "baseline_chars": len(base_text),
        "candidate_chars": len(cand_text),
        "char_by_char_equal": base_text == cand_text,
        "first_difference_index": diff_at,
        "baseline_sha256": sha256_bytes(base_text.encode()),
        "candidate_sha256": sha256_bytes(cand_text.encode()),
        "text_source": "verbatim source text from 'theorem stage_source_trace (' to ' := by' in each DataTraceB.lean",
    }
    result["statement"]["export_type_hash_equal"] = (
        base_info["target_type_structural_sha256"] == cand_info["target_type_structural_sha256"]
    )
    if not result["statement"]["char_by_char_equal"]:
        result["verdict"] = "STATEMENT_CHANGED_MEASUREMENT_INVALID"
        (out / "results.json").write_text(json.dumps(result, indent=2) + "\n")
        print("FAIL: theorem type text differs; measurement invalid")
        return 3

    # ---- 4. measurements, same binary/config/cap/timeout ----
    result["measurements"] = {}
    for side, export in (("baseline", a.baseline_export), ("candidate", a.candidate_export)):
        cfg = out / f"config-{side}.json"
        m = run_checker(a.nanoda, cfg, out / f"nanoda-{side}.log", a.cap_mib, a.timeout_seconds)
        m["export_sha256"] = sha256_file(export)
        m["export_bytes"] = export.stat().st_size
        result["measurements"][side] = m

    # ---- 5. negative control on the candidate export ----
    ctl = out / "control-illtyped.export"
    make_illtyped_control(a.candidate_export, ctl)
    ctl_info = inspect_export(ctl)
    statement_preserved = ctl_info["target_type_structural_sha256"] == cand_info["target_type_structural_sha256"]
    cfg_ctl = out / "config-control.json"
    cfg_ctl.write_text(json.dumps(nanoda_config(ctl), indent=2) + "\n")
    ctl_m = run_checker(a.nanoda, cfg_ctl, out / "nanoda-control.log", a.cap_mib, a.timeout_seconds)
    control = {
        "mutation": "final target theorem record: proof value := the theorem's own type expression (wrong lemma body); all other bytes identical",
        "statement_hash_preserved": statement_preserved,
        "control_export_bytes": ctl_info["export_bytes"],
        "control_export_sha256": ctl_info["export_sha256"],
        "checker_exit_code": ctl_m["exit_code"],
        "checker_outcome": ctl_m["outcome"],
        "checker_accepted_control": ctl_m["accepted"],
        "diagnostic_tail": ctl_m["diagnostic_tail"],
        "wall_seconds": ctl_m["wall_seconds"],
        "peak_rss_kib": ctl_m["peak_rss_kib"],
        "rejected": ctl_m["exit_code"] != 0 and ctl_m["outcome"] != "TIMED_OUT_NOT_VERDICT",
    }
    result["negative_control"] = control

    # ---- 6. verdict ----
    cand_acc = result["measurements"]["candidate"]["accepted"]
    base_acc = result["measurements"]["baseline"]["accepted"]
    if not control["rejected"]:
        verdict = "CONTROL_PASSED_MEASUREMENT_DISCARDED"
    elif not statement_preserved:
        verdict = "CONTROL_STATEMENT_CHANGED_MEASUREMENT_DISCARDED"
    elif not cand_acc:
        verdict = "CANDIDATE_NOT_ACCEPTED_UNDER_CONFIGURATION"
    elif base_acc:
        verdict = "BOTH_ACCEPTED_COMPARISON_VALID"
    else:
        verdict = "BASELINE_RESOURCE_ABORT_CANDIDATE_ACCEPTED_ISOLATED_ONLY"
    result["verdict"] = verdict
    (out / "results.json").write_text(json.dumps(result, indent=2) + "\n")

    # ---- 7. print a short table ----
    def fmt(m):
        return (f"{m['outcome']} exit={m['exit_code']} wall={m['wall_seconds']}s "
                f"peak_rss={m['peak_rss_kib']} KiB bytes={m['export_bytes']} sha256={m['export_sha256'][:16]}...")
    print("baseline :", fmt(result["measurements"]["baseline"]))
    print("candidate:", fmt(result["measurements"]["candidate"]))
    print("statement text equal:", result["statement"]["char_by_char_equal"], "| export type hash equal:", result["statement"]["export_type_hash_equal"])
    print("control  : exit=%s rejected=%s statement_preserved=%s" % (control["checker_exit_code"], control["rejected"], statement_preserved))
    print("verdict  :", verdict)
    if verdict in ("CONTROL_PASSED_MEASUREMENT_DISCARDED", "CONTROL_STATEMENT_CHANGED_MEASUREMENT_DISCARDED"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
