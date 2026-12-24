#!/usr/bin/env python3
"""Run a command under a wall-time and address-space limit, sampling VmRSS every second."""
import argparse, json, os, resource, signal, subprocess, sys, time

def rss_kb(pid):
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--limit", type=float, default=600.0)
    ap.add_argument("--memory-mib", type=int, default=0)
    ap.add_argument("--sample-seconds", type=float, default=1.0)
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.command[1:] if a.command and a.command[0] == "--" else a.command
    os.makedirs(a.outdir, exist_ok=True)
    out = os.path.join(a.outdir, a.name + ".stdout")
    err = os.path.join(a.outdir, a.name + ".stderr")
    samples = os.path.join(a.outdir, a.name + ".rss.csv")
    summary = os.path.join(a.outdir, a.name + ".json")
    res = {"command": cmd, "limit_seconds": a.limit, "memory_mib": a.memory_mib,
           "timed_out": False, "wall_seconds": None, "maxrss_kb": None,
           "peak_sampled_rss_kb": 0, "exit_code": None, "signal": None, "error": None}
    def preexec():
        os.setsid()
        if a.memory_mib > 0:
            lim = a.memory_mib * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
    start = time.monotonic()
    peak = 0
    try:
        with open(out, "wb") as fo, open(err, "wb") as fe, open(samples, "w") as fs:
            fs.write("seconds,rss_kb\n")
            fs.flush()
            p = subprocess.Popen(cmd, stdout=fo, stderr=fe, preexec_fn=preexec, close_fds=True)
            next_sample = start
            status = usage = None
            while True:
                pid, st, ru = os.wait4(p.pid, os.WNOHANG)
                if pid == p.pid:
                    status, usage = st, ru
                    break
                now = time.monotonic()
                if now >= next_sample:
                    r = rss_kb(p.pid)
                    peak = max(peak, r)
                    fs.write(f"{now - start:.3f},{r}\n")
                    fs.flush()
                    next_sample = now + a.sample_seconds
                if a.limit > 0 and now - start >= a.limit:
                    res["timed_out"] = True
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    _, st, ru = os.wait4(p.pid, 0)
                    status, usage = st, ru
                    break
                time.sleep(0.01)
    except Exception as exc:  # noqa: BLE001
        res["error"] = str(exc)
        res["wall_seconds"] = round(time.monotonic() - start, 3)
        with open(summary, "w") as f:
            json.dump(res, f, indent=2)
        print(json.dumps(res)); return 0
    res["wall_seconds"] = round(time.monotonic() - start, 3)
    res["peak_sampled_rss_kb"] = peak
    if usage is not None:
        res["maxrss_kb"] = usage.ru_maxrss
    if status is not None:
        if os.WIFEXITED(status):
            res["exit_code"] = os.WEXITSTATUS(status)
        elif os.WIFSIGNALED(status):
            res["signal"] = os.WTERMSIG(status)
            res["exit_code"] = 128 + res["signal"]
    with open(summary, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res)); return 0

if __name__ == "__main__":
    sys.exit(main())
