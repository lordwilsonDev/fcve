#!/usr/bin/env python3
"""Compare upstream, accepted-patch and coefficient-buffer candidate encoders.

Each trial records sampled VmRSS, /usr/bin/time max RSS and wall/CPU clocks.
The trial order alternates forward and reverse on successive trials.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

ENCODE_ARGS = ["--preset", "9", "--crf", "30", "--lp", "2", "--pred-struct", "0", "--keyint", "1"]


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_rss_kib(pid: int) -> int:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def child_pid(ppid: int):
    try:
        children = Path(f"/proc/{ppid}/task/{ppid}/children").read_text().split()
        if children:
            return int(children[0])
    except (OSError, ValueError):
        pass
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
            fields = stat[stat.rfind(")") + 2:].split()
            if int(fields[1]) == ppid:
                return int(entry.name)
        except (OSError, ValueError, IndexError):
            continue
    return None


def parse_time_file(path: Path):
    try:
        line = next((line for line in reversed(path.read_text().splitlines()) if line.strip()), "")
        elapsed, user, system, maxrss = line.split()[:4]
        return {
            "time_elapsed_s": float(elapsed),
            "time_user_s": float(user),
            "time_sys_s": float(system),
            "maxrss_kib": int(maxrss),
        }
    except (OSError, ValueError, IndexError):
        return {"time_elapsed_s": None, "time_user_s": None, "time_sys_s": None, "maxrss_kib": None}


def encode_measured(encoder: Path, source: Path, output: Path, stdout_path: Path, stderr_path: Path,
                    time_path: Path, sample_ms: float = 2.0, timeout: float = 900.0):
    cmd = ["/usr/bin/time", "-f", "%e %U %S %M", "-o", str(time_path), str(encoder), "-i", str(source),
           "-b", str(output), *ENCODE_ARGS]
    started = time.monotonic()
    peak_rss_kib = 0
    samples = 0
    timed_out = False
    encoder_pid = None
    with stdout_path.open("wb") as stdout_f, stderr_path.open("wb") as stderr_f:
        proc = subprocess.Popen(cmd, stdout=stdout_f, stderr=stderr_f)
        while proc.poll() is None:
            if encoder_pid is None:
                encoder_pid = child_pid(proc.pid)
            pid = encoder_pid if encoder_pid else proc.pid
            rss = read_rss_kib(pid)
            if rss:
                samples += 1
                peak_rss_kib = max(peak_rss_kib, rss)
            if time.monotonic() - started > timeout:
                timed_out = True
                proc.kill()
                break
            time.sleep(min(sample_ms / 2000.0, 0.001))
        exit_code = proc.wait()
    wall_seconds = time.monotonic() - started
    result = {
        "cmd": cmd,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "wall_seconds": round(wall_seconds, 6),
        "sampled_peak_rss_kib": peak_rss_kib,
        "rss_samples": samples,
    }
    result.update(parse_time_file(time_path))
    return result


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


def stats(values):
    clean = [v for v in values if v is not None]
    if not clean:
        return {"median": None, "min": None, "max": None, "range": None}
    return {
        "median": statistics.median(clean),
        "min": min(clean),
        "max": max(clean),
        "range": max(clean) - min(clean),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", required=True, type=Path)
    parser.add_argument("--accepted", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=4)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--sample-ms", type=float, default=2.0)
    parser.add_argument("--max-wall-regression", type=float, default=0.05)
    args = parser.parse_args()
    if args.repeat < 3:
        parser.error("need at least 3 trials per variant")
    binaries = {
        "upstream": args.upstream.resolve(strict=True),
        "accepted": args.accepted.resolve(strict=True),
        "candidate": args.candidate.resolve(strict=True),
    }
    if len({sha_file(p) for p in binaries.values()}) != len(binaries):
        parser.error("expected three distinct encoder binaries")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    work = out / "outputs"
    work.mkdir()
    log = out / "trials.jsonl"
    rows = []
    for trial in range(1, args.repeat + 1):
        order = ["upstream", "accepted", "candidate"] if trial % 2 else ["candidate", "accepted", "upstream"]
        for position, variant in enumerate(order, 1):
            label = f"trial{trial}-{variant}"
            output = work / f"{label}.ivf"
            time_path = out / f"{label}.time"
            measured = encode_measured(
                binaries[variant], args.input.resolve(), output,
                out / f"{label}.stdout", out / f"{label}.stderr", time_path, args.sample_ms,
            )
            inspected = inspect_output(output, args.frames) if measured["exit_code"] == 0 and not measured["timed_out"] else {}
            row = {
                "trial": trial, "position": position, "variant": variant,
                "encoder_sha256": sha_file(binaries[variant]), **measured, **inspected,
            }
            output.unlink(missing_ok=True)
            rows.append(row)
            with log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)

    by_variant = {}
    for variant in binaries:
        selected = [row for row in rows if row["variant"] == variant]
        by_variant[variant] = {
            "trials": len(selected),
            "sampled_peak_rss_kib": stats([row.get("sampled_peak_rss_kib") for row in selected]),
            "maxrss_kib": stats([row.get("maxrss_kib") for row in selected]),
            "wall_seconds": stats([row.get("wall_seconds") for row in selected]),
            "time_elapsed_s": stats([row.get("time_elapsed_s") for row in selected]),
            "time_user_s": stats([row.get("time_user_s") for row in selected]),
            "time_sys_s": stats([row.get("time_sys_s") for row in selected]),
            "sampled_peak_rss_mib": stats([row["sampled_peak_rss_kib"] / 1024.0 for row in selected
                                           if row.get("sampled_peak_rss_kib") is not None]),
            "maxrss_mib": stats([row["maxrss_kib"] / 1024.0 for row in selected
                                 if row.get("maxrss_kib") is not None]),
            "all_frames_ok": all(row.get("frames_ok") and row.get("exit_code") == 0 and not row.get("timed_out")
                                 for row in selected),
            "all_exit_zero": all(row.get("exit_code") == 0 and not row.get("timed_out") for row in selected),
        }
    reference = next((row for row in rows if row["variant"] == "upstream" and row.get("frames_ok")), None)
    outputs_equal = reference is not None and all(
        row.get("frames_ok") and row.get("ivf_sha256") == reference.get("ivf_sha256") and
        row.get("framemd5_sha256") == reference.get("framemd5_sha256")
        for row in rows
    )

    accepted = by_variant["accepted"]
    candidate = by_variant["candidate"]
    acc_peak = accepted["sampled_peak_rss_kib"]
    cand_peak = candidate["sampled_peak_rss_kib"]
    paired_drops = []
    for trial in range(1, args.repeat + 1):
        a = next((row["sampled_peak_rss_kib"] for row in rows if row["trial"] == trial and row["variant"] == "accepted"), None)
        c = next((row["sampled_peak_rss_kib"] for row in rows if row["trial"] == trial and row["variant"] == "candidate"), None)
        if a is not None and c is not None:
            paired_drops.append(a - c)
    drop_kib = (acc_peak["median"] - cand_peak["median"]) if acc_peak["median"] is not None and cand_peak["median"] is not None else None
    drop_mib = drop_kib / 1024.0 if drop_kib is not None else None
    repeat_above_baseline = bool(
        acc_peak["min"] is not None and cand_peak["max"] is not None and cand_peak["max"] < acc_peak["min"] and
        paired_drops and min(paired_drops) > acc_peak["range"]
    )
    acc_wall = accepted["wall_seconds"]
    cand_wall = candidate["wall_seconds"]
    throughput_holds = bool(
        acc_wall["median"] is not None and cand_wall["median"] is not None and
        cand_wall["median"] <= acc_wall["median"] * (1.0 + args.max_wall_regression)
    )
    if not outputs_equal:
        decision = "reject-output-mismatch"
    elif not all(by_variant[v]["all_frames_ok"] for v in by_variant):
        decision = "reject-frames-or-exit"
    elif drop_mib is None or drop_mib < 2.0:
        decision = "log-slot-count-only"
    elif not repeat_above_baseline:
        decision = "log-no-repeatable-drop"
    elif not throughput_holds:
        decision = "log-throughput-regression"
    else:
        decision = "promote"

    summary = {
        "input": str(args.input.resolve()),
        "input_sha256": sha_file(args.input.resolve()),
        "frames": args.frames,
        "repeat": args.repeat,
        "max_wall_regression": args.max_wall_regression,
        "encode_args": ENCODE_ARGS,
        "machine": os.uname().machine,
        "platform": os.uname().sysname + " " + os.uname().release,
        "binaries": {role: {"path": str(path), "sha256": sha_file(path)} for role, path in binaries.items()},
        "rows": rows,
        "by_variant": by_variant,
        "outputs_equal": outputs_equal,
        "reference_ivf_sha256": reference.get("ivf_sha256") if reference else None,
        "reference_framemd5_sha256": reference.get("framemd5_sha256") if reference else None,
        "incremental_candidate_vs_accepted": {
            "sampled_peak_rss_drop_kib": drop_kib,
            "sampled_peak_rss_drop_mib": drop_mib,
            "paired_drops_kib": paired_drops,
            "median_maxrss_drop_kib": (accepted["maxrss_kib"]["median"] - candidate["maxrss_kib"]["median"])
            if accepted["maxrss_kib"]["median"] is not None and candidate["maxrss_kib"]["median"] is not None else None,
            "median_wall_seconds_delta": (cand_wall["median"] - acc_wall["median"])
            if cand_wall["median"] is not None and acc_wall["median"] is not None else None,
            "repeat_above_baseline": repeat_above_baseline,
            "throughput_holds": throughput_holds,
        },
        "decision": decision,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"summary": True, "decision": decision, "drop_mib": drop_mib,
                      "outputs_equal": outputs_equal, "repeat_above_baseline": repeat_above_baseline,
                      "throughput_holds": throughput_holds, "by_variant": by_variant}))
    if not outputs_equal or not all(by_variant[v]["all_exit_zero"] for v in by_variant):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
