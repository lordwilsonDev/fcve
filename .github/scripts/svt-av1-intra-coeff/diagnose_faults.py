#!/usr/bin/env python3
"""Measure system time, minor faults and mmap/munmap/madvise/brk syscall counts."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

ENCODE_ARGS = ["--preset", "9", "--crf", "30", "--lp", "2", "--pred-struct", "0", "--keyint", "1"]
SYSCALLS = ("mmap", "munmap", "madvise", "brk", "mmap2", "mremap")


def parse_time(path: Path) -> dict:
    line = next((line for line in reversed(path.read_text().splitlines()) if line.strip()), "")
    fields = line.split()
    if len(fields) < 6:
        return {"raw": line}
    return {
        "elapsed_s": float(fields[0]),
        "user_s": float(fields[1]),
        "sys_s": float(fields[2]),
        "maxrss_kib": int(fields[3]),
        "minor_faults": int(fields[4]),
        "major_faults": int(fields[5]),
    }


def parse_strace(path: Path) -> dict:
    result = {}
    if not path.is_file():
        return result
    for line in path.read_text().splitlines():
        match = re.match(r"^\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+(\d+)(?:\s+(\d+))?\s+(\w+)\s*$", line)
        if not match:
            continue
        name = match.group(6)
        if name in SYSCALLS:
            result[name] = {
                "time_s": float(match.group(2)),
                "calls": int(match.group(4)),
                "errors": int(match.group(5) or 0),
            }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", action="append", required=True, help="name=path")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--frames", type=int, default=120)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    variants = []
    for item in args.variant:
        name, path = item.split("=", 1)
        variants.append((name, Path(path).resolve(strict=True)))
    rows = {}
    for name, binary in variants:
        base = out / name
        base.mkdir()
        output = base / "out.ivf"
        time_path = base / "time.txt"
        time_cmd = ["/usr/bin/time", "-f", "%e %U %S %M %R %F", "-o", str(time_path),
                    str(binary), "-i", str(args.input.resolve()), "-b", str(output), *ENCODE_ARGS]
        proc = subprocess.run(time_cmd, stdout=subprocess.DEVNULL, stderr=(base / "time.stderr").open("wb"), timeout=900)
        row = {"exit_code": proc.returncode, **parse_time(time_path)}
        trace_path = base / "strace.txt"
        trace_cmd = ["strace", "-f", "-c", "-e", "trace=mmap,munmap,madvise,brk,mmap2,mremap",
                     "-o", str(trace_path), str(binary), "-i", str(args.input.resolve()),
                     "-b", str(base / "strace.ivf"), *ENCODE_ARGS]
        trace = subprocess.run(trace_cmd, stdout=subprocess.DEVNULL, stderr=(base / "strace.stderr").open("wb"), timeout=900)
        row["strace_exit_code"] = trace.returncode
        row["syscalls"] = parse_strace(trace_path)
        rows[name] = row
        print(json.dumps({"variant": name, **row}), flush=True)
    accepted = rows.get("accepted")
    deltas = {}
    if accepted:
        for name, row in rows.items():
            if name == "accepted":
                continue
            calls = {}
            for syscall in SYSCALLS:
                calls[syscall] = (row["syscalls"].get(syscall, {}).get("calls", 0) -
                                  accepted["syscalls"].get(syscall, {}).get("calls", 0))
            deltas[name] = {
                "minor_faults_delta": row.get("minor_faults", 0) - accepted.get("minor_faults", 0),
                "major_faults_delta": row.get("major_faults", 0) - accepted.get("major_faults", 0),
                "sys_s_delta": row.get("sys_s", 0.0) - accepted.get("sys_s", 0.0),
                "user_s_delta": row.get("user_s", 0.0) - accepted.get("user_s", 0.0),
                "syscall_calls_delta": calls,
                "minor_faults_per_frame": (row.get("minor_faults", 0) - accepted.get("minor_faults", 0)) / args.frames,
            }
    result = {"input": str(args.input.resolve()), "frames": args.frames, "variants": rows, "deltas_vs_accepted": deltas}
    (out / "diagnostics.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"diagnostics": True, "deltas_vs_accepted": deltas}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
