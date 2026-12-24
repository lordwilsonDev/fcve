#!/usr/bin/env python3
"""Run one adversarial kernel control in a bounded systemd cgroup.

The cgroup applies a real physical memory cap (MemoryMax + MemorySwapMax=0) and
an outer wall-time limit.  LEAN_STACK_SIZE_KB is explicitly removed, so no
control depends on the reduced-stack setting.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--memory-mib", type=int, default=512)
    ap.add_argument("--limit", type=int, default=180)
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.command[1:] if a.command and a.command[0] == "--" else a.command
    outdir = pathlib.Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / (a.name + ".stdout")
    err = outdir / (a.name + ".stderr")
    time_file = (outdir / (a.name + ".time")).resolve()
    summary = outdir / (a.name + ".json")
    unit = "fcve-adv-" + re.sub(r"[^A-Za-z0-9_.-]", "-", a.name)
    cwd = os.getcwd()
    timed_cmd = ["/usr/bin/time", "-v", "-o", str(time_file), *cmd]
    srun = [
        "sudo", "systemd-run", "--wait", "--pipe", "--collect",
        f"--unit={unit}",
        f"--property=MemoryMax={a.memory_mib}M",
        "--property=MemorySwapMax=0",
        f"--property=RuntimeMaxSec={a.limit}s",
        "--property=TimeoutStopSec=5s",
        f"--property=WorkingDirectory={cwd}",
        "/usr/bin/env", "-u", "LEAN_STACK_SIZE_KB", "LEAN_NUM_THREADS=1",
        *timed_cmd,
    ]
    res = {
        "case": a.name,
        "command": cmd,
        "memory_mode": "systemd-run cgroup v2 MemoryMax",
        "memory_mib": a.memory_mib,
        "limit_seconds": a.limit,
        "env": {"LEAN_NUM_THREADS": "1", "LEAN_STACK_SIZE_KB": None},
        "timed_out": False,
        "wall_seconds": None,
        "maxrss_kb": None,
        "exit_code": None,
        "signal": None,
        "error": None,
    }
    start = time.monotonic()
    try:
        with out.open("wb") as fo, err.open("wb") as fe:
            cp = subprocess.run(srun, stdout=fo, stderr=fe, timeout=a.limit + 30)
        rc = cp.returncode
        if rc < 0:
            res["signal"] = -rc
            res["exit_code"] = 128 - rc
        else:
            res["exit_code"] = rc
    except subprocess.TimeoutExpired:
        res["timed_out"] = True
        res["exit_code"] = 124
        try:
            subprocess.run(["sudo", "systemctl", "kill", unit], timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    except Exception as exc:  # noqa: BLE001
        res["error"] = str(exc)
    res["wall_seconds"] = round(time.monotonic() - start, 3)
    log = ""
    for path in (out, err):
        if path.exists():
            log += path.read_text(errors="replace") + "\n"
    res["result_lines"] = [
        line for line in log.splitlines()
        if re.search(r"Finished with result|Main process exited|Memory peak|RuntimeMaxSec|oom-kill|timeout", line, re.I)
    ]
    if re.search(r"Finished with result:\s*timeout|result 'timeout'|RuntimeMaxSec", log, re.I):
        res["timed_out"] = True
    if time_file.exists():
        m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", time_file.read_text(errors="replace"))
        if m:
            res["maxrss_kb"] = int(m.group(1))
    summary.write_text(json.dumps(res, indent=2))
    print(json.dumps(res))
    # A non-zero checker exit is expected for negative controls.  The fail-closed
    # classifier reads every JSON summary and log, so the runner always returns 0
    # after recording the result.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
