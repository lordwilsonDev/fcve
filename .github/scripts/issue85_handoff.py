#!/usr/bin/env python3
"""Build and verify the fail-closed export handoff between two GitHub jobs.

Job B (intake, claim, f1, export) packs the candidate export and its pinned
identities into a manifest. Job C (Nanoda) re-hashes the export and compares
the manifest against the pins stored in the repository before it uses the file.
Any mismatch, missing file, or unknown schema stops the job with exit code 2.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys


MANIFEST_SCHEMA = "fcve.issue85.export-handoff.v1"
VERIFY_SCHEMA = "fcve.issue85.export-handoff-verify.v1"
PINS_SCHEMA = "fcve.issue85.handoff-pins.v1"
CHUNK = 1 << 20


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path} is not a JSON object")
    return value


def load_pins(path: Path) -> dict:
    data = load_json(path)
    if data.get("schema") != PINS_SCHEMA:
        raise ValueError(f"unexpected pins schema in {path}: {data.get('schema')!r}")
    pins = data.get("pins")
    if not isinstance(pins, dict) or not pins or not all(isinstance(k, str) and isinstance(v, str) for k, v in pins.items()):
        raise ValueError(f"pins in {path} must be a non-empty map of strings")
    return pins


def pack(export: Path, pins: dict, companions: list[Path]) -> dict:
    export_sha, export_bytes = sha256_file(export)
    files = {}
    for companion in companions:
        sha, size = sha256_file(companion)
        files[companion.name] = {"sha256": sha, "bytes": size}
    return {
        "schema": MANIFEST_SCHEMA,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "export": {"path": export.name, "sha256": export_sha, "bytes": export_bytes},
        "pins": dict(pins),
        "files": files,
    }


def _inside(directory: Path, name: str) -> Path | None:
    if not name or Path(name).name != name:
        return None
    candidate = directory / name
    return candidate if candidate.is_file() else None


def verify(
    manifest: dict,
    pins_doc: dict,
    directory: Path,
    expect_export_sha256: str | None = None,
    expect_export_bytes: int | None = None,
) -> dict:
    checks: list[dict] = []
    problems: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            problems.append(f"{name}: {detail}" if detail else name)

    check("schema", manifest.get("schema") == MANIFEST_SCHEMA, f"schema is {manifest.get('schema')!r}")
    check("pins_schema", pins_doc.get("schema") == PINS_SCHEMA, f"pins schema is {pins_doc.get('schema')!r}")
    pins = pins_doc.get("pins")
    check(
        "pins_object",
        isinstance(pins, dict) and bool(pins) and all(isinstance(k, str) and isinstance(v, str) for k, v in pins.items()),
        "pinned values must be a non-empty map of strings",
    )
    if not isinstance(pins, dict):
        pins = {}

    manifest_pins = manifest.get("pins")
    check("pins_present", isinstance(manifest_pins, dict), "manifest pins must be an object")
    if isinstance(manifest_pins, dict):
        missing = sorted(set(pins) - set(manifest_pins))
        extra = sorted(set(manifest_pins) - set(pins))
        check("pins_keys", not missing and not extra, f"missing={missing} extra={extra}")
        for key in sorted(set(pins) & set(manifest_pins)):
            check(f"pin:{key}", manifest_pins[key] == pins[key], f"manifest {manifest_pins[key]!r} != pinned {pins[key]!r}")

    export = manifest.get("export")
    export_info_ok = (
        isinstance(export, dict)
        and isinstance(export.get("path"), str)
        and isinstance(export.get("sha256"), str)
        and isinstance(export.get("bytes"), int)
        and export["bytes"] >= 0
    )
    check("export_entry", export_info_ok, "export entry must have path, sha256, bytes")
    if export_info_ok:
        export_path = _inside(directory, export["path"])
        check("export_present", export_path is not None, f"export file {export['path']!r} not found in {directory}")
        if export_path is not None:
            sha, size = sha256_file(export_path)
            check("export_bytes_vs_manifest", size == export["bytes"], f"file {size} != manifest {export['bytes']}")
            check("export_sha256_vs_manifest", sha == export["sha256"], f"file {sha} != manifest {export['sha256']}")
            if expect_export_sha256 is not None:
                check("export_sha256_vs_expected", sha == expect_export_sha256, f"file {sha} != expected {expect_export_sha256}")
            if expect_export_bytes is not None:
                check("export_bytes_vs_expected", size == expect_export_bytes, f"file {size} != expected {expect_export_bytes}")

    files = manifest.get("files", {})
    check("files_object", isinstance(files, dict), "files must be an object")
    if isinstance(files, dict):
        for name in sorted(files):
            entry = files[name]
            ok = isinstance(entry, dict) and isinstance(entry.get("sha256"), str) and isinstance(entry.get("bytes"), int)
            check(f"file_entry:{name}", ok, "entry must have sha256 and bytes")
            if not ok:
                continue
            path = _inside(directory, name)
            check(f"file_present:{name}", path is not None, f"{name!r} not found in {directory}")
            if path is not None:
                sha, size = sha256_file(path)
                check(f"file_bytes:{name}", size == entry["bytes"], f"file {size} != manifest {entry['bytes']}")
                check(f"file_sha256:{name}", sha == entry["sha256"], f"file {sha} != manifest {entry['sha256']}")

    return {
        "schema": VERIFY_SCHEMA,
        "directory": str(directory),
        "checks": checks,
        "problems": problems,
        "result": "PASS" if not problems else "FAIL",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    pack_parser = sub.add_parser("pack")
    pack_parser.add_argument("--export", type=Path, required=True)
    pack_parser.add_argument("--pins", type=Path, required=True)
    pack_parser.add_argument("--output", type=Path, required=True)
    pack_parser.add_argument("--companion", type=Path, action="append", default=[])

    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--manifest", type=Path, required=True)
    verify_parser.add_argument("--pins", type=Path, required=True)
    verify_parser.add_argument("--directory", type=Path, required=True)
    verify_parser.add_argument("--expect-export-sha256")
    verify_parser.add_argument("--expect-export-bytes", type=int)
    verify_parser.add_argument("--output", type=Path)

    args = parser.parse_args(argv)

    if args.command == "pack":
        pins = load_pins(args.pins)
        manifest = pack(args.export, pins, args.companion)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(manifest, indent=2) + "\n")
        print(json.dumps(manifest, indent=2))
        return 0

    try:
        manifest = load_json(args.manifest)
        pins_doc = load_json(args.pins)
        if pins_doc.get("schema") != PINS_SCHEMA:
            raise ValueError(f"unexpected pins schema: {pins_doc.get('schema')!r}")
        result = verify(manifest, pins_doc, args.directory, args.expect_export_sha256, args.expect_export_bytes)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"schema": VERIFY_SCHEMA, "directory": str(args.directory), "checks": [], "problems": [f"input error: {exc}"], "result": "FAIL"}

    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")
    return 0 if result["result"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
