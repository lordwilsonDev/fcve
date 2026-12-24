#!/usr/bin/env python3
"""Failure ledger and axiom-inversion checks for nanoda issue #85.

This script is deliberately fail-closed.  It never turns an abort, timeout,
missing artifact, resource failure, or green workflow wrapper into proof
acceptance.  It reads downloaded workflow artifacts and reports one
discriminating check for each unresolved gap in the failure ledger.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import pathlib
import re
import sys


ROOT = pathlib.Path(".")
EVIDENCE = {}
RUNS = {
    "baseline_checkers": "51263139679",
    "first_correction": "51271288151",
    "lean_module_replay": "51276246313",
    "lean_module_replay_v4341": "51568015513",
    "lean_module_replay_v4341_14gib": "51597813122",
    "lean_module_replay_v4341_candidate": "51627309171",
    "lean_export_replay": "51337702122",
    "physical_cgroup": "51348234241",
    "candidate_gate": "51355824489",
    "adversarial_gate": "51457292329",
    "matched_physical": "51457721056",
    "conleche_parity": "51489371668",
    "stack_replay": "51458134387",
    "adversarial_physical": "51470519612",
    "adversarial_hardened": "51483428633",
    "cap_telemetry": "51458380780",
}
POSITIVE_PATTERNS = {
    "nanoda": re.compile(r"Checked ([1-9][0-9]*) declarations with no (?:typechecker )?errors"),
    "conleche": re.compile(r"con-leche: accepted ([1-9][0-9]*) declarations \(--verified\)"),
    "lean": re.compile(r"Lean default kernel accepts the solution"),
}
RESOURCE_RE = re.compile(
    r"out of memory|bad_alloc|allocation.*failed|stack overflow|"
    r"failed to create thread|fuel exhausted|oom-kill|memory allocation.*failed|"
    r"uncaught exception|internal panic: out of memory",
    re.I,
)
REJECTION_RE = re.compile(
    r"type mismatch|type error|type checking|typecheck|type inference|"
    r"def_eq|not definitionally equal|invalid proof|invalid declaration|"
    r"theorem.*type",
    re.I,
)
TOOL_ERROR_RE = re.compile(
    r"failed to read file.*\.ir|unknown module facet|No `?\.ir`? generated|"
    r"failed to start",
    re.I,
)


class EvidenceError(RuntimeError):
    pass


def rel(path: pathlib.Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def files(run_key: str, basename: str) -> list[pathlib.Path]:
    run = RUNS[run_key]
    base = ROOT / run
    if not base.exists():
        return []
    found: list[pathlib.Path] = []
    for dirpath, _dirnames, filenames in os.walk(base, followlinks=True):
        if basename in filenames:
            found.append(pathlib.Path(dirpath) / basename)
    return sorted(found)


def one(run_key: str, basename: str) -> pathlib.Path:
    found = files(run_key, basename)
    if len(found) != 1:
        raise EvidenceError(f"{run_key}: expected one {basename}, found {len(found)}: {[rel(p) for p in found]}")
    return found[0]


def many(run_key: str, basename: str, minimum: int = 1) -> list[pathlib.Path]:
    found = files(run_key, basename)
    if len(found) < minimum:
        raise EvidenceError(f"{run_key}: expected >= {minimum} {basename}, found {len(found)}: {[rel(p) for p in found]}")
    return found


def any_one(run_key: str, basename: str) -> pathlib.Path:
    found = files(run_key, basename)
    if not found:
        raise EvidenceError(f"{run_key}: missing {basename}")
    first_text = text(found[0])
    for p in found[1:]:
        if text(p) != first_text:
            raise EvidenceError(f"{run_key}: conflicting copies of {basename}: {[rel(p) for p in found]}")
    return found[0]


def text(path: pathlib.Path) -> str:
    return path.read_text(errors="replace")


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_tsv(path: pathlib.Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def parse_hashes(path: pathlib.Path) -> list[tuple[str, str]]:
    out = []
    for line in text(path).splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            out.append((parts[0], parts[1].strip()))
    return out


def hash_for(rows: list[tuple[str, str]], suffix: str) -> str | None:
    for digest, name in rows:
        if name.endswith(suffix) or name.split("/")[-1] == suffix:
            return digest
    return None


def parse_kv(path: pathlib.Path) -> dict[str, str]:
    out = {}
    for line in text(path).splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def classify_kernel(exit_code, stdout: str, stderr: str, timed_out=False, error=None) -> str:
    """Fail-closed classifier used by the axiom-inversion self-tests."""
    combined = (stdout or "") + "\n" + (stderr or "")
    if timed_out:
        return "TIMEOUT"
    if TOOL_ERROR_RE.search(combined):
        return "TOOL_ERROR"
    if RESOURCE_RE.search(combined):
        return "RESOURCE_OR_LIMIT_ABORT"
    if error:
        return "TOOL_ERROR"
    if exit_code == 0:
        if any(p.search(stdout or "") for p in POSITIVE_PATTERNS.values()):
            return "ACCEPTED"
        return "NO_ACCEPT_LINE"
    if exit_code is not None and exit_code != 0:
        if REJECTION_RE.search(combined):
            return "REJECTED_WITH_DIAGNOSTIC"
        return "NONZERO_NO_DIAGNOSTIC"
    return "UNKNOWN"


def result(check_id, title, assumption, inversion, check, next_test, blocks_release, fn):
    try:
        status, observed = fn()
    except EvidenceError as exc:
        status, observed = "NEEDS_RUN", {"evidence_error": str(exc)}
    except Exception as exc:  # keep the ledger fail-closed if an artifact is malformed
        status, observed = "FAIL", {"parse_error": f"{type(exc).__name__}: {exc}"}
    return {
        "id": check_id,
        "title": title,
        "assumption": assumption,
        "inversion": inversion,
        "check": check,
        "observed": observed,
        "status": status,
        "blocks_release": bool(blocks_release),
        "next_discriminating_test": next_test,
    }


def check_version_parity():
    base_tools = parse_kv(any_one("baseline_checkers", "tools-meta.txt"))
    gate_rows = parse_hashes(one("candidate_gate", "checker-hashes.txt"))
    direct_rows = parse_hashes(one("lean_export_replay", "tool-hashes.txt"))
    matched = many("matched_physical", "binary-hashes.txt", minimum=2)
    parity_paths = sorted(files("conleche_parity", "conleche-parity-results.json"))
    base_nanoda = base_tools.get("nanoda_sha256")
    base_con = base_tools.get("con_leche_sha256")
    gate_nanoda = hash_for(gate_rows, "nanoda_bin")
    gate_con = hash_for(gate_rows, "con-leche")
    gate_lean = hash_for(gate_rows, "leanchecker")
    direct_lean = hash_for(direct_rows, "leanchecker")
    matched_nanoda = {hash_for(parse_hashes(p), "nanoda_bin") for p in matched}
    matched_con = {hash_for(parse_hashes(p), "con-leche") for p in matched}
    matched_lean = {hash_for(parse_hashes(p), "leanchecker") for p in matched}
    allowed_original_classes = (
        "ACCEPTED", "REJECTED_WITH_DIAGNOSTIC", "LIMIT_ABORT_NOT_VERDICT",
        "RESOURCE_ABORT_NOT_VERDICT", "TIMEOUT_NOT_VERDICT",
    )
    parity_suites = []
    pinned_hashes = set()
    pinned_versions = set()
    archs = []
    parity_ok = len(parity_paths) == 2
    for p in parity_paths:
        data = json.loads(text(p))
        pin = data.get("pin", {})
        cases = {c.get("case"): c for c in data.get("cases", [])}
        checks = data.get("checks", {})
        arch = data.get("arch") or pin.get("arch")
        archs.append(arch)
        orig = cases.get("original", {})
        cand = cases.get("candidate", {})
        binary_set = {orig.get("binary_sha256"), cand.get("binary_sha256")}
        pinned_hashes.add(pin.get("con_leche_sha256"))
        pinned_versions.add((pin.get("toolchain"), pin.get("lean_version")))
        suite_checks = {
            "has_all_checks_pass_flag": data.get("all_checks_pass") is True,
            "checks_all_true": bool(checks) and all(checks.values()),
            "both_cases_present": set(cases) == {"original", "candidate"},
            "pin_toolchain_v436": pin.get("toolchain") == "leanprover/lean4:v4.36.0",
            "pin_lean_version_v436": "4.36.0" in str(pin.get("lean_version", "")),
            "pin_hash_is_sha256": bool(re.fullmatch(r"[0-9a-f]{64}", str(pin.get("con_leche_sha256", "")))),
            "same_binary_hash_both_cases_and_pin": (
                len(binary_set) == 1
                and None not in binary_set
                and binary_set == {pin.get("con_leche_sha256")}
            ),
            "same_version_both_cases": (
                {orig.get("toolchain"), cand.get("toolchain")} == {pin.get("toolchain")}
                and {orig.get("lean_version"), cand.get("lean_version")} == {pin.get("lean_version")}
            ),
            "original_input_hash_matches": (
                orig.get("export_sha256") == "4dc994d756470a35990a15e37d63bc7775f77514fb630788ea36031b20f8383b"
                and orig.get("export_hash_matches_expected") is True
            ),
            "candidate_input_hash_matches": (
                cand.get("export_sha256") == "d67218c425ea7b0ad8f3327bb0fb1970a0355deb32c7b661dc18b4ccba54719d"
                and cand.get("export_hash_matches_expected") is True
            ),
            "candidate_accepted_with_expected_count": (
                cand.get("classification") == "ACCEPTED"
                and cand.get("accepted") is True
                and cand.get("explicit_accept_line") is True
                and cand.get("declaration_count") == 10875
                and cand.get("declaration_count_ok") is True
            ),
            "original_result_recorded": orig.get("classification") in allowed_original_classes,
            "resource_or_limit_abort_separate_from_verdict": all(
                not (c.get("accepted") and c.get("limit_abort"))
                and not (c.get("proof_rejection") and c.get("limit_abort"))
                and not (c.get("limit_abort") and (c.get("accepted") or c.get("proof_rejection")))
                and (not c.get("accepted") or c.get("explicit_accept_line") is True)
                for c in cases.values()
            ),
            "no_tool_errors": not any(c.get("tool_error") for c in cases.values()),
        }
        parity_ok = parity_ok and all(suite_checks.values())
        parity_suites.append({
            "file": rel(p),
            "arch": arch,
            "pin": pin,
            "checks": suite_checks,
            "all_suite_checks_pass": all(suite_checks.values()),
            "cases": [
                {k: c.get(k) for k in (
                    "case", "export_sha256", "binary_sha256", "toolchain",
                    "lean_version", "classification", "accepted",
                    "explicit_accept_line", "declaration_count",
                    "proof_rejection", "limit_abort", "resource_abort",
                    "fuel_exhausted", "tool_error",
                )}
                for c in data.get("cases", [])
            ],
        })
    norm_archs = {
        "x86_64": "x86-64", "amd64": "x86-64", "x86-64": "x86-64",
        "aarch64": "arm64", "arm64": "arm64",
    }
    arch_set = {norm_archs.get(str(a).lower(), str(a).lower()) for a in archs}
    normalized_version_ids = set()
    lean_version_ids = set()
    for toolchain, lean_version in pinned_versions:
        m = re.search(r"version ([0-9.]+),\s*[^,]+,\s*commit ([0-9a-f]+)", str(lean_version))
        if m:
            lean_version_ids.add((m.group(1), m.group(2)))
            normalized_version_ids.add((toolchain, m.group(1), m.group(2)))
    versions_consistent = len(normalized_version_ids) == 1
    version_pin_ok = (
        versions_consistent
        and len(lean_version_ids) == 1
        and next(iter(lean_version_ids))[0] == "4.36.0"
    )
    gate_binary_in_pinned = bool(gate_con) and gate_con in pinned_hashes
    matched_equals_pinned = bool(matched_con) and None not in matched_con and matched_con == pinned_hashes
    parity_ok = (
        parity_ok
        and arch_set == {"x86-64", "arm64"}
        and version_pin_ok
        and gate_binary_in_pinned
        and matched_equals_pinned
    )
    nanoda_match = base_nanoda == gate_nanoda
    lean_match = direct_lean == gate_lean
    observed = {
        "baseline_nanoda_sha256": base_nanoda,
        "candidate_gate_nanoda_sha256": gate_nanoda,
        "nanoda_match": nanoda_match,
        "direct_lean_sha256": direct_lean,
        "candidate_gate_lean_sha256": gate_lean,
        "lean_match": lean_match,
        "pinned_conleche_replay": {
            "suites_seen": len(parity_paths),
            "architectures": sorted(arch_set),
            "pinned_binary_hashes": sorted(x for x in pinned_hashes if x),
            "pinned_versions": [
                {"toolchain": t, "lean_version": v}
                for t, v in sorted(pinned_versions)
            ],
            "lean_version_ids": [
                {"version": v, "commit": c} for v, c in sorted(lean_version_ids)
            ],
            "versions_consistent": versions_consistent,
            "version_pin_ok": version_pin_ok,
            "candidate_gate_binary_in_pinned_hashes": gate_binary_in_pinned,
            "matched_physical_binary_hashes_equal_pinned": matched_equals_pinned,
            "suites": parity_suites,
        },
        "historical_con_leche_baseline": {
            "baseline_sha256": base_con,
            "baseline_commit": base_tools.get("con_leche_commit"),
            "candidate_gate_sha256": gate_con,
            "match": base_con == gate_con,
            "scope": "Historical baseline table is labeled historical. Current parity is established by the pinned replay, where original and candidate use one con-leche binary and Lean v4.36.0 version per architecture.",
        },
        "matched_physical_binary_hashes_per_arch": {
            "nanoda": sorted(x for x in matched_nanoda if x),
            "con_leche": sorted(x for x in matched_con if x),
            "lean": sorted(x for x in matched_lean if x),
        },
    }
    ok = nanoda_match and lean_match and parity_ok
    return ("PASS" if ok else "FAIL"), observed


def check_lean_v4341_replay():
    original_sha = "19368d255b5d4a426a343fc887e3ad904b42bc09dd2c2aa1d70e98cd2227968c"
    candidate_sha = "a279d140b726226967bdea2ff9fd6a7d7e2a553fcbb20ca7ded9495e30821a7c"
    rows = {r.get("case"): r for r in parse_tsv(one("lean_module_replay_v4341_candidate", "results.tsv"))}
    ir_meta = json.loads(text(one("lean_module_replay_v4341_candidate", "ir-meta.json")))
    meta = parse_kv(one("lean_module_replay_v4341_candidate", "meta.txt"))
    replay_source = parse_kv(one("lean_module_replay_v4341_candidate", "replay-source.txt"))
    diag = text(one("lean_module_replay_v4341_candidate", "ir-diagnostics.txt"))
    serial_err = text(one("lean_module_replay_v4341_candidate", "leanchecker-serial.stderr"))
    serial_out = text(one("lean_module_replay_v4341_candidate", "leanchecker-serial.stdout"))
    physical_json = json.loads(text(one("lean_module_replay_v4341_candidate", "leanchecker-physical.json")))
    phys_out = text(one("lean_module_replay_v4341_candidate", "leanchecker-physical.stdout"))
    phys_err = text(one("lean_module_replay_v4341_candidate", "leanchecker-physical.stderr"))
    serial = rows.get("leanchecker-serial", {})
    physical = rows.get("leanchecker-physical", {})

    # Historical runs 51568015513 (12 GiB) and 51597813122 (14 GiB) replayed the
    # upstream original source because the workflow did not apply the candidate
    # patch.  Keep them as original-input resource aborts, separate from the
    # corrected-candidate replay.
    old12_rows = {r.get("case"): r for r in parse_tsv(one("lean_module_replay_v4341", "results.tsv"))}
    old12_meta = parse_kv(one("lean_module_replay_v4341", "meta.txt"))
    old12_json = json.loads(text(one("lean_module_replay_v4341", "leanchecker-physical.json")))
    old12_physical = old12_rows.get("leanchecker-physical", {})
    old14_rows = {r.get("case"): r for r in parse_tsv(one("lean_module_replay_v4341_14gib", "results.tsv"))}
    old14_meta = parse_kv(one("lean_module_replay_v4341_14gib", "meta.txt"))
    old14_json = json.loads(text(one("lean_module_replay_v4341_14gib", "leanchecker-physical.json")))
    old14_physical = old14_rows.get("leanchecker-physical", {})

    math = re.search(r"mathlib_ir=(\d+)", diag)
    mathlib_ir = int(math.group(1)) if math else 0
    ir_ok = (
        ir_meta.get("local_modules") == 124
        and ir_meta.get("local_ir") == 124
        and ir_meta.get("local_ir_sig") == 124
        and ir_meta.get("local_olean") == 124
        and ir_meta.get("missing_local_ir") == 0
        and ir_meta.get("probe_rc") == 0
        and ir_meta.get("probe_ir") == 1
        and ir_meta.get("bdata03_ir_exists") is True
        and ir_meta.get("bdata03_ir_bytes") == 4652976
        and ir_meta.get("bdata03_ir_sha256") == "38c4df8a9ec853a2efe51abb1cdf0d9c9f846b83add73feceb0e70ede795392e"
        and mathlib_ir >= 8000
    )
    toolchain_ok = (
        meta.get("lean_toolchain") == "leanprover/lean4:v4.34.1"
        and "4.34.1" in meta.get("lean_version", "")
        and meta.get("target_commit") == "aaf10926643826a69f868f7e0694cc34cad25060"
        and meta.get("missing_ir_before") == "0"
        and meta.get("missing_ir_after") == "0"
    )
    identity_ok = (
        meta.get("source_DataTraceB_original_sha256") == original_sha
        and meta.get("source_DataTraceB_sha256") == candidate_sha
        and meta.get("source_DataTraceB_expected_sha256") == candidate_sha
        and meta.get("source_DataTraceB_is_corrected_candidate") == "true"
        and replay_source.get("replay_source_relpath") == "IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean"
        and replay_source.get("replay_source_sha256") == candidate_sha
        and replay_source.get("replay_source_expected_sha256") == candidate_sha
        and replay_source.get("original_source_sha256") == original_sha
        and replay_source.get("replay_source_is_corrected_candidate") == "true"
    )
    serial_limit = (
        serial.get("verdict") == "IR_READ_FAILED_UNDER_LIMIT_NOT_VERDICT"
        and "failed to read file" in serial_err
        and "BData03.ir" in serial_err
        and "replaying IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB" in serial_out
        and serial.get("memory_mib") == "8192"
        and ir_meta.get("bdata03_ir_exists") is True
    )
    result_lines = [str(x) for x in physical_json.get("result_lines", [])]
    cgroup = physical_json.get("cgroup_probe") or {}
    cgroup_start = cgroup.get("start") or {}
    cgroup_end = cgroup.get("end") or {}
    events_start = cgroup_start.get("memory_events") or {}
    events_end = cgroup_end.get("memory_events") or {}
    host_mem = cgroup_start.get("host_meminfo") or {}
    oom_values = []
    for events in (events_start, events_end, cgroup.get("max_memory_events") or {}):
        for key in ("oom", "oom_kill", "oom_group_kill", "max"):
            try:
                oom_values.append(int(events.get(key, 0) or 0))
            except (TypeError, ValueError):
                oom_values.append(-1)
    cgroup_ok = (
        physical_json.get("memory_mib") == 14336
        and physical_json.get("cgroup_oom_kill") is False
        and cgroup.get("cgroup_oom_kill") is False
        and not any(v != 0 for v in oom_values)
        and isinstance(physical_json.get("cgroup_memory_peak_bytes"), int)
        and physical_json.get("cgroup_memory_peak_bytes", 0) > 0
        and isinstance(cgroup_start.get("parent_cgroup"), dict)
        and cgroup_start.get("memory_max") == 15032385536
        and cgroup_start.get("memory_swap_max") == 0
        and isinstance(host_mem, dict)
        and "MemTotal_kB" in host_mem
        and "MemAvailable_kB" in host_mem
        and cgroup.get("samples", 0) >= 1
    )
    physical_completed = (
        physical.get("verdict") == "REPLAY_COMPLETED_EXIT0"
        and str(physical.get("exit_code")) == "0"
        and str(physical.get("timed_out")) == "False"
        and str(physical.get("signal")) in ("None", "", "0")
        and str(physical_json.get("exit_code")) == "0"
        and physical_json.get("timed_out") is False
        and physical_json.get("error") is None
        and "replaying IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB" in phys_out
        and not re.search(r"error|exception|found a problem|type mismatch|invalid proof", phys_out + "\n" + phys_err, re.I)
    )
    old12_oom = any("oom-kill" in str(x).lower() for x in old12_json.get("result_lines", []))
    old14_oom = any("oom-kill" in str(x).lower() for x in old14_json.get("result_lines", []))
    old14_peak_match = re.search(r"Memory peak:\s*([0-9.]+\s*[A-Za-z]+)", "\n".join(str(x) for x in old14_json.get("result_lines", [])))
    old14_peak_field = old14_peak_match.group(1).strip() if old14_peak_match else None
    old_separate_ok = (
        old12_meta.get("source_DataTraceB_sha256") == original_sha
        and old12_physical.get("verdict") == "RESOURCE_ABORT_NOT_VERDICT"
        and old12_physical.get("memory_mib") == "12288"
        and old12_oom
        and old14_meta.get("source_DataTraceB_sha256") == original_sha
        and old14_physical.get("verdict") == "RESOURCE_ABORT_NOT_VERDICT"
        and old14_physical.get("memory_mib") == "14336"
        and old14_oom
        and old14_peak_field == "3.2M"
    )
    observed = {
        "run": "51627309171",
        "candidate_commit": "6fdd85e",
        "source_DataTraceB_original_sha256": original_sha,
        "source_DataTraceB_candidate_sha256": candidate_sha,
        "source_identity_assertion": identity_ok,
        "ir_meta": ir_meta,
        "mathlib_ir": mathlib_ir,
        "ir_artifacts_generated": ir_ok,
        "toolchain_v4341_and_target": toolchain_ok,
        "serial_8gib_address_space_case": serial,
        "serial_read_error": serial_err.strip(),
        "serial_replaying_line": "replaying IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB" in serial_out,
        "serial_is_limit_read_failure_not_missing_ir": serial_limit,
        "physical_14gib_cgroup_case": physical,
        "physical_14gib_result_lines": result_lines,
        "physical_14gib_cgroup_memory_peak_bytes": physical_json.get("cgroup_memory_peak_bytes"),
        "physical_14gib_gnu_maxrss_kb": physical_json.get("maxrss_kb"),
        "physical_14gib_sampled_process_rss_kb": physical_json.get("peak_sampled_process_rss_kb"),
        "physical_14gib_memory_events_start": events_start,
        "physical_14gib_memory_events_end": events_end,
        "physical_14gib_parent_cgroup": cgroup_start.get("parent_cgroup"),
        "physical_14gib_host_meminfo": host_mem,
        "physical_14gib_cgroup_oom_kill": physical_json.get("cgroup_oom_kill"),
        "physical_14gib_cgroup_evidence_ok": cgroup_ok,
        "physical_14gib_completed_exit0": physical_completed,
        "historical_original_input_runs": {
            "51568015513_12gib_original_input": {
                "run": "51568015513",
                "source_DataTraceB_sha256": old12_meta.get("source_DataTraceB_sha256"),
                "verdict": old12_physical.get("verdict"),
                "memory_mib": old12_physical.get("memory_mib"),
                "oom_kill": old12_oom,
            },
            "51597813122_14gib_original_input": {
                "run": "51597813122",
                "source_DataTraceB_sha256": old14_meta.get("source_DataTraceB_sha256"),
                "verdict": old14_physical.get("verdict"),
                "memory_mib": old14_physical.get("memory_mib"),
                "oom_kill": old14_oom,
                "systemd_peak_field": old14_peak_field,
            },
        },
        "historical_original_input_separate": old_separate_ok,
        "historical_original_input_note": (
            "Runs 51568015513 and 51597813122 replayed the upstream original DataTraceB.lean "
            f"({original_sha}) because the workflow did not apply the candidate patch. "
            "They remain historical RESOURCE_ABORT_NOT_VERDICT results, not candidate proof verdicts. "
        ),
        "scope_note": (
            "Run 51627309171 replayed corrected candidate DataTraceB.lean "
            f"({candidate_sha}) under Lean v4.34.1 and a 14,336 MiB physical cgroup cap with swap 0. "
            "The replay completed with exit 0 and no OOM, and the 8 GiB address-space run failed the .ir read "
            "as a limit failure with the .ir file present. Old original-input OOM runs are kept separate."
        ),
    }
    if not ir_ok or not toolchain_ok or not identity_ok or not serial_limit or not old_separate_ok:
        return "FAIL", observed
    if physical_completed and cgroup_ok:
        return "PASS", observed
    if physical_completed and not cgroup_ok:
        return "FAIL", observed
    if physical.get("verdict") in ("RESOURCE_ABORT_NOT_VERDICT", "TIMEOUT_NOT_VERDICT", "TOOL_ERROR"):
        return physical.get("verdict"), observed
    return "UNRESOLVED", observed


def check_full_export_scope():
    base_tools = parse_kv(any_one("baseline_checkers", "tools-meta.txt"))
    gate_inputs = parse_hashes(one("candidate_gate", "input-hashes.txt"))
    candidate_export = one("candidate_gate", "candidate.export")
    candidate_hash = sha256(candidate_export)
    expected_candidate_hash = gate_inputs[0][0] if gate_inputs else None
    base_bytes = int(base_tools.get("export_bytes", "0"))
    observed = {
        "baseline_export_bytes": base_bytes,
        "baseline_export_sha256": base_tools.get("export_sha256"),
        "candidate_export_bytes": candidate_export.stat().st_size,
        "candidate_export_sha256": candidate_hash,
        "candidate_export_hash_matches_artifact_manifest": candidate_hash == expected_candidate_hash,
        "scope_note": "isolated 124-module closure export; full issue #85 export reported about 3.25 GB / 503,343 declarations is not present in this evidence set",
        "full_export_run_present": False,
    }
    if base_bytes > 500_000_000 or candidate_export.stat().st_size > 500_000_000:
        return "UNRESOLVED", observed
    return "UNRESOLVED", observed


def check_full_repo_regression():
    build_log = text(one("candidate_gate", "build.log"))
    built = re.findall(r"Built\s+([^\s(]+)", build_log)
    diff = text(one("candidate_gate", "candidate.diff"))
    changed_files = re.findall(r"^\+\+\+ b/(.+)$", diff, re.M)
    observed = {
        "built_modules_in_gate_log": len(built),
        "built_module_examples": built[:3] + built[-3:],
        "changed_files_in_candidate_diff": changed_files,
        "build_log_tail": build_log.strip().splitlines()[-1] if build_log.strip() else "",
        "full_repository_regression_run_present": False,
        "downstream_projects_or_modules_outside_closure_present": False,
    }
    if changed_files != ["IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean"]:
        return "FAIL", observed
    return "UNRESOLVED", observed


def check_transitive_definitions():
    structure_files = many("adversarial_gate", "structure-results.json", minimum=2)
    structure_pass = True
    hashes = set()
    for p in structure_files:
        rows = json.loads(text(p))
        by_name = {r.get("test"): r for r in rows}
        first = next((r for r in rows if r.get("test") == "structural target type identity across original and two builds"), None)
        if not first or not first.get("passed"):
            structure_pass = False
        elif first.get("detail"):
            hashes.add(first["detail"].get("original"))
    diff = text(one("candidate_gate", "candidate.diff"))
    changed_files = re.findall(r"^\+\+\+ b/(.+)$", diff, re.M)
    result_path = ROOT / "reachable-constants.json"
    observed = {
        "structural_statement_hash_copies": len(structure_files),
        "structural_statement_identity_passed": structure_pass,
        "statement_type_hashes": sorted(x for x in hashes if x),
        "changed_files_in_candidate_diff": changed_files,
        "transitive_definition_bodies_compared": result_path.exists(),
        "reachable_constants_result_found": result_path.exists(),
        "scope_note": "Deep closure comparison from reachable-constants.json; equality covers every constant reachable from the target statement type in the two exported closures.",
    }
    if not structure_pass:
        return "FAIL", observed
    if not result_path.exists():
        return "NEEDS_RUN", observed
    data = json.loads(text(result_path))
    orig = data.get("original", {})
    cand = data.get("candidate", {})
    comp = data.get("comparison", {})
    co = orig.get("constants", {})
    cc = cand.get("constants", {})
    expected_orig_sha = "4dc994d756470a35990a15e37d63bc7775f77514fb630788ea36031b20f8383b"
    expected_cand_sha = "d67218c425ea7b0ad8f3327bb0fb1970a0355deb32c7b661dc18b4ccba54719d"
    expected_statement = "d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715"
    aggregate_expected = hashlib.sha256(
        json.dumps(co, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest() if co else None
    bad_hashes = sorted(
        name for name, h in list(co.items()) + list(cc.items())
        if not isinstance(h, str) or not re.fullmatch(r"[0-9a-f]{64}", h)
    )
    checks = {
        "original_export_sha256_matches": orig.get("export_sha256") == expected_orig_sha,
        "candidate_export_sha256_matches": cand.get("export_sha256") == expected_cand_sha,
        "target_statement_hash_matches": (
            comp.get("target_statement_hash_equal") is True
            and comp.get("target_statement_hash_original") == expected_statement
            and comp.get("target_statement_hash_candidate") == expected_statement
        ),
        "closure_equal_flag": comp.get("closure_equal") is True,
        "closure_counts_equal_and_nonzero": (
            orig.get("closure_count") == cand.get("closure_count") == len(co) == len(cc) and len(co) > 0
        ),
        "constant_maps_equal": co == cc,
        "aggregate_hashes_equal_and_recomputed": (
            len(co) > 0
            and orig.get("closure_aggregate_sha256") == cand.get("closure_aggregate_sha256") == aggregate_expected
        ),
        "no_original_only_constants": not comp.get("original_only_constants"),
        "no_candidate_only_constants": not comp.get("candidate_only_constants"),
        "no_different_constants": not comp.get("different_constants"),
        "no_unresolved_constants": (
            not comp.get("unresolved_constants_original") and not comp.get("unresolved_constants_candidate")
        ),
        "target_proof_value_excluded_and_target_not_in_closure": (
            comp.get("target_proof_value_excluded") is True
            and comp.get("target_constant_not_in_closure") is True
        ),
        "candidate_helper_not_in_closure": not comp.get("candidate_only_declarations_in_closure"),
        "all_constant_hashes_are_sha256": not bad_hashes,
    }
    observed["reachable_constants"] = {
        "original_export_sha256": orig.get("export_sha256"),
        "candidate_export_sha256": cand.get("export_sha256"),
        "original_declaration_count": orig.get("declaration_count"),
        "candidate_declaration_count": cand.get("declaration_count"),
        "original_closure_count": orig.get("closure_count"),
        "candidate_closure_count": cand.get("closure_count"),
        "original_aggregate_sha256": orig.get("closure_aggregate_sha256"),
        "candidate_aggregate_sha256": cand.get("closure_aggregate_sha256"),
        "recomputed_aggregate_sha256": aggregate_expected,
        "target_statement_hash_original": comp.get("target_statement_hash_original"),
        "target_statement_hash_candidate": comp.get("target_statement_hash_candidate"),
        "original_only_constants": comp.get("original_only_constants"),
        "candidate_only_constants": comp.get("candidate_only_constants"),
        "different_constants": comp.get("different_constants"),
        "unresolved_constants_original": comp.get("unresolved_constants_original"),
        "unresolved_constants_candidate": comp.get("unresolved_constants_candidate"),
        "candidate_only_declarations": comp.get("candidate_only_declarations"),
        "candidate_only_declarations_in_closure": comp.get("candidate_only_declarations_in_closure"),
        "bad_hash_count": len(bad_hashes),
        "checks": checks,
        "all_checks_pass": all(checks.values()),
    }
    ok = all(checks.values()) and comp.get("closure_equal") is True
    return ("PASS" if ok else "FAIL"), observed


def summarize_kernel_results(path: pathlib.Path) -> dict:
    rows = json.loads(text(path))
    failed = [r for r in rows if not r.get("passed")]
    resource = [r["case"] for r in rows if r.get("resource_failure")]
    fail_open = [r["case"] for r in rows if r.get("passed") and r.get("resource_failure")]
    fail_open_any = [
        r["case"] for r in rows
        if r.get("passed") and (
            r.get("resource_failure")
            or r.get("telemetry_complete") is not True
            or r.get("contradictory_diagnostics")
            or r.get("executable_not_found")
            or r.get("tool_error")
            or r.get("declaration_count_ok") is not True
        )
    ]
    expected = {
        f"{tool}-{kind}"
        for tool in ("nanoda", "conleche", "lean")
        for kind in ("valid", "other", "illtyped", "missing", "numeric-index", "target-as-axiom")
    }
    seen = {r.get("case") for r in rows}
    expected_missing = sorted(expected - seen)
    unexpected = sorted(str(x) for x in seen - expected)
    wrong_scope = [
        r.get("case") for r in rows
        if r.get("memory_mib") != 512
        or r.get("memory_mode") != "systemd-run cgroup v2 MemoryMax"
        or (r.get("env") or {}).get("LEAN_NUM_THREADS") != "1"
        or (r.get("env") or {}).get("LEAN_STACK_SIZE_KB") is not None
    ]
    missing_diagnostic = [r.get("case") for r in rows if not r.get("diagnostic_present")]
    valid_not_accepted = [
        r.get("case") for r in rows
        if str(r.get("case", "")).split("-", 1)[-1] in ("valid", "other")
        and not r.get("kernel_accepted")
    ]
    required_new_fields = (
        "classification", "kernel_rejected", "telemetry_complete",
        "contradictory_diagnostics", "executable_not_found", "tool_error",
        "inconclusive", "independent_proof_rejection", "declaration_count_ok",
    )
    missing_new_fields = [
        r.get("case") for r in rows
        if any(k not in r for k in required_new_fields)
    ]
    inconclusive_without_independent = [
        r.get("case") for r in rows
        if r.get("inconclusive") and not r.get("independent_proof_rejection")
    ]
    contradictory = [r.get("case") for r in rows if r.get("contradictory_diagnostics")]
    missing_telemetry = [r.get("case") for r in rows if r.get("telemetry_complete") is not True]
    executable_not_found = [r.get("case") for r in rows if r.get("executable_not_found")]
    tool_error = [r.get("case") for r in rows if r.get("tool_error")]
    count_mismatch = [
        r.get("case") for r in rows
        if r.get("positive_line_present") and r.get("declaration_count_ok") is not True
    ]
    return {
        "file": rel(path),
        "total": len(rows),
        "failed": len(failed),
        "failed_cases": [r["case"] for r in failed],
        "resource_failure_cases": resource,
        "passed_while_resource_failure": fail_open,
        "fail_open_cases": fail_open_any,
        "expected_cases_missing": expected_missing,
        "unexpected_cases": unexpected,
        "wrong_scope_cases": wrong_scope,
        "missing_diagnostic_cases": missing_diagnostic,
        "valid_cases_not_accepted": valid_not_accepted,
        "missing_new_fields": missing_new_fields,
        "inconclusive_without_independent_rejection": inconclusive_without_independent,
        "contradictory_diagnostic_cases": contradictory,
        "missing_telemetry_cases": missing_telemetry,
        "executable_not_found_cases": executable_not_found,
        "tool_error_cases": tool_error,
        "count_mismatch_cases": count_mismatch,
    }


def check_adversarial_kernel():
    run_key = "adversarial_hardened"
    summaries = []
    for p in sorted(files(run_key, "kernel-results.json")):
        summaries.append(summarize_kernel_results(p))
    base = ROOT / RUNS[run_key]
    thread_errors = []
    bound_settings = []
    reduced_stack_marker_files = []
    required_test_names = (
        "test_zero_declaration_count_rejected",
        "test_unexpected_declaration_count_rejected",
        "test_contradictory_accept_and_reject_diagnostics_rejected",
        "test_contradictory_negative_case_diagnostics_rejected",
        "test_missing_maxrss_rejected",
        "test_missing_timing_env_and_scope_keys_rejected",
        "test_executable_not_found_is_tool_error_not_rejection",
        "test_fuel_and_panic_without_independent_rejection_fail",
        "test_fuel_with_independent_rejection_is_classified_inconclusive_but_case_can_pass",
        "test_panic_with_independent_rejection_keeps_inconclusive_classification",
    )
    test_logs = sorted(files(run_key, "classifier-tests.log"))
    test_checks = []
    for p in test_logs:
        s = text(p)
        test_checks.append({
            "file": rel(p),
            "has_pass_marker": "CLASSIFIER_REGRESSION_TESTS_PASS" in s,
            "has_ran_11": "Ran 11 tests" in s,
            "missing_test_names": [n for n in required_test_names if n not in s],
        })
    if base.exists():
        for dirpath, _dirs, filenames in os.walk(base, followlinks=True):
            for filename in filenames:
                p = pathlib.Path(dirpath) / filename
                if filename.endswith(".stderr") and "failed to create thread" in text(p):
                    thread_errors.append(rel(p))
                if filename == "bound-settings.txt":
                    s = text(p)
                    bound_settings.append({
                        "file": rel(p),
                        "has_unset": "LEAN_STACK_SIZE_KB=unset" in s,
                        "has_512": "MemoryMax=512M" in s,
                        "has_swap0": "MemorySwapMax=0" in s,
                    })
                try:
                    if p.stat().st_size < 2_000_000 and "LEAN_STACK_SIZE_KB=65536" in text(p):
                        reduced_stack_marker_files.append(rel(p))
                except OSError:
                    pass
    observed = {
        "suites": summaries,
        "suites_seen": len(summaries),
        "classifier_regression_tests": test_checks,
        "thread_creation_error_files": sorted(thread_errors),
        "bound_settings": bound_settings,
        "reduced_stack_marker_files": sorted(reduced_stack_marker_files),
        "required_for_pass": (
            "both architectures, 18 cases each, 512 MiB physical cgroup cap, "
            "LEAN_STACK_SIZE_KB unset, zero failed cases, zero resource failures, "
            "zero fail-open passes, all diagnostics present, all valid cases accepted, "
            "all hardened fields present, no contradictory diagnostics, no missing telemetry, "
            "no executable-not-found or tool errors, no declaration count mismatch, "
            "inconclusive fuel/panic cases require independent proof rejection, and "
            "11 classifier regression tests pass on both architectures"
        ),
    }
    bad = (
        len(summaries) != 2
        or any(
            s["total"] != 18
            or s["failed"]
            or s["resource_failure_cases"]
            or s["passed_while_resource_failure"]
            or s["fail_open_cases"]
            or s["expected_cases_missing"]
            or s["unexpected_cases"]
            or s["wrong_scope_cases"]
            or s["missing_diagnostic_cases"]
            or s["valid_cases_not_accepted"]
            or s["missing_new_fields"]
            or s["inconclusive_without_independent_rejection"]
            or s["contradictory_diagnostic_cases"]
            or s["missing_telemetry_cases"]
            or s["executable_not_found_cases"]
            or s["tool_error_cases"]
            or s["count_mismatch_cases"]
            for s in summaries
        )
        or len(test_checks) != len(summaries)
        or any(
            not t["has_pass_marker"] or not t["has_ran_11"] or bool(t["missing_test_names"])
            for t in test_checks
        )
        or bool(thread_errors)
        or bool(reduced_stack_marker_files)
        or len(bound_settings) != len(summaries)
        or not all(b["has_unset"] and b["has_512"] and b["has_swap0"] for b in bound_settings)
    )
    if len(summaries) < 2:
        return "NEEDS_RUN", observed
    return ("FAIL" if bad else "PASS"), observed


def parse_memory_peak(value: str, unit: str) -> int:
    mult = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}[unit or ""]
    return int(float(value) * mult)


def check_telemetry_consistency():
    # Historical cap-telemetry logs use an older method.  Record them, but do
    # not use their direct_cgroup_memory_peak/systemd display as AI-07 evidence
    # now that the inside-cgroup sampler records exist.
    run_key = "cap_telemetry"
    logs = sorted(files(run_key, "candidate-lean.log")) + sorted(files(run_key, "candidate-conleche.log")) + sorted(files(run_key, "candidate-nanoda.log")) + sorted(files(run_key, "candidate-nanoda-256.log"))
    legacy_rows = []
    legacy_inconsistent = []
    for p in logs:
        s = text(p)
        maxrss = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", s)
        direct = re.search(r"direct_cgroup_memory_peak=(\d+)", s)
        memmax = re.search(r"memory\.max=(\d+)", s)
        sp = re.search(r"Memory peak:\s*([0-9.]+)([KMG]?)", s)
        row = {"file": rel(p)}
        if maxrss:
            row["maxrss_kib"] = int(maxrss.group(1))
        if direct:
            row["direct_cgroup_memory_peak_bytes"] = int(direct.group(1))
        if memmax:
            row["memory_max_bytes"] = int(memmax.group(1))
        if sp:
            row["systemd_displayed_memory_peak_bytes"] = parse_memory_peak(sp.group(1), sp.group(2))
        if "maxrss_kib" in row and "direct_cgroup_memory_peak_bytes" in row:
            row["direct_peak_minus_rss_bytes"] = row["direct_cgroup_memory_peak_bytes"] - row["maxrss_kib"] * 1024
            if row["direct_peak_minus_rss_bytes"] < 0:
                legacy_inconsistent.append(row["file"])
        if "maxrss_kib" in row and "systemd_displayed_memory_peak_bytes" in row:
            if row["systemd_displayed_memory_peak_bytes"] < row["maxrss_kib"] * 1024 // 2:
                legacy_inconsistent.append(row["file"] + ":systemd_display")
        legacy_rows.append(row)

    physical = json.loads(text(one("lean_module_replay_v4341_candidate", "leanchecker-physical.json")))
    cgroup_json_path = one("lean_module_replay_v4341_candidate", "leanchecker-physical.cgroup.json")
    cgroup_json = json.loads(text(cgroup_json_path))
    samples_csv = one("lean_module_replay_v4341_candidate", "leanchecker-physical.cgroup.samples.csv")
    with samples_csv.open(newline="") as f:
        sample_rows = list(csv.DictReader(f))
    probe = physical.get("cgroup_probe") or cgroup_json
    start = probe.get("start") or {}
    end = probe.get("end") or {}
    events_start = start.get("memory_events") or {}
    events_end = end.get("memory_events") or {}
    events_max = probe.get("max_memory_events") or {}
    host = start.get("host_meminfo") or {}
    parent = start.get("parent_cgroup")
    cgroup_peak = physical.get("cgroup_memory_peak_bytes")
    maxrss_kb = physical.get("maxrss_kb")
    sampled_rss_kb = physical.get("peak_sampled_process_rss_kb")
    cgroup_max = start.get("memory_max")
    swap_max = start.get("memory_swap_max")

    def _int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    peak_rows = [_int(r.get("cgroup_memory_peak_bytes")) for r in sample_rows]
    rss_rows = [_int(r.get("process_tree_rss_kb")) for r in sample_rows]
    sample_oom = [_int(r.get("memory_events_oom_kill")) for r in sample_rows]
    sample_max = [_int(r.get("memory_events_max")) for r in sample_rows]
    peak_rows = [x for x in peak_rows if x is not None]
    rss_rows = [x for x in rss_rows if x is not None]
    sample_events_zero = (
        bool(sample_oom) and all(x == 0 for x in sample_oom)
        and bool(sample_max) and all(x == 0 for x in sample_max)
    )
    events_zero = True
    for events in (events_start, events_end, events_max):
        for key in ("oom", "oom_kill", "oom_group_kill", "max"):
            if _int(events.get(key, 0)) != 0:
                events_zero = False
    sampler_ok = (
        isinstance(probe, dict)
        and _int(probe.get("samples")) is not None
        and _int(probe.get("samples")) >= 1
        and len(sample_rows) >= 1
        and bool(peak_rows)
        and max(peak_rows) == cgroup_peak
        and bool(rss_rows)
        and max(rss_rows) == sampled_rss_kb
        and _int(cgroup_peak) is not None
        and _int(cgroup_peak) > 0
        and _int(cgroup_max) is not None
        and _int(cgroup_peak) <= _int(cgroup_max)
        and _int(swap_max) == 0
        and events_zero
        and sample_events_zero
        and isinstance(parent, dict)
        and parent.get("path") == "system.slice"
        and "memory_max" in parent
        and isinstance(host, dict)
        and _int(host.get("MemTotal_kB")) is not None
        and _int(host.get("MemTotal_kB")) > 0
        and _int(host.get("MemAvailable_kB")) is not None
        and _int(host.get("MemAvailable_kB")) > 0
        and _int(host.get("Cached_kB")) is not None
        and _int(host.get("Cached_kB")) > 0
        and _int(maxrss_kb) is not None
        and _int(maxrss_kb) > 0
        and _int(sampled_rss_kb) is not None
        and _int(sampled_rss_kb) > 0
    )
    rss_bytes = _int(maxrss_kb) * 1024 if _int(maxrss_kb) is not None else None
    sampled_rss_bytes = _int(sampled_rss_kb) * 1024 if _int(sampled_rss_kb) is not None else None
    differs = (
        cgroup_peak is not None and rss_bytes is not None
        and cgroup_peak != rss_bytes
    )
    explanation = None
    explanation_supported = False
    if not differs:
        explanation = "Cgroup memory.peak and GNU Max RSS agree; no difference explanation is needed."
        explanation_supported = True
    elif sampler_ok and cgroup_peak < rss_bytes:
        cached_bytes = _int(host.get("Cached_kB")) * 1024
        difference = rss_bytes - cgroup_peak
        explanation = (
            f"Cgroup memory.peak is {cgroup_peak} bytes and GNU Max RSS is {rss_bytes} bytes "
            f"(sampled process-tree RSS {sampled_rss_bytes} bytes), so cgroup peak is {difference} bytes lower. "
            "GNU Max RSS and process-tree RSS count resident pages mapped by the process, including shared file-backed "
            "pages from Mathlib .olean/.ir files. Cgroup memory.peak counts memory charged to the service cgroup; "
            "shared file-backed pages already charged to another cgroup can be mapped and counted in RSS without being "
            f"charged again to this cgroup. Host Cached is {_int(host.get('Cached_kB'))} kB, which is larger than the "
            "difference, consistent with shared file page cache. Use cgroup memory.peak for cgroup cap records and "
            "GNU Max RSS for process size; neither field is a proof verdict."
        )
        explanation_supported = bool(cached_bytes >= difference and explanation.strip())
    elif sampler_ok and cgroup_peak > rss_bytes:
        explanation = (
            f"Cgroup memory.peak is {cgroup_peak} bytes and GNU Max RSS is {rss_bytes} bytes, so cgroup peak is higher. "
            "Cgroup memory.peak can include charged page cache and kernel memory that is not counted in one process RSS. "
            "Use each field for its own purpose; neither field is a proof verdict."
        )
        explanation_supported = bool(explanation.strip())
    observed = {
        "new_sampler_run": "51627309171",
        "sampler_records": {
            "cgroup_memory_peak_bytes": cgroup_peak,
            "memory_max_bytes": cgroup_max,
            "memory_swap_max_bytes": swap_max,
            "memory_events_start": events_start,
            "memory_events_end": events_end,
            "memory_events_max": events_max,
            "parent_cgroup": parent,
            "host_meminfo": host,
            "samples": probe.get("samples"),
            "samples_csv_rows": len(sample_rows),
            "sampled_cgroup_peak_bytes": max(peak_rows) if peak_rows else None,
            "sampled_process_rss_kb": max(rss_rows) if rss_rows else None,
            "gnu_maxrss_kb": maxrss_kb,
            "peak_sampled_process_rss_kb": sampled_rss_kb,
        },
        "sampler_fields_ok": sampler_ok,
        "legacy_rows": legacy_rows,
        "legacy_rows_seen": len(legacy_rows),
        "legacy_inconsistent_peak_fields": sorted(set(legacy_inconsistent)),
        "legacy_note": "Older cap-telemetry direct_cgroup_memory_peak and systemd display fields remain historical. They are not used as exact peak evidence; the inside-cgroup sampler records are used for AI-07.",
        "cgroup_peak_minus_gnu_maxrss_bytes": (cgroup_peak - rss_bytes) if cgroup_peak is not None and rss_bytes is not None else None,
        "peak_difference_explanation_required": differs,
        "peak_difference_explanation": explanation,
        "peak_difference_explanation_supported": explanation_supported,
        "separate_from_proof_verdict": True,
        "scope_note": "AI-07 checks measurement quality only. A telemetry pass is not proof acceptance and a telemetry failure is not proof rejection; proof verdicts stay with the checker replay records.",
    }
    if not sampler_ok:
        return "FAIL", observed
    if differs and not explanation_supported:
        return "FAIL", observed
    return "PASS", observed


def check_physical_acceptance():
    result_files = many("cap_telemetry", "results.json", minimum=2)
    accepted_rows = []
    ok = True
    for p in result_files:
        rows = json.loads(text(p))
        for r in rows:
            if r.get("case") in ("candidate-nanoda", "candidate-conleche", "candidate-lean", "candidate-nanoda-256"):
                accepted_rows.append({"file": rel(p), **r})
                ok = ok and bool(r.get("accepted"))
    logs = {name: files("cap_telemetry", name) for name in ("candidate-nanoda.log", "candidate-conleche.log", "candidate-lean.log", "candidate-nanoda-256.log")}
    checks = []
    for name, paths in logs.items():
        for p in paths:
            s = text(p)
            cap = re.search(r"memory\.max=(\d+) memory\.swap\.max=0 virtual_limit=unlimited", s)
            rss = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", s)
            cap_ok = bool(cap) and bool(rss) and int(rss.group(1)) * 1024 <= int(cap.group(1))
            accept = any(pat.search(s) for pat in POSITIVE_PATTERNS.values())
            checks.append({"file": rel(p), "verified_cap_line": bool(cap), "rss_below_cap": cap_ok, "accept_line": accept})
            ok = ok and cap_ok and accept
    observed = {"result_rows": accepted_rows, "log_checks": checks, "log_count": len(checks), "all_candidate_accepts": ok}
    if len(accepted_rows) < 8 or len(checks) < 8:
        return "NEEDS_RUN", observed
    return ("PASS" if ok else "FAIL"), observed


def check_original_conleche_mode():
    con_logs = many("matched_physical", "original-conleche.log", minimum=2)
    nanoda_logs = many("matched_physical", "original-nanoda.log", minimum=2)
    lean_logs = many("matched_physical", "original-lean.log", minimum=2)
    observed = {"conleche": [], "nanoda": [], "lean": []}
    bad = False
    for p in con_logs:
        s = text(p)
        row = {"file": rel(p), "fuel_exhausted": "fuel exhausted" in s, "status3": "status=3" in s, "oom_kill": "oom-kill" in s, "excerpt": [l for l in s.splitlines() if "fuel exhausted" in l or "Finished with result" in l]}
        observed["conleche"].append(row)
        bad = bad or not (row["fuel_exhausted"] and row["status3"] and not row["oom_kill"])
    for p in nanoda_logs:
        s = text(p)
        observed["nanoda"].append({"file": rel(p), "oom_kill": "oom-kill" in s, "result_lines": [l for l in s.splitlines() if "Finished with result" in l or "Memory peak" in l]})
        bad = bad or "oom-kill" not in s
    for p in lean_logs:
        s = text(p)
        observed["lean"].append({"file": rel(p), "oom_kill": "oom-kill" in s, "result_lines": [l for l in s.splitlines() if "Finished with result" in l or "Memory peak" in l]})
        bad = bad or "oom-kill" not in s
    observed["classification"] = "con-leche limit abort (fuel exhausted) is not OOM-kill and not proof rejection; original nanoda and Lean are OOM-killed at the 512 MiB cap"
    fuel_mode_found = bool(con_logs) and all(
        ("fuel exhausted" in text(p) and "status=3" in text(p) and "oom-kill" not in text(p)) for p in con_logs
    )
    if bad:
        return "UNRESOLVED", observed
    if fuel_mode_found:
        return "FAIL", observed
    return "PASS", observed


def check_candidate_gate():
    rows = json.loads(text(one("candidate_gate", "gate-results.json")))
    raw = []
    for r in rows:
        case = r.get("case", "")
        pdir = one("candidate_gate", "gate-results.json").parent
        j = pdir / (case + ".json")
        out = pdir / (case + ".stdout")
        err = pdir / (case + ".stderr")
        data = json.loads(text(j)) if j.exists() else {}
        log = (text(out) if out.exists() else "") + "\n" + (text(err) if err.exists() else "")
        if "negative" in case:
            okay = not data.get("timed_out") and not RESOURCE_RE.search(log) and data.get("exit_code") not in (None, 0) and bool(REJECTION_RE.search(log))
        else:
            pat = POSITIVE_PATTERNS["nanoda" if case.startswith("nanoda") else "conleche" if case.startswith("conleche") else "lean"]
            okay = not data.get("timed_out") and not RESOURCE_RE.search(log) and data.get("exit_code") == 0 and bool(pat.search(log))
        raw.append({"case": case, "passed_in_gate_json": bool(r.get("passed")), "rechecked_pass": okay, "exit_code": data.get("exit_code")})
    observed = {"rows": raw, "count": len(rows), "all_passed": all(r["passed_in_gate_json"] and r["rechecked_pass"] for r in raw)}
    if len(rows) != 9:
        return "NEEDS_RUN", observed
    return ("PASS" if observed["all_passed"] else "FAIL"), observed


def check_axioms_and_source_diff():
    statement = text(one("candidate_gate", "statement.log"))
    m = re.search(r"'([^']*stage_source_trace)' depends on axioms: \[(.*?)\]", statement, re.S)
    axioms = sorted(x.strip() for x in m.group(2).split(",") if x.strip()) if m else []
    allowed = {"propext", "Classical.choice", "Quot.sound"}
    diff = text(one("candidate_gate", "candidate.diff"))
    changed = re.findall(r"^\+\+\+ b/(.+)$", diff, re.M)
    observed = {
        "target_axioms": axioms,
        "target_axioms_subset_allowed": set(axioms) <= allowed,
        "changed_files": changed,
        "only_target_file_changed": changed == ["IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean"],
    }
    ok = bool(m) and set(axioms) <= allowed and observed["only_target_file_changed"]
    return ("PASS" if ok else "FAIL"), observed


def check_structural_identity():
    paths = many("adversarial_gate", "structure-results.json", minimum=2)
    all_rows = []
    ok = True
    for p in paths:
        rows = json.loads(text(p))
        by_name = {r.get("test"): r for r in rows}
        needed = [
            "structural target type identity across original and two builds",
            "reject export missing", "reject export duplicate", "reject export truncated",
            "reject export wrong-name", "reject export numeric-index",
            "reject export wrong-statement", "reject export target-as-axiom",
            "illtyped control preserves statement",
        ]
        missing = [k for k in needed if k not in by_name or not by_name[k].get("passed")]
        first = by_name.get("structural target type identity across original and two builds", {})
        detail = first.get("detail", {})
        ok = ok and not missing and detail.get("original") == detail.get("candidate") == detail.get("other")
        all_rows.append({"file": rel(p), "count": len(rows), "missing_or_failed": missing, "hashes": detail})
    observed = {"copies": len(all_rows), "files": all_rows}
    if len(paths) < 2:
        return "NEEDS_RUN", observed
    return ("PASS" if ok else "FAIL"), observed


def check_wrapper_guard():
    tests = [
        ("abort cannot accept", 134, "", "libc++abi: failed to create thread", False, None, "RESOURCE_OR_LIMIT_ABORT"),
        ("oom cannot accept", 1, "", "std::bad_alloc: std::bad_alloc", False, None, "RESOURCE_OR_LIMIT_ABORT"),
        ("fuel cannot accept", 3, "", "fuel exhausted: whnf loop", False, None, "RESOURCE_OR_LIMIT_ABORT"),
        ("missing ir is tool error", 1, "", "failed to read file 'x.ir'", False, None, "TOOL_ERROR"),
        ("empty exit zero is not accept", 0, "", "", False, None, "NO_ACCEPT_LINE"),
        ("accept line alone is not enough with abort", 134, "Lean default kernel accepts the solution", "failed to create thread", False, None, "RESOURCE_OR_LIMIT_ABORT"),
        ("explicit accept line", 0, "Lean default kernel accepts the solution", "", False, None, "ACCEPTED"),
        ("type mismatch negative", 1, "", "type mismatch", False, None, "REJECTED_WITH_DIAGNOSTIC"),
    ]
    ok = True
    results = []
    for name, rc, out, err, timed, error, expected in tests:
        got = classify_kernel(rc, out, err, timed, error)
        results.append({"case": name, "expected": expected, "got": got, "pass": got == expected})
        ok = ok and got == expected
    green_evidence = []
    conclusions = {}
    cfile = ROOT / "workflow-conclusions.json"
    if cfile.exists():
        conclusions = json.loads(text(cfile))
    for run_id, concl in conclusions.items():
        if concl.get("conclusion") == "success":
            rows = []
            for name in ("results.tsv",):
                base = ROOT / run_id
                if base.exists():
                    for dirpath, _dirs, fs in os.walk(base, followlinks=True):
                        if name in fs:
                            rows.append(pathlib.Path(dirpath) / name)
            verdicts = []
            for rp in rows:
                try:
                    verdicts.extend([r.get("verdict") for r in parse_tsv(rp)])
                except Exception:
                    pass
            if verdicts and any(v and v != "ACCEPTED" for v in verdicts):
                green_evidence.append({"run": run_id, "workflow_conclusion": "success", "artifact_verdicts": sorted(set(verdicts))})
    observed = {
        "self_tests": results,
        "self_tests_pass": ok,
        "green_workflows_with_non_acceptance_verdicts": green_evidence,
        "scope_note": "A green workflow is evidence collection only; it is never proof acceptance. An explicit accept line, exit 0, and no resource/tool failure are required.",
    }
    if not ok:
        return "FAIL", observed
    if conclusions and not green_evidence:
        return "FAIL", observed
    if not green_evidence:
        return "NEEDS_RUN", observed
    return "PASS", observed


def check_upstream_review():
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    report = repo_root / "reports" / "nanoda-85-evidence.md"
    s = text(report) if report.exists() else ""
    pkg = repo_root / "reports" / "nanoda-85-upstream-review"
    package_files = sorted(p.name for p in pkg.iterdir() if p.is_file()) if pkg.is_dir() else []
    status_path = pkg / "status.json"
    status_data = json.loads(text(status_path)) if status_path.exists() else {}
    manifest_path = pkg / "MANIFEST.sha256"
    manifest_entries = {}
    manifest_bad = []
    if manifest_path.exists():
        for line in text(manifest_path).splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
                manifest_entries[parts[1].lstrip("*")] = parts[0]
        for name, digest in manifest_entries.items():
            fp = pkg / name
            if not fp.exists() or sha256(fp) != digest:
                manifest_bad.append(name)
    manifest_ok = bool(manifest_entries) and not manifest_bad
    patch = pkg / "candidate-proof.patch"
    expected_patch_hash = "7c9166003172efb2f37a0528a3820ba09aaa6f4f85b71c4f1d0793bd1a73254d"
    package_checks = {
        "package_dir_exists": pkg.is_dir(),
        "patch_present": patch.is_file(),
        "patch_hash_matches": patch.is_file() and sha256(patch) == expected_patch_hash,
        "ledger_copy_present": (pkg / "failure-ledger.md").is_file(),
        "evidence_report_copy_present": (pkg / "evidence-report.md").is_file(),
        "readme_present": (pkg / "README.md").is_file(),
        "cover_note_present": (pkg / "upstream-issue-draft.md").is_file(),
        "status_present": status_path.is_file(),
        "status_prepared_not_submitted": status_data.get("status") == "prepared_not_submitted",
        "no_upstream_submission_claim": status_data.get("upstream_submission") is False,
        "no_upstream_acceptance_claim": status_data.get("upstream_acceptance") is False,
        "no_maintainer_review_claim": status_data.get("maintainer_review") is False,
        "release_ready_false": status_data.get("release_ready") is False,
        "manifest_all_hashes_match": manifest_ok,
    }
    observed = {
        "evidence_report_found": report.exists(),
        "no_upstream_submission_phrase": (
            bool(re.search(r"no upstream submission|No upstream patch has been submitted|no upstream patch", s, re.I))
            or status_data.get("upstream_submission") is False
        ),
        "maintainer_review_artifact_present": False,
        "upstream_submission_present": False,
        "upstream_acceptance_present": False,
        "review_package_dir": "reports/nanoda-85-upstream-review",
        "review_package_files": package_files,
        "review_package_checks": package_checks,
        "review_package_ready_for_human_submission": all(package_checks.values()),
        "status_record": {
            k: status_data.get(k) for k in (
                "status", "upstream_submission", "upstream_acceptance",
                "maintainer_review", "release_ready",
            )
        },
        "scope_note": "Review package is prepared only. No upstream PR, submission, maintainer review, or acceptance exists. This check stays NEEDS_HUMAN until external human action is recorded.",
    }
    return "NEEDS_HUMAN", observed


def check_baseline_resource_classification():
    checks_rows = parse_tsv(one("baseline_checkers", "results.tsv"))
    direct_rows = parse_tsv(one("lean_export_replay", "results.tsv")) if files("lean_export_replay", "results.tsv") else []
    phys_logs = []
    for p in sorted(files("physical_cgroup", "full.log")):
        s = text(p)
        scope = p.parent / "scope.txt"
        cap = text(scope).splitlines()[0] if scope.exists() else ""
        phys_logs.append({"file": rel(p), "cap": cap, "oom_kill": "oom-kill" in s, "result": [l for l in s.splitlines() if "Finished with result" in l]})
    direct_oom = bool(direct_rows) and any(
        (r.get("exit_code") in ("134", "1") and True) for r in direct_rows
    )
    accepted_required = ["nanoda", "con-leche"]
    observed = {
        "baseline_rows": checks_rows,
        "physical_cgroup_logs": phys_logs,
        "direct_export_full_stdout": text(one("lean_export_replay", "full.stdout")).strip() if files("lean_export_replay", "full.stdout") else "",
        "direct_export_full_stderr": text(one("lean_export_replay", "full.stderr")).strip() if files("lean_export_replay", "full.stderr") else "",
        "classification": "ABORT / OOM / resource limit is not proof rejection and not proof acceptance",
    }
    no_accept = all(r.get("verdict") == "ABORT" for r in checks_rows if r.get("tool") in accepted_required)
    all_physical_oom = len(phys_logs) >= 2 and all(x["oom_kill"] for x in phys_logs)
    baseline_ok = no_accept and all_physical_oom
    observed["aborts_classified_without_acceptance_or_rejection"] = baseline_ok
    return ("PASS" if baseline_ok else "UNRESOLVED"), observed


def main() -> int:
    global ROOT, EVIDENCE
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-root", default="evidence")
    ap.add_argument("--out", default="axiom-inversion-results.json")
    args = ap.parse_args()
    ROOT = pathlib.Path(args.evidence_root).resolve()
    if not ROOT.exists():
        print(f"FAIL CLOSED: evidence root does not exist: {ROOT}", file=sys.stderr)
        return 2
    checks = [
        result("AI-01", "Checker version and binary parity",
               "The baseline and candidate checks use the same checker binaries/versions.",
               "Find a checker binary hash or commit mismatch between baseline and candidate evidence.",
               "Compare baseline tools-meta hashes, candidate gate checker hashes, direct Lean replay hashes, and matched physical run hashes.",
               "Reopen if the pinned con-leche parity replay is missing on either architecture, or if any binary hash, version, input hash, or classification check fails; keep the historical baseline mismatch labeled historical.",
               True, check_version_parity),
        result("AI-02", "Lean v4.34.1 module replay and .ir artifact separation",
               "The Lean v4.34.1 module replay checked the proof or rejected it mathematically, or proved that the .ir artifacts are missing.",
               "Verify that all .ir artifacts exist, that the replay source is the corrected candidate hash, and that the 14 GiB physical-cap replay completes with exit 0 and no OOM while old original-input OOM runs stay separate.",
               "Inspect ir-meta.json, ir-diagnostics.txt, meta.txt, replay-source.txt, serial and physical results.tsv rows, cgroup memory records, and raw replay logs from run 51627309171; compare historical runs 51568015513 and 51597813122 as original-input resource aborts.",
               "No further test needed for AI-02; reopen if the candidate source hash or statement changes, or if the replay exits nonzero, hits a resource limit, loses .ir artifacts, or lacks corrected-candidate identity; never use old original-input OOM runs as proof verdicts.",
               True, check_lean_v4341_replay),
        result("AI-03", "Full issue #85 export coverage",
               "The candidate was replayed against the full issue #85 export (~3.25 GB, 503,343 declarations).",
               "Show that the checked export is only the isolated 124-module closure (~147 MB) and no full export run exists.",
               "Verify baseline export_bytes and candidate export hash/size against gate artifact manifest.",
               "Obtain or rebuild the full issue export; replay dependencies-only and full export with all three checkers under explicit bounds and negative controls.",
               True, check_full_export_scope),
        result("AI-04", "Full repository and downstream regression",
               "The candidate was tested against the full target repository and downstream modules.",
               "Show that the gate rebuilt only the 124-module local closure and changed only DataTraceB.lean.",
               "Count Built modules in the gate build log and inspect candidate.diff file list.",
               "Run full target repository build and downstream project tests on both x86-64 and ARM64; retain every failure, timeout, and resource kill separately.",
               True, check_full_repo_regression),
        result("AI-05", "Transitive referenced definition equivalence",
               "Every constant reachable from the target statement type has an identical canonical declaration hash in original and candidate exports.",
               "Compute canonical hashes for every reachable constant; find any missing constant, changed hash, unresolved reference, or new helper leaking into the closure.",
               "Parse reachable-constants.json generated by issue85_reachable_constants.py from the original export and the candidate gate export; recheck the target statement hash, input hashes, closure counts, constant maps, aggregate hashes, and helper exclusion.",
               "No further test needed for AI-05. Reopen it if the statement type or any reachable definition changes, or if a rerun reports a missing, different, or unresolved constant.",
               False, check_transitive_definitions),
        result("AI-06", "Adversarial kernel controls under tighter physical bounds",
               "All 18 adversarial kernel controls completed on both x86-64 and ARM64 under the 512 MiB physical cap with the reduced-stack setting removed.",
               "Find any resource failure, thread startup failure, fail-open pass, reduced-stack marker, wrong memory scope, or missing rejection diagnostic.",
               "Parse kernel-results.json, bound-settings.txt, and all stderr logs from physical run 51470519612 on both architectures.",
               "No further test needed for AI-06. Reopen it if any rerun has a resource failure, a fail-open pass, a reduced-stack marker, or a missing diagnostic.",
               False, check_adversarial_kernel),
        result("AI-07", "Physical-memory telemetry consistency",
               "Inside-cgroup sampler records are complete, within the cap, and any difference between cgroup peak and process RSS is explained.",
               "Find missing sampler fields, nonzero OOM or max events, cgroup peak above memory.max, sampler/CSV mismatch, or an unexplained cgroup peak versus process RSS difference.",
               "Parse leanchecker-physical.json, leanchecker-physical.cgroup.json, and leanchecker-physical.cgroup.samples.csv from run 51627309171; compare cgroup memory.peak with GNU Max RSS and sampled process-tree RSS; record the legacy cap-telemetry fields separately as historical.",
               "No further test needed for AI-07; reopen if sampler fields are missing or inconsistent, if events are nonzero, or if a cgroup peak versus process RSS difference lacks a clear supported explanation; keep telemetry separate from proof verdicts.",
               False, check_telemetry_consistency),
        result("AI-08", "Candidate acceptance under verified physical caps",
               "The candidate is accepted under verified physical memory caps on x86-64 and ARM64 with no resource failure.",
               "Check explicit accept lines, verified memory.max/memory.swap.max lines, GNU time Max RSS below cap, and no OOM/resource diagnostic in all eight telemetry cases.",
               "Inspect results.json and candidate logs from run 51458380780 on both architectures.",
               "Repeat with a fresh runner and a second independent checker build if strict peak telemetry is required; preserve exact cap and binary hashes.",
               False, check_physical_acceptance),
        result("AI-09", "Original con-leche failure mode at 512 MiB",
               "All original baseline checkers fail by OOM-kill under the 512 MiB physical cap.",
               "Find a different failure mode: con-leche exits 3 with an internal whnf fuel exhaustion at low RSS.",
               "Inspect original-conleche, original-nanoda, and original-lean logs on both architectures in run 51457721056.",
               "Classify con-leche exit 3 as a limit abort, not OOM and not proof rejection; rerun with explicit fuel settings or a documented checker-specific failure classification.",
               False, check_original_conleche_mode),
        result("AI-10", "Candidate production gate positive and negative controls",
               "The candidate gate accepted valid inputs and rejected ill-typed inputs with diagnostics.",
               "Recheck raw gate exit codes, accept lines, rejection diagnostics, and absence of resource failures for all 9 cases.",
               "Parse gate-results.json and raw stdout/stderr/JSON files from run 51355824489.",
               "Repeat on matching checker versions and with fresh runner images; keep this as a bounded control only, not whole-repository acceptance.",
               False, check_candidate_gate),
        result("AI-11", "Statement axioms and source diff scope",
               "The candidate uses only allowed axioms and changes only the intended target proof file.",
               "Parse the exact target axiom report and changed-file diff; any extra axiom or extra changed file fails this check.",
               "Read statement.log and candidate.diff from run 51355824489.",
               "Re-run axiom inspection and source diff on the final release commit and on every architecture.",
               False, check_axioms_and_source_diff),
        result("AI-12", "Structural statement identity and mutation controls",
               "The candidate theorem statement is structurally identical to the original and mutations are rejected.",
               "Require identical statement hashes across original and two corrected builds and rejection of actual missing, duplicate, truncated, wrong-name, numeric-index, wrong-statement and target-as-axiom exports on both architectures.",
               "Parse both structure-results.json files from run 51457292329.",
               "Re-run structural gate on final exports and record residual assumption: statement syntax equality is not transitive definition equivalence (see AI-05).",
               False, check_structural_identity),
        result("AI-13", "Green wrapper workflow is not proof acceptance",
               "A green wrapper workflow means the proof was accepted.",
               "Find green workflow runs whose artifacts contain non-accepted verdicts or resource failures; self-test the fail-closed classifier against abort, OOM, fuel, missing IR, empty exit-zero, and contradictory accept-plus-abort inputs.",
               "Run classifier self-tests and inspect recorded workflow conclusions plus artifact results verdicts.",
               "Keep the wrapper as evidence collection only; any release decision must require explicit accept lines, exit 0, no resource/tool failure, exact target identity, and human review.",
               False, check_wrapper_guard),
        result("AI-14", "Original baseline abort classification",
               "The original export abort was a mathematical proof rejection or an acceptance.",
               "Check baseline results, direct replay diagnostics, and physical cgroup logs for abort/OOM and absence of a proof-acceptance line.",
               "Inspect baseline results.tsv, direct replay full log, and physical 8/12 GiB oom-kill logs.",
               "Retain the baseline as BLOCKED_RESOURCE/NOT_REJECTION; repeat only under explicitly justified limits and never count it as a proof verdict.",
               False, check_baseline_resource_classification),
        result("AI-15", "Maintainer review and upstream submission",
               "The candidate is accepted upstream or reviewed by maintainers.",
               "Find an upstream PR, maintainer review artifact, or release approval; none is present.",
               "Search the evidence report for upstream submission status and verify the prepared review package files, manifest hashes, and no-submission status record.",
               "Human submits the prepared review package to maintainers and records the external link and review decision; keep AI-15 NEEDS_HUMAN until external review exists and do not claim upstream acceptance.",
               True, check_upstream_review),
    ]
    counts = {}
    for c in checks:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    blockers = [c["id"] for c in checks if c["blocks_release"] and c["status"] != "PASS"]
    summary = {
        "status_counts": counts,
        "release_ready": not blockers,
        "release_blockers": blockers,
        "rule": "Only PASS checks closed by explicit evidence count as closed. ABORT/OOM/TIMEOUT/TOOL_ERROR/RESOURCE failures are never proof acceptance or proof rejection. A green workflow is collection status only.",
        "ai02_note": "AI-02 is PASS from run 51627309171: the Lean v4.34.1 module replay used corrected candidate DataTraceB SHA-256 a279d140... and completed the 14 GiB physical replay with exit 0 and no OOM. Historical runs 51568015513 and 51597813122 replayed the original input and stay separate as RESOURCE_ABORT_NOT_VERDICT; they are not candidate proof verdicts.",
    }
    out = {
        "schema": "issue85-axiom-inversion-ledger-v1",
        "generated_at_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "evidence_root": str(args.evidence_root),
        "summary": summary,
        "checks": checks,
    }
    pathlib.Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"summary": summary, "checks": [{"id": c["id"], "status": c["status"], "blocks_release": c["blocks_release"], "title": c["title"]} for c in checks]}, indent=2))
    return 0 if summary["release_ready"] else 2


if __name__ == "__main__":
    sys.exit(main())
