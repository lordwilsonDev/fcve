#!/usr/bin/env python3
"""Run one 4K all-intra encode while sampling process RSS and optional trace log."""
import argparse
import json
import os
import pathlib
import resource
import subprocess
import time

ENCODE_ARGS = ["--preset", "9", "--crf", "30", "--lp", "2", "--pred-struct", "0", "--keyint", "1"]


def read_rss_kib(pid: int):
    try:
        for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--events")
    ap.add_argument("--result", required=True)
    ap.add_argument("--stdout", required=True)
    ap.add_argument("--stderr", required=True)
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--sample-ms", type=float, default=2.0)
    a = ap.parse_args()

    encoder = str(pathlib.Path(a.encoder).resolve())
    input_path = str(pathlib.Path(a.input).resolve())
    output_path = str(pathlib.Path(a.output).resolve())
    cmd = [encoder, "-i", input_path, "-b", output_path, *ENCODE_ARGS]
    env = os.environ.copy()
    if a.events:
        events_path = str(pathlib.Path(a.events).resolve())
        pathlib.Path(events_path).parent.mkdir(parents=True, exist_ok=True)
        if pathlib.Path(events_path).exists():
            pathlib.Path(events_path).unlink()
        env["SVT_TRACE_LOG"] = events_path
    else:
        env.pop("SVT_TRACE_LOG", None)

    start_ns = time.monotonic_ns()
    peak_rss_kib = 0
    peak_ts_ns = start_ns
    samples = 0
    timed_out = False
    with open(a.stdout, "wb") as out_f, open(a.stderr, "wb") as err_f:
        proc = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, env=env)
        next_sample = time.monotonic()
        while proc.poll() is None:
            now = time.monotonic()
            if now >= next_sample:
                rss = read_rss_kib(proc.pid)
                samples += 1
                if rss > peak_rss_kib:
                    peak_rss_kib = rss
                    peak_ts_ns = time.monotonic_ns()
                next_sample = now + a.sample_ms / 1000.0
                if (now - start_ns / 1e9) > a.timeout:
                    timed_out = True
                    proc.kill()
                    break
            time.sleep(min(a.sample_ms / 2000.0, 0.001))
        exit_code = proc.wait()
    end_ns = time.monotonic_ns()
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = {
        "label": a.label,
        "command": cmd,
        "command_string": " ".join(cmd),
        "encode_args": ENCODE_ARGS,
        "start_monotonic_ns": start_ns,
        "end_monotonic_ns": end_ns,
        "peak_monotonic_ns": peak_ts_ns,
        "peak_time_offset_s": round((peak_ts_ns - start_ns) / 1e9, 6),
        "peak_rss_kib": peak_rss_kib,
        "maxrss_kib": usage.ru_maxrss,
        "rss_samples": samples,
        "sample_ms": a.sample_ms,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "events": str(pathlib.Path(a.events).resolve()) if a.events else None,
        "output": output_path,
    }
    pathlib.Path(a.result).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(a.result).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 1 if timed_out or exit_code != 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
