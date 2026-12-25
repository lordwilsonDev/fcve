#!/usr/bin/env python3
"""Run an encoder with PCS trace events and sample RSS to count live PCS at peak."""
import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

ENCODE_ARGS = ["--preset", "9", "--crf", "30", "--lp", "2", "--pred-struct", "0", "--keyint", "1"]


def read_rss_kib(pid: int) -> int:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--encoder", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--sample-ms", type=float, default=1.0)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    ivf = args.out / "trace.ivf"
    stderr_path = args.out / "trace.stderr"
    env = os.environ.copy()
    env["SVT_PCS_TRACE"] = "1"
    start = time.monotonic()
    with stderr_path.open("wb") as err_f:
        proc = subprocess.Popen(
            [str(args.encoder), "-i", str(args.input), "-b", str(ivf), *ENCODE_ARGS],
            stdout=subprocess.DEVNULL, stderr=err_f, env=env,
        )
        peak = 0
        peak_t = start
        samples = 0
        while proc.poll() is None:
            rss = read_rss_kib(proc.pid)
            if rss:
                samples += 1
                if rss > peak:
                    peak = rss
                    peak_t = time.monotonic()
            time.sleep(max(args.sample_ms / 1000.0, 0.0005))
        rc = proc.wait()
    end = time.monotonic()
    events = []
    for line in stderr_path.read_text(errors="replace").splitlines():
        if not line.startswith("PCS_TRACE "):
            continue
        parts = line.split()
        rec = {"kind": parts[1]}
        for item in parts[2:]:
            k, _, v = item.partition("=")
            rec[k] = v
        rec["t"] = float(rec["t"])
        events.append(rec)
    events.sort(key=lambda e: e["t"])
    groups = {
        "parent_pcs": ("PARENT_PCS_GET", "PARENT_PCS_PUT"),
        "child_pcs": ("CHILD_PCS_GET", "CHILD_PCS_PUT"),
        "enc_dec_or_coeff": ("ENC_DEC_GET", "ENC_DEC_PUT"),
    }
    counts = {}
    for name, (inc, dec) in groups.items():
        active = 0
        max_active = 0
        at_peak = 0
        for e in events:
            if e["kind"] == inc:
                active += 1
                max_active = max(max_active, active)
            elif e["kind"] == dec:
                active -= 1
            if e["t"] <= peak_t:
                at_peak = active
        counts[name] = {"active_at_peak": at_peak, "max_active": max_active}
    coeff_sets = sum(1 for e in events if e["kind"] == "COEFF_SET_ALLOC" and e["t"] <= peak_t)
    coeff_frees = sum(1 for e in events if e["kind"] == "COEFF_SET_FREE" and e["t"] <= peak_t)
    near = [e for e in events if abs(e["t"] - peak_t) <= 0.08]
    summary = {
        "encoder": str(args.encoder),
        "encoder_sha256": hashlib.sha256(args.encoder.read_bytes()).hexdigest(),
        "exit_code": rc,
        "wall_seconds": round(end - start, 6),
        "sampled_peak_rss_kib": peak,
        "sampled_peak_rss_mib": round(peak / 1024.0, 4),
        "peak_t": peak_t,
        "samples": samples,
        "event_count": len(events),
        "events_at_peak": counts,
        "coeff_sets_alive_at_peak": coeff_sets - coeff_frees,
        "events_near_peak": [
            {"kind": e["kind"], "frame": e.get("frame"), "t_delta": round(e["t"] - peak_t, 6),
             "ptr": e.get("ptr")}
            for e in near[:40]
        ],
        "ivf_sha256": hashlib.sha256(ivf.read_bytes()).hexdigest() if ivf.exists() else None,
    }
    (args.out / "trace_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if rc == 0 else rc


if __name__ == "__main__":
    raise SystemExit(main())
