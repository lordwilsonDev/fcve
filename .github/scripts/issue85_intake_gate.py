#!/usr/bin/env python3
"""Fail closed when the pinned Lean intake runner records an incomplete stage."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys


REQUIRED_STAGES = (
    "pin-canonical",
    "pin-claim",
    "toolchain",
    "cache",
    "canonical",
    "claim",
    "f1",
)

# Stages of the separate Lean 4.36 cross-version single-theorem job. Same
# fail-closed rule: exit must be 0, log must exist and be non-empty, seconds
# must be a finite non-negative number.
CROSS_VERSION_STAGES = (
    "lean436-pin",
    "lean436-build-baseline",
    "lean436-build-candidate",
    "lean436-export-baseline",
    "lean436-export-candidate",
)

ALLOWED_STAGES = REQUIRED_STAGES + CROSS_VERSION_STAGES


def inspect_run(run_dir: Path, required_stages: tuple[str, ...] = REQUIRED_STAGES) -> dict:
    stages = []
    unknown = sorted(set(required_stages) - set(ALLOWED_STAGES))
    if unknown:
        raise ValueError("unknown required stages: " + ", ".join(unknown))
    for name in required_stages:
        exit_path = run_dir / f"{name}.exit"
        log_path = run_dir / f"{name}.log"
        seconds_path = run_dir / f"{name}.seconds"
        problems = []

        if not exit_path.is_file():
            exit_value = None
            problems.append("missing exit file")
        else:
            exit_value = exit_path.read_text(errors="replace").strip()
            if exit_value != "0":
                problems.append(f"stage exit is {exit_value or 'empty'}, expected 0")

        if not log_path.is_file():
            problems.append("missing stage log")
        elif log_path.stat().st_size == 0:
            problems.append("empty stage log")

        if not seconds_path.is_file():
            seconds = None
            problems.append("missing duration file")
        else:
            try:
                seconds = float(seconds_path.read_text().strip())
                if not math.isfinite(seconds) or seconds < 0:
                    raise ValueError("duration must be finite and non-negative")
            except (ValueError, OverflowError) as exc:
                seconds = None
                problems.append(f"invalid duration: {exc}")

        stages.append({
            "stage": name,
            "exit": exit_value,
            "seconds": seconds,
            "log_present": log_path.is_file(),
            "passed": not problems,
            "problems": problems,
        })

    return {
        "schema": "fcve.issue85.intake-stage-gate.v1",
        "run_directory": str(run_dir),
        "required_stages": list(required_stages),
        "stages": stages,
        "result": "PASS" if all(stage["passed"] for stage in stages) else "FAIL",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_directory", type=Path)
    parser.add_argument(
        "--stages",
        help="comma-separated required stage names; defaults to every required stage",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    stages = tuple(args.stages.split(",")) if args.stages else REQUIRED_STAGES
    result = inspect_run(args.run_directory, stages)
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")
    return 0 if result["result"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
