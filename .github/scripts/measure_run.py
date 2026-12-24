#!/usr/bin/env python3
"""Run one command and measure wall time, peak RSS, exit status and instructions.

The child runs in its own session. On timeout the whole process group is killed.
Peak RSS comes from wait4() on the direct child. When --perf 1 is set, the
command is wrapped with `perf stat -e instructions:u` and the hardware counter is
recorded. If perf does not work, instructions stays null.
"""
import argparse
import json
import os
import resource
import signal
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--limit", type=float, default=600.0)
    ap.add_argument("--memory-mib", type=int, default=0)
    ap.add_argument("--perf", type=int, default=0)
    ap.add_argument("--prefix-json", default="[]")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()

    cmd = args.command
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        ap.error("missing command after --")

    os.makedirs(args.outdir, exist_ok=True)
    prefix = json.loads(args.prefix_json)
    perf_file = os.path.join(args.outdir, args.name + ".perf")
    if args.perf:
        prefix = ["perf", "stat", "-e", "instructions:u", "-x,", "-o", perf_file, "--"] + prefix
    cmd = prefix + cmd

    stdout_path = os.path.join(args.outdir, args.name + ".stdout")
    stderr_path = os.path.join(args.outdir, args.name + ".stderr")
    result_path = os.path.join(args.outdir, args.name + ".json")

    def preexec():
        os.setsid()
        if args.memory_mib > 0:
            lim = args.memory_mib * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (lim, lim))

    result = {
        "command": cmd,
        "limit_seconds": args.limit,
        "memory_mib": args.memory_mib,
        "timed_out": False,
        "wall_seconds": None,
        "maxrss_kb": None,
        "exit_code": None,
        "signal": None,
        "instructions": None,
        "error": None,
    }

    start = time.monotonic()
    try:
        with open(stdout_path, "wb") as out_f, open(stderr_path, "wb") as err_f:
            proc = subprocess.Popen(
                cmd,
                stdout=out_f,
                stderr=err_f,
                preexec_fn=preexec,
                close_fds=True,
            )
            deadline = start + args.limit if args.limit > 0 else None
            status = None
            usage = None
            while True:
                pid, st, ru = os.wait4(proc.pid, os.WNOHANG)
                if pid == proc.pid:
                    status, usage = st, ru
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    result["timed_out"] = True
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    _, st, ru = os.wait4(proc.pid, 0)
                    status, usage = st, ru
                    break
                time.sleep(0.002)
    except Exception as exc:  # noqa: BLE001 - report any launch failure in the record
        result["error"] = str(exc)
        result["wall_seconds"] = round(time.monotonic() - start, 3)
        with open(result_path, "w") as f:
            json.dump(result, f, indent=2)
        print(json.dumps(result))
        return 0

    result["wall_seconds"] = round(time.monotonic() - start, 3)
    if usage is not None:
        result["maxrss_kb"] = usage.ru_maxrss
    if status is not None:
        if os.WIFEXITED(status):
            result["exit_code"] = os.WEXITSTATUS(status)
        elif os.WIFSIGNALED(status):
            result["signal"] = os.WTERMSIG(status)
            result["exit_code"] = 128 + result["signal"]

    if args.perf and os.path.exists(perf_file):
        try:
            with open(perf_file, errors="replace") as f:
                for line in f:
                    if "instructions:u" in line:
                        first = line.split(",", 1)[0].strip()
                        if first.isdigit():
                            result["instructions"] = int(first)
                            break
        except OSError:
            pass

    with open(result_path, "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
