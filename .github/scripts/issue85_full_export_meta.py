#!/usr/bin/env python3
"""Scan a full Lean export and build replay case files without loading expressions.

The full issue #85 export is about 3.25 GB and about 500,000 declaration
records.  This tool streams the JSON-lines export, records its hash and counts,
finds the exact target theorem declaration record, and can create a
dependency-only file or an ill-typed negative control by changing only that
declaration's proof value to its type.
"""
import argparse
import hashlib
import json
import pathlib
import sys

TARGET = "IntegerMultBounds.MathlibTM2.mulInTime"
DECL_KINDS = ("thm", "axiom", "def", "opaque", "inductive", "quot")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def scan(path: pathlib.Path, target: str) -> dict:
    names = {0: ""}
    declaration_count = 0
    total_lines = 0
    offset = 0
    target_info = None
    last_decl_end = 0
    last_decl_line = 0
    h = hashlib.sha256()
    with path.open("rb") as f:
        for lineno, raw in enumerate(f, 1):
            if not raw.endswith(b"\n"):
                raise ValueError(f"truncated export line {lineno}")
            h.update(raw)
            line_start = offset
            offset += len(raw)
            total_lines = lineno
            try:
                line = json.loads(raw)
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"invalid JSON at line {lineno}: {exc}") from exc
            if "in" in line:
                k = "str" if "str" in line else "num"
                v = line[k]
                pre = names.get(v["pre"], "")
                part = v.get("str", v.get("i"))
                names[line["in"]] = (pre + "." if pre else "") + str(part)
                continue
            if "il" in line or "ie" in line or "meta" in line:
                continue
            qkind = next((k for k in DECL_KINDS if k in line), None)
            if qkind is None:
                continue
            declaration_count += 1
            v = line[qkind]
            name_id = v.get("name") if isinstance(v, dict) else None
            if name_id is None and qkind == "inductive" and isinstance(v, dict) and v.get("types"):
                name_id = v["types"][0].get("name")
            name = names.get(name_id, "") if name_id is not None else ""
            last_decl_end = offset
            last_decl_line = lineno
            if name == target:
                target_info = {
                    "name": name,
                    "kind": qkind,
                    "line": lineno,
                    "line_start_byte": line_start,
                    "line_end_byte": offset,
                    "line_bytes": len(raw),
                    "record": line,
                }
    if target_info is None:
        raise ValueError(f"target declaration not found: {target}")
    if target_info["kind"] != "thm":
        raise ValueError(f"target is not a theorem: {target_info['kind']}")
    v = target_info["record"].get("thm", {})
    if not isinstance(v.get("type"), int) or not isinstance(v.get("value"), int):
        raise ValueError("target theorem record lacks expression ids for type/value")
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": h.hexdigest(),
        "total_lines": total_lines,
        "declaration_records": declaration_count,
        "last_declaration_line": last_decl_line,
        "last_declaration_end_byte": last_decl_end,
        "target_name": target,
        "target_kind": target_info["kind"],
        "target_line": target_info["line"],
        "target_line_start_byte": target_info["line_start_byte"],
        "target_line_end_byte": target_info["line_end_byte"],
        "target_line_bytes": target_info["line_bytes"],
        "lines_after_target": total_lines - target_info["line"],
        "declarations_after_target_decl": (last_decl_line > target_info["line"]),
        "target_record": target_info["record"],
    }


def copy_range(src, dst, start: int, end: int) -> None:
    remaining = end - start
    src.seek(start)
    while remaining > 0:
        chunk = src.read(min(8 * 1024 * 1024, remaining))
        if not chunk:
            raise ValueError("unexpected end of file while copying")
        dst.write(chunk)
        remaining -= len(chunk)


def make_case(input_path: pathlib.Path, meta_path: pathlib.Path, case: str, out_path: pathlib.Path) -> dict:
    meta = json.loads(meta_path.read_text())
    if meta.get("sha256") != sha256_file(input_path):
        raise ValueError("full export hash does not match metadata")
    start = int(meta["target_line_start_byte"])
    end = int(meta["target_line_end_byte"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with input_path.open("rb") as src, out_path.open("wb") as dst:
        if case == "deps-only":
            copy_range(src, dst, 0, start)
            copy_range(src, dst, end, input_path.stat().st_size)
            removed_target = True
            mutated = False
        elif case == "negative":
            rec = json.loads(json.dumps(meta["target_record"]))
            thm = rec.get("thm")
            if not isinstance(thm, dict):
                raise ValueError("negative control requires a theorem target record")
            thm["value"] = thm["type"]
            copy_range(src, dst, 0, start)
            dst.write(json.dumps(rec, separators=(",", ":"), ensure_ascii=False).encode() + b"\n")
            copy_range(src, dst, end, input_path.stat().st_size)
            removed_target = False
            mutated = True
        else:
            raise ValueError(f"unknown case: {case}")
    result = {
        "case": case,
        "output": str(out_path),
        "bytes": out_path.stat().st_size,
        "sha256": sha256_file(out_path),
        "source_export_sha256": meta["sha256"],
        "target_name": meta["target_name"],
        "target_removed": removed_target,
        "target_proof_replaced_with_type": mutated,
    }
    if case == "negative":
        result["negative_control_note"] = "Only the target theorem proof value is replaced by its type expression; no other bytes change."
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    scan_p = sub.add_parser("scan")
    scan_p.add_argument("--input", required=True)
    scan_p.add_argument("--meta-out", required=True)
    scan_p.add_argument("--target", default=TARGET)
    case_p = sub.add_parser("make-case")
    case_p.add_argument("--input", required=True)
    case_p.add_argument("--meta", required=True)
    case_p.add_argument("--case", required=True, choices=("deps-only", "negative"))
    case_p.add_argument("--out", required=True)
    case_p.add_argument("--info-out", required=True)
    args = ap.parse_args()
    if args.mode == "scan":
        meta = scan(pathlib.Path(args.input), args.target)
        pathlib.Path(args.meta_out).write_text(json.dumps(meta, indent=2) + "\n")
        print(json.dumps({k: v for k, v in meta.items() if k != "target_record"}, indent=2))
    else:
        info = make_case(
            pathlib.Path(args.input),
            pathlib.Path(args.meta),
            args.case,
            pathlib.Path(args.out),
        )
        pathlib.Path(args.info_out).write_text(json.dumps(info, indent=2) + "\n")
        print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
