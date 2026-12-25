#!/usr/bin/env python3
"""Run the 4K all-intra physical-memory cap test with swap disabled."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_output(path: Path, expected_frames: int):
    if not path.is_file() or path.stat().st_size <= 32:
        return {"decode_exit": None, "decoded_frames": 0, "ivf_sha256": None, "framemd5_sha256": None}
    decoded = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
        capture_output=True, timeout=120,
    )
    frames = sum(1 for line in decoded.stdout.splitlines() if line and not line.startswith(b"#"))
    return {
        "decode_exit": decoded.returncode,
        "decoded_frames": frames,
        "ivf_sha256": sha_file(path),
        "framemd5_sha256": hashlib.sha256(decoded.stdout).hexdigest(),
        "frames_ok": decoded.returncode == 0 and frames == expected_frames,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--control", required=True, type=Path)
    parser.add_argument("--accepted", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--budget-mib", type=int, default=260)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--frames", type=int, default=120)
    args = parser.parse_args()
    control = args.control.resolve(strict=True)
    binaries = {"accepted": args.accepted.resolve(strict=True), "candidate": args.candidate.resolve(strict=True)}
    fixture = args.fixture.resolve(strict=True)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    for trial in range(1, args.trials + 1):
        order = ["accepted", "candidate"] if trial % 2 else ["candidate", "accepted"]
        for variant in order:
            name = f"cap-{args.budget_mib}-trial{trial}-{variant}"
            ivf = out / f"{name}.ivf"
            cmd = [
                sys.executable, str(control), "--outdir", str(out), "--name", name,
                "--memory-mib", str(args.budget_mib), "--limit", str(args.limit), "--",
                str(binaries[variant]), "-i", str(fixture), "-b", str(ivf),
                "--preset", "9", "--crf", "30", "--lp", "2", "--pred-struct", "0", "--keyint", "1",
            ]
            try:
                subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               timeout=args.limit + 45)
            except subprocess.TimeoutExpired:
                pass
            result_path = out / f"{name}.json"
            result = json.loads(result_path.read_text()) if result_path.is_file() else {}
            systemd = result.get("systemd_show") or {}
            cgroup_start = ((result.get("cgroup_probe") or {}).get("start") or {})
            result_lines = result.get("result_lines") or []
            oom_killed = bool(
                result.get("cgroup_oom_kill") or systemd.get("Result") == "oom-kill" or
                any("oom-kill" in line for line in result_lines)
            )
            row = {
                "trial": trial, "variant": variant,
                "exit_code": result.get("exit_code"),
                "timed_out": result.get("timed_out"),
                "oom_killed": oom_killed,
                "cgroup_oom_kill": result.get("cgroup_oom_kill"),
                "wall_seconds": result.get("wall_seconds"),
                "maxrss_kb": result.get("maxrss_kb"),
                "cgroup_memory_peak_bytes": result.get("cgroup_memory_peak_bytes"),
                "memory_max": cgroup_start.get("memory_max"),
                "memory_swap_max": cgroup_start.get("memory_swap_max"),
                "result_lines": [line for line in result_lines if not line.startswith("Encoding")],
            }
            if row["exit_code"] == 0 and not row["timed_out"] and not oom_killed:
                row.update(inspect_output(ivf, args.frames))
                row["passed"] = bool(row.get("frames_ok"))
            else:
                row["passed"] = False
            ivf.unlink(missing_ok=True)
            rows.append(row)
            with (out / "results.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)

    def successful(variant):
        return [r for r in rows if r["variant"] == variant and r["passed"]]

    accepted_ok = successful("accepted")
    candidate_ok = successful("candidate")
    candidate_rows = [r for r in rows if r["variant"] == "candidate"]
    candidate_hashes = {(r.get("ivf_sha256"), r.get("framemd5_sha256")) for r in candidate_ok}
    accepted_hashes = {(r.get("ivf_sha256"), r.get("framemd5_sha256")) for r in accepted_ok}
    expected_limit = args.budget_mib * 1024 * 1024
    candidate_passed = (
        len(candidate_ok) == args.trials and len(candidate_hashes) == 1 and
        all(r.get("memory_max") == expected_limit and str(r.get("memory_swap_max")) == "0"
            for r in candidate_rows) and
        (not accepted_ok or candidate_hashes.issubset(accepted_hashes))
    )
    summary = {
        "budget_mib": args.budget_mib,
        "trials": args.trials,
        "frames": args.frames,
        "fixture_sha256": sha_file(fixture),
        "rows": rows,
        "accepted_passed_trials": len(accepted_ok),
        "candidate_passed_trials": len(candidate_ok),
        "candidate_hashes": sorted([list(v) for v in candidate_hashes]),
        "accepted_hashes": sorted([list(v) for v in accepted_hashes]),
        "candidate_passed": candidate_passed,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"summary": True, "candidate_passed": candidate_passed,
                      "accepted_passed_trials": len(accepted_ok),
                      "candidate_passed_trials": len(candidate_ok)}))
    return 0 if candidate_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
