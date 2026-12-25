#!/usr/bin/env python3
"""Focused coefficient-buffer lifecycle regression test.

Phases:
  1. 7-frame boundary encode (shortest input crossing the old scheduling stall).
  2. 48-frame repeated use (the two pooled EncDec wrappers are reused many times).
  3. 7-frame end-of-stream cleanup with glibc MALLOC_CHECK_ and MALLOC_PERTURB_.
  4. Inter-frame control with the same lifecycle path but outside the gated scope.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

BASE_ARGS = ["--preset", "9", "--crf", "30", "--lp", "2"]


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_encode(encoder: Path, source: Path, output: Path, args, log_path: Path, env=None, timeout=90):
    cmd = [str(encoder), "-i", str(source), "-b", str(output), *args]
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    started = time.monotonic()
    with log_path.open("wb") as log:
        result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=run_env, timeout=timeout)
    elapsed = time.monotonic() - started
    return {"cmd": cmd, "exit_code": result.returncode, "seconds": round(elapsed, 4), "log": str(log_path)}


def inspect_output(path: Path, expected_frames: int):
    if not path.is_file() or path.stat().st_size <= 32:
        return {"decode_exit": None, "decoded_frames": 0, "ivf_sha256": None, "framemd5_sha256": None}
    decoded = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
        capture_output=True, timeout=60,
    )
    frames = sum(1 for line in decoded.stdout.splitlines() if line and not line.startswith(b"#"))
    return {
        "decode_exit": decoded.returncode,
        "decoded_frames": frames,
        "ivf_sha256": sha_file(path),
        "framemd5_sha256": hashlib.sha256(decoded.stdout).hexdigest(),
        "frames_ok": decoded.returncode == 0 and frames == expected_frames,
    }


def fixture(tmp: Path, frames: int) -> Path:
    path = tmp / f"testsrc2-{frames}.y4m"
    subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24",
         "-frames:v", str(frames), "-pix_fmt", "yuv420p", str(path)],
        check=True, timeout=90,
    )
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--accepted", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--frames-boundary", type=int, default=7)
    parser.add_argument("--frames-reuse", type=int, default=48)
    args = parser.parse_args()
    accepted = args.accepted.resolve(strict=True)
    candidate = args.candidate.resolve(strict=True)
    if sha_file(accepted) == sha_file(candidate):
        parser.error("accepted and candidate binaries are identical")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    errors = []

    def compare_phase(name: str, source: Path, frames: int, extra_args, candidate_env=None):
        row = {"phase": name, "frames": frames, "args": [*BASE_ARGS, *extra_args]}
        outputs = {}
        for role, exe in (("accepted", accepted), ("candidate", candidate)):
            output = out / f"{name}-{role}.ivf"
            env = candidate_env if (role == "candidate" and candidate_env) else None
            encode = run_encode(exe, source, output, [*BASE_ARGS, *extra_args], out / f"{name}-{role}.log", env)
            inspected = inspect_output(output, frames) if encode["exit_code"] == 0 else {}
            output.unlink(missing_ok=True)
            outputs[role] = {**encode, **inspected}
            log_text = (out / f"{name}-{role}.log").read_text(errors="replace").lower()
            outputs[role]["memory_error_markers"] = any(
                marker in log_text for marker in ("double free", "corrupted", "malloc_check", "addresssanitizer")
            )
        same = (
            outputs["accepted"].get("frames_ok") and outputs["candidate"].get("frames_ok") and
            outputs["accepted"].get("ivf_sha256") == outputs["candidate"].get("ivf_sha256") and
            outputs["accepted"].get("framemd5_sha256") == outputs["candidate"].get("framemd5_sha256")
        )
        row["outputs"] = outputs
        row["outputs_match"] = bool(same)
        row["candidate_clean"] = (
            outputs["candidate"]["exit_code"] == 0 and outputs["candidate"].get("frames_ok") and
            not outputs["candidate"]["memory_error_markers"]
        )
        row["passed"] = bool(same and row["candidate_clean"] and outputs["accepted"]["exit_code"] == 0)
        rows.append(row)
        with (out / "results.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")
        print(json.dumps({"phase": name, "passed": row["passed"], "outputs_match": row["outputs_match"],
                          "candidate_clean": row["candidate_clean"]}), flush=True)
        if not row["passed"]:
            errors.append(name)
        return row

    with tempfile.TemporaryDirectory(prefix="svt-coeff-lifecycle-") as temp:
        work = Path(temp)
        boundary = fixture(work, args.frames_boundary)
        compare_phase("boundary-7", boundary, args.frames_boundary, ["--pred-struct", "0", "--keyint", "1"])
        compare_phase(
            "eos-cleanup-7", boundary, args.frames_boundary, ["--pred-struct", "0", "--keyint", "1"],
            candidate_env={"MALLOC_CHECK_": "3", "MALLOC_PERTURB_": "165"},
        )
        reuse = fixture(work, args.frames_reuse)
        compare_phase("reuse-48", reuse, args.frames_reuse, ["--pred-struct", "0", "--keyint", "1"])
        compare_phase("inter-control-7", boundary, args.frames_boundary, ["--pred-struct", "2", "--keyint", "24"])

    summary = {
        "accepted_sha256": sha_file(accepted),
        "candidate_sha256": sha_file(candidate),
        "phases": rows,
        "passed": not errors,
        "failed_phases": errors,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"summary": True, "passed": summary["passed"], "failed_phases": errors}))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
