#!/usr/bin/env python3
"""Validate and summarize downloaded SVT-AV1 image-suite evidence.

The validator fails closed on missing rows, failed rows, missing chaos-control
rows, trial-count gaps, and bitstream or decoded-frame mismatches. Decode time
and output size are reported only when the harness recorded them; old evidence
is marked "not recorded" instead of being treated as complete.
"""
import argparse
import json
from pathlib import Path
import statistics
import sys

QUALITY_RULE = "exact IVF bytes and decoded-frame MD5 set must match between upstream and candidate"
BUILTIN_INPUTS = {"flat", "broadcast-bars", "gradient", "checkerboard", "fine-grain", "colored-shapes"}


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def validate_suite(root, suite, mapping):
    errors = []
    path = root / suite / "results.jsonl"
    if not path.is_file():
        return {"status": "fail", "errors": [f"missing {path}"], "workloads": {}}
    rows = read_rows(path)
    expected_frames = 120 if suite == "image-suite-120" else 7
    starts = [r for r in rows if r.get("event") == "start"]
    if len(starts) != 1:
        errors.append(f"start rows: {len(starts)}")
    elif starts[0].get("frames") != expected_frames:
        errors.append(f"start frames {starts[0].get('frames')} != {expected_frames}")
    fails = [r for r in rows if r.get("event") == "fail"]
    if fails:
        errors.append(f"fail rows present: {len(fails)}")
    complete = [r for r in rows if r.get("event") == "complete"]
    if len(complete) != 1:
        errors.append(f"complete rows: {len(complete)}")
    passes = [r for r in rows if r.get("event") == "pass"]
    chaos = [r for r in rows if r.get("event") == "chaos_pass"]
    inputs = set(mapping) | BUILTIN_INPUTS
    expected_cases = {f"{name}-{trial}" for name in inputs for trial in (1, 2, 3)}
    seen = {}
    for row in passes:
        case = row.get("case", "")
        name = case.rsplit("-", 1)[0]
        if name not in inputs:
            errors.append(f"unknown case input {case}")
        seen.setdefault(name, []).append(row)
        outputs = row.get("outputs", {})
        if set(outputs) != {"upstream", "candidate"}:
            errors.append(f"{case}: outputs roles {sorted(outputs)}")
            continue
        digests = {(o.get("ivf_sha256"), o.get("decoded_sha256")) for o in outputs.values()}
        if len(digests) != 1 or None in next(iter(digests)):
            errors.append(f"{case}: output mismatch or missing digest")
        for role, out in outputs.items():
            for key in ("seconds", "decode_seconds", "output_bytes"):
                if key not in out and key != "seconds":
                    pass
            if "seconds" not in out:
                errors.append(f"{case}/{role}: missing encode seconds")
        if not row.get("image_sha256") or not row.get("input_sha256"):
            errors.append(f"{case}: missing image or input hash")
    if set(seen) != inputs:
        errors.append(f"missing inputs: {sorted(inputs - set(seen))[:5]}")
    for name, items in seen.items():
        if len(items) != 3:
            errors.append(f"{name}: pass rows {len(items)} != 3")
        if len({r.get("input_sha256") for r in items}) != 1:
            errors.append(f"{name}: input hash differs across trials")
    if len(passes) != 3 * len(inputs):
        errors.append(f"pass rows {len(passes)} != {3 * len(inputs)}")
    if len(chaos) != 2 * len(passes):
        errors.append(f"chaos rows {len(chaos)} != {2 * len(passes)}")
    for row in chaos:
        ctrl = row.get("controls", {})
        required = {"missing-output", "truncated-output", "valid-wrong-frame-count",
                    "valid-wrong-pixels", "watchdog-timeout"}
        if set(ctrl) != required or not all(ctrl.values()):
            errors.append(f"chaos controls incomplete for {row.get('case')}/{row.get('variant')}")
            break
    if complete and complete[0].get("passed") != len(passes):
        errors.append(f"complete passed {complete[0].get('passed')} != {len(passes)}")
    workloads = {}
    complete_measurements = True
    for name in sorted(inputs):
        items = seen.get(name, [])
        if not items:
            continue
        data = {"image": mapping.get(name, name)}
        for role in ("upstream", "candidate"):
            enc = [r["outputs"][role]["seconds"] for r in items]
            dec = [r["outputs"][role].get("decode_seconds") for r in items]
            size = [r["outputs"][role].get("output_bytes") for r in items]
            entry = {"encode_seconds": {"median": statistics.median(enc), "min": min(enc), "max": max(enc)}}
            if all(v is not None for v in dec):
                entry["decode_seconds"] = {"median": statistics.median(dec), "min": min(dec), "max": max(dec)}
            else:
                complete_measurements = False
            if all(v is not None for v in size):
                entry["output_bytes"] = {"median": statistics.median(size), "min": min(size), "max": max(size)}
            else:
                complete_measurements = False
            data[role] = entry
        workloads[name] = data
    return {"status": "pass" if not errors else "fail", "errors": errors,
            "frames": expected_frames, "inputs": len(inputs), "pass_rows": len(passes),
            "chaos_rows": len(chaos), "fail_rows": len(fails),
            "quality_rule": QUALITY_RULE, "complete_measurements": complete_measurements,
            "workloads": workloads}


def build_report(evidence_root, arch_label=None):
    report = {"quality_rule": QUALITY_RULE, "architectures": {}, "errors": []}
    if (evidence_root / "images.txt").is_file():
        roots = {arch_label or "single": evidence_root}
    else:
        roots = {arch: evidence_root / arch for arch in ("x86", "arm")}
    for arch, root in roots.items():
        mapping_file = root / "images.txt"
        if not mapping_file.is_file():
            report["errors"].append(f"missing {mapping_file}")
            continue
        mapping = dict(line.split("\t", 1) for line in mapping_file.read_text().splitlines() if line.strip())
        report["architectures"][arch] = {}
        for suite in ("image-suite-120", "image-suite-007"):
            result = validate_suite(root, suite, mapping)
            report["architectures"][arch][suite] = result
            if result["status"] != "pass":
                report["errors"].append(f"{arch}/{suite}: {len(result['errors'])} validation errors")
    report["status"] = "pass" if not report["errors"] else "fail"
    return report


def render_markdown(report):
    lines = ["# SVT-AV1 image suite validation report", "",
             f"Status: **{report['status']}**", "",
             f"Quality rule: {report['quality_rule']}.", ""]
    if report["errors"]:
        lines += ["## Errors", ""] + [f"- {e}" for e in report["errors"]] + [""]
    for arch, suites in report["architectures"].items():
        lines += [f"## {arch}", ""]
        for suite, result in suites.items():
            lines += [f"### {suite}", "",
                      f"Status: **{result['status']}**; inputs {result.get('inputs')}; "
                      f"pass rows {result.get('pass_rows')}; chaos rows {result.get('chaos_rows')}; "
                      f"fail rows {result.get('fail_rows')}; decode time and output size recorded: "
                      f"{result.get('complete_measurements')}.", ""]
            if result["errors"]:
                lines += [f"- {e}" for e in result["errors"]] + [""]
            lines += ["| Image | Encoder | Encode median s | Encode range s | Decode median s | Output bytes |",
                      "|---|---|---|---|---|---|"]
            for name, data in result.get("workloads", {}).items():
                for role in ("upstream", "candidate"):
                    entry = data.get(role, {})
                    enc = entry.get("encode_seconds")
                    dec = entry.get("decode_seconds")
                    size = entry.get("output_bytes")
                    lines.append("| {} | {} | {} | {} | {} | {} |".format(
                        data["image"], role,
                        f"{enc['median']:.3f}" if enc else "missing",
                        f"{enc['min']:.3f}-{enc['max']:.3f}" if enc else "missing",
                        f"{dec['median']:.3f}" if dec else "not recorded",
                        f"{size['median']:.0f}" if size else "not recorded"))
            lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Evidence root with x86/ and arm/ folders, or one run evidence folder")
    parser.add_argument("--arch", help="Label for a single-run evidence folder")
    parser.add_argument("--out-md", type=Path)
    parser.add_argument("--out-json", type=Path)
    args = parser.parse_args()
    report = build_report(args.root, args.arch)
    md = render_markdown(report)
    if args.out_md:
        args.out_md.write_text(md + "\n")
    if args.out_json:
        args.out_json.write_text(json.dumps(report, indent=2) + "\n")
    print(md)
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
