#!/usr/bin/env python3
"""Run one command under a combined process-group RSS budget and wall limit.

The command runs in a new process group.  The guard sums RSS for every process
in that group and stops the group on budget or time overflow.  Resource stops
and timeouts are recorded separately and are never proof verdicts.
"""
import argparse
import json
import os
import pathlib
import signal
import subprocess
import sys
import time


def group_rss_kb(pgid: int) -> int:
    out = subprocess.run(
        ["ps", "-axo", "pgid=,rss="],
        check=True,
        text=True,
        capture_output=True,
    ).stdout
    total = 0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) == pgid:
            total += int(parts[1])
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--stdout", required=True)
    ap.add_argument("--stderr", required=True)
    ap.add_argument("--budget-mib", type=int, required=True)
    ap.add_argument("--limit", type=float, required=True)
    ap.add_argument("--cwd", default=".")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    cmd = args.command[1:] if args.command and args.command[0] == "--" else args.command
    if not cmd:
        print("no command given", file=sys.stderr)
        return 2

    out_json = pathlib.Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "command": cmd,
        "cwd": str(pathlib.Path(args.cwd).resolve()),
        "budget_mib": args.budget_mib,
        "limit_seconds": args.limit,
        "timed_out": False,
        "resource_exceeded": False,
        "peak_group_rss_kb": 0,
        "peak_group_rss_bytes": 0,
        "wall_seconds": None,
        "exit_code": None,
        "signal": None,
        "error": None,
    }
    start = time.monotonic()
    proc = None
    try:
        with open(args.stdout, "wb") as fo, open(args.stderr, "wb") as fe:
            proc = subprocess.Popen(
                cmd,
                cwd=args.cwd,
                stdout=fo,
                stderr=fe,
                start_new_session=True,
            )
            budget_kb = args.budget_mib * 1024
            peak = 0
            while proc.poll() is None:
                rss = group_rss_kb(proc.pid)
                peak = max(peak, rss)
                if rss > budget_kb:
                    result["resource_exceeded"] = True
                    break
                if time.monotonic() - start > args.limit:
                    result["timed_out"] = True
                    break
                time.sleep(0.1)
            result["peak_group_rss_kb"] = peak
            result["peak_group_rss_bytes"] = peak * 1024
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()
        rc = proc.returncode
        if rc is not None and rc < 0:
            result["signal"] = -rc
            result["exit_code"] = 128 - rc
        else:
            result["exit_code"] = rc
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    result["wall_seconds"] = round(time.monotonic() - start, 3)
    if result["timed_out"]:
        result["classification"] = "TIMEOUT_NOT_VERDICT"
    elif result["resource_exceeded"]:
        result["classification"] = "RESOURCE_ABORT_NOT_VERDICT"
    elif result["error"]:
        result["classification"] = "TOOL_ERROR"
    elif result["signal"] is not None:
        result["classification"] = "SIGNAL_ABORT_NOT_VERDICT"
    else:
        result["classification"] = "COMPLETED"
    out_json.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
