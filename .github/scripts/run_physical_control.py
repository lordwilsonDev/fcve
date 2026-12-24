#!/usr/bin/env python3
"""Run one bounded systemd-cgroup experiment and record memory evidence.

The outer process creates a cgroup with MemoryMax + MemorySwapMax=0 and a
RuntimeMaxSec wall-time limit.  Inside that cgroup, this script runs a small
sampler alongside the command.  The sampler records cgroup memory.current,
memory.peak, memory.events, the parent/ancestor cgroup limits, and host memory
from /proc/meminfo.  It also samples process-tree RSS every second.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import time


CGROUP_ROOT = pathlib.Path("/sys/fs/cgroup")
HOST_MEM_KEYS = {
    "MemTotal", "MemFree", "MemAvailable", "Buffers", "Cached",
    "SwapCached", "SwapTotal", "SwapFree", "Shmem", "SReclaimable",
}
SAMPLE_SECONDS = 1.0


def _read(path):
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return None


def _read_int(path):
    value = _read(path)
    if value is None or value == "max":
        return value
    try:
        return int(value)
    except ValueError:
        return value


def _read_events(path):
    text = _read(path)
    if text is None:
        return None
    events = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                events[parts[0]] = int(parts[1])
            except ValueError:
                events[parts[0]] = parts[1]
    return events


def _host_meminfo():
    out = {}
    try:
        for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].rstrip(":") in HOST_MEM_KEYS:
                out[parts[0].rstrip(":") + "_kB"] = int(parts[1])
    except (OSError, ValueError):
        return None
    return out


def _cgroup_dir():
    text = _read("/proc/self/cgroup") or ""
    for line in text.splitlines():
        if line.startswith("0::"):
            rel = line[3:].strip().lstrip("/")
            return (CGROUP_ROOT / rel).resolve()
    return None


def _cgroup_chain(cg):
    chain = []
    cur = cg
    while cur and (cur == CGROUP_ROOT or CGROUP_ROOT in cur.parents):
        rel = "/" if cur == CGROUP_ROOT else str(cur.relative_to(CGROUP_ROOT))
        chain.append({
            "path": rel,
            "memory_max": _read_int(cur / "memory.max"),
            "memory_swap_max": _read_int(cur / "memory.swap.max"),
            "memory_current": _read_int(cur / "memory.current"),
            "memory_peak": _read_int(cur / "memory.peak"),
            "memory_events": _read_events(cur / "memory.events"),
        })
        if cur == CGROUP_ROOT:
            break
        cur = cur.parent
    return chain


def _snapshot(cg):
    chain = _cgroup_chain(cg) if cg else []
    return {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "proc_self_cgroup": _read("/proc/self/cgroup"),
        "cgroup_dir": str(cg) if cg else None,
        "memory_max": _read_int(cg / "memory.max") if cg else None,
        "memory_swap_max": _read_int(cg / "memory.swap.max") if cg else None,
        "memory_current": _read_int(cg / "memory.current") if cg else None,
        "memory_peak": _read_int(cg / "memory.peak") if cg else None,
        "memory_events": _read_events(cg / "memory.events") if cg else None,
        "cgroup_chain": chain,
        "parent_cgroup": chain[1] if len(chain) > 1 else None,
        "host_meminfo": _host_meminfo(),
    }


def _proc_rss_kb(pid):
    try:
        for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def _children(pid):
    out = []
    try:
        for child_file in pathlib.Path(f"/proc/{pid}/task").glob("*/children"):
            for item in (_read(child_file) or "").split():
                if item.isdigit():
                    out.append(int(item))
    except OSError:
        pass
    return out


def _tree_rss_kb(pid, seen=None):
    if seen is None:
        seen = set()
    if pid in seen:
        return 0
    seen.add(pid)
    total = _proc_rss_kb(pid)
    for child in _children(pid):
        total += _tree_rss_kb(child, seen)
    return total


def _events_int(events, key):
    if not isinstance(events, dict):
        return 0
    try:
        return int(events.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0


def _oom_total(events):
    return _events_int(events, "oom_kill") + _events_int(events, "oom_group_kill")


def _oom_killed(probe):
    if not isinstance(probe, dict):
        return False
    return bool(probe.get("cgroup_oom_kill"))


def inside_probe(prefix, time_file, cmd):
    cg = _cgroup_dir()
    start = _snapshot(cg)
    prefix_path = pathlib.Path(prefix)
    start_file = pathlib.Path(str(prefix_path) + ".cgroup.start.json")
    summary_file = pathlib.Path(str(prefix_path) + ".cgroup.json")
    samples_file = pathlib.Path(str(prefix_path) + ".cgroup.samples.csv")
    start_file.write_text(json.dumps(start, indent=2) + "\n")
    payload = {
        "start": start,
        "end": None,
        "samples": 0,
        "sample_seconds": SAMPLE_SECONDS,
        "samples_csv": str(samples_file),
        "peak_sampled_cgroup_current_bytes": 0,
        "peak_sampled_process_rss_kb": 0,
        "max_memory_events": {},
        "cgroup_oom_kill": False,
        "error": None,
    }
    summary_file.write_text(json.dumps(payload, indent=2) + "\n")
    timed_cmd = ["/usr/bin/time", "-v", "-o", str(time_file), *cmd]
    peak_current = 0
    peak_rss = 0
    max_events = {}
    start_time = time.monotonic()
    next_sample = start_time
    proc = None
    rc = 1
    try:
        proc = subprocess.Popen(timed_cmd)
        with samples_file.open("w") as fs:
            fs.write(
                "seconds,cgroup_memory_current_bytes,cgroup_memory_peak_bytes,"
                "process_tree_rss_kb,memory_events_oom_kill,memory_events_max\n"
            )
            fs.flush()

            def take_sample():
                nonlocal peak_current, peak_rss
                now = time.monotonic() - start_time
                cur = _read_int(cg / "memory.current") if cg else None
                peak = _read_int(cg / "memory.peak") if cg else None
                events = (_read_events(cg / "memory.events") if cg else None) or {}
                rss = _tree_rss_kb(proc.pid)
                if isinstance(cur, int):
                    peak_current = max(peak_current, cur)
                if isinstance(peak, int):
                    peak_current = max(peak_current, peak)
                peak_rss = max(peak_rss, rss)
                for key, value in events.items():
                    try:
                        max_events[key] = max(int(max_events.get(key, 0)), int(value))
                    except (TypeError, ValueError):
                        pass
                fs.write(
                    f"{now:.3f},{cur},{peak},{rss},"
                    f"{_events_int(events, 'oom_kill')},{_events_int(events, 'max')}\n"
                )
                fs.flush()
                payload["samples"] += 1

            while True:
                if proc.poll() is not None:
                    take_sample()
                    break
                now = time.monotonic()
                if now >= next_sample:
                    take_sample()
                    next_sample = now + SAMPLE_SECONDS
                time.sleep(0.05)
        rc = proc.wait()
    except Exception as exc:  # noqa: BLE001
        payload["error"] = str(exc)
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
            rc = proc.wait()
    end = _snapshot(cg)
    payload["end"] = end
    payload["peak_sampled_cgroup_current_bytes"] = peak_current
    payload["peak_sampled_process_rss_kb"] = peak_rss
    payload["max_memory_events"] = max_events
    start_events = (start.get("memory_events") or {})
    end_events = (end.get("memory_events") or {})
    start_oom = _oom_total(start_events)
    end_oom = _oom_total(end_events)
    max_oom = _events_int(max_events, "oom_kill") + _events_int(max_events, "oom_group_kill")
    start_chain_oom = {
        (entry or {}).get("path"): _oom_total((entry or {}).get("memory_events"))
        for entry in (start.get("cgroup_chain") or [])
    }
    chain_increased = any(
        _oom_total((entry or {}).get("memory_events")) > start_chain_oom.get((entry or {}).get("path"), 0)
        for entry in (end.get("cgroup_chain") or [])
    )
    payload["cgroup_oom_kill"] = (
        end_oom > start_oom or max_oom > start_oom or chain_increased
    )
    payload["outer_exit_code"] = rc if rc >= 0 else 128 - rc
    summary_file.write_text(json.dumps(payload, indent=2) + "\n")
    return rc if rc >= 0 else 128 - rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir")
    ap.add_argument("--name")
    ap.add_argument("--memory-mib", type=int, default=512)
    ap.add_argument("--limit", type=int, default=180)
    ap.add_argument("--inside-probe", action="store_true")
    ap.add_argument("--probe-prefix")
    ap.add_argument("--time-file")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.command[1:] if a.command and a.command[0] == "--" else a.command
    if a.inside_probe:
        if not a.probe_prefix or not a.time_file:
            print("inside probe requires --probe-prefix and --time-file", file=sys.stderr)
            return 2
        return inside_probe(a.probe_prefix, a.time_file, cmd)

    if not a.outdir or not a.name:
        print("outer run requires --outdir and --name", file=sys.stderr)
        return 2
    outdir = pathlib.Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / (a.name + ".stdout")
    err = outdir / (a.name + ".stderr")
    time_file = (outdir / (a.name + ".time")).resolve()
    summary = outdir / (a.name + ".json")
    probe_prefix = outdir / a.name
    unit = "fcve-adv-" + re.sub(r"[^A-Za-z0-9_.-]", "-", a.name) + f"-{os.getpid()}"
    cwd = os.getcwd()
    inner_cmd = [
        sys.executable,
        str(pathlib.Path(__file__).resolve()),
        "--inside-probe",
        "--probe-prefix", str(probe_prefix),
        "--time-file", str(time_file),
        "--",
        *cmd,
    ]
    srun = [
        "sudo", "systemd-run", "--wait", "--pipe",
        f"--unit={unit}",
        f"--property=MemoryMax={a.memory_mib}M",
        "--property=MemorySwapMax=0",
        f"--property=RuntimeMaxSec={a.limit}s",
        "--property=TimeoutStopSec=5s",
        f"--property=WorkingDirectory={cwd}",
        "/usr/bin/env", "-u", "LEAN_STACK_SIZE_KB", "LEAN_NUM_THREADS=1",
        *inner_cmd,
    ]
    res = {
        "case": a.name,
        "command": cmd,
        "memory_mode": "systemd-run cgroup v2 MemoryMax with inside-cgroup sampler",
        "memory_mib": a.memory_mib,
        "limit_seconds": a.limit,
        "env": {"LEAN_NUM_THREADS": "1", "LEAN_STACK_SIZE_KB": None},
        "timed_out": False,
        "wall_seconds": None,
        "maxrss_kb": None,
        "exit_code": None,
        "signal": None,
        "error": None,
        "systemd_unit": unit,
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

    # Query the transient unit before cleanup so the systemd view is preserved.
    try:
        show = subprocess.run(
            ["sudo", "systemctl", "show", unit,
             "--property=MemoryPeak,MemoryCurrent,MemoryMax,MemorySwapMax,"
             "Result,ExecMainStatus,LoadState,ActiveState"],
            capture_output=True, text=True, timeout=10,
        )
        props = {}
        for line in show.stdout.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                props[key] = value
        res["systemd_show"] = props
    except Exception as exc:  # noqa: BLE001
        res["systemd_show_error"] = str(exc)
    for action in ("stop", "reset-failed"):
        try:
            subprocess.run(["sudo", "systemctl", action, unit], timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    probe_file = outdir / (a.name + ".cgroup.json")
    if probe_file.exists():
        try:
            probe = json.loads(probe_file.read_text())
            res["cgroup_probe"] = probe
            res["cgroup_oom_kill"] = _oom_killed(probe)
            res["cgroup_memory_peak_bytes"] = (
                (probe.get("end") or {}).get("memory_peak")
                or probe.get("peak_sampled_cgroup_current_bytes")
            )
            res["peak_sampled_process_rss_kb"] = probe.get("peak_sampled_process_rss_kb")
            res["parent_cgroup"] = (probe.get("start") or {}).get("parent_cgroup")
            res["host_meminfo"] = (probe.get("start") or {}).get("host_meminfo")
        except Exception as exc:  # noqa: BLE001
            res["cgroup_probe_error"] = str(exc)
    else:
        res["cgroup_probe_error"] = f"missing {probe_file.name}"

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
    summary.write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res))
    # A non-zero checker exit is expected for negative controls.  The fail-closed
    # classifier reads every JSON summary and log, so the runner always returns 0
    # after recording the result.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
