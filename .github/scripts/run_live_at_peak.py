#!/usr/bin/env python3
"""Run one 4K all-intra encode, sample RSS, and summarize allocations alive at
the peak RSS sample. Diagnostic script for CI only.
"""
import argparse
import csv
import json
import re
import resource
import subprocess
import time
from collections import defaultdict
from pathlib import Path

# Pool/report groups requested for lifecycle rows.
INTERESTING_TAGS = [
    "input_cmd_resource_ptr",
    "input_buffer_resource_ptr",
    "input_y8b_buffer_resource_ptr",
    "pa_reference_picture_pool_ptr",
    "reference_picture_pool_ptr",
    "tpl_reference_picture_pool_ptr",
    "enc_dec_pool_ptr",
    "enc_dec_recon_pic",
    "enc_dec_coeff_pool",
    "output_recon_buffer_resource_ptr",
    "picture_control_set_pool_ptr",
    "pcs_member",
    "pcs_bitstream",
    "md_scratch",
    "md_tx_recon_coeff",
    "md_tx_recon",
    "md_tx_quant_coeff",
    "md_coeff_tmp",
    "md_recon_tmp",
    "md_cand_pred",
    "md_cand_rec_coeff",
    "md_cand_quant",
]

STAGE_NAMES = {
    "input_cmd_resource_ptr": "input command wrapper pool",
    "input_buffer_resource_ptr": "input frame buffer pool (UV + 16-bit Y)",
    "input_y8b_buffer_resource_ptr": "input luma 8-bit buffer pool (shared by PCS and PA ref)",
    "pa_reference_picture_pool_ptr": "PA reference object pool",
    "reference_picture_pool_ptr": "reference picture pool",
    "tpl_reference_picture_pool_ptr": "TPL reference pool",
    "enc_dec_pool_ptr": "enc-dec object pool (holder of recon + coeff)",
    "enc_dec_recon_pic": "recon surface in enc-dec pool",
    "enc_dec_coeff_pool": "quantized coeff pool in enc-dec pool",
    "output_recon_buffer_resource_ptr": "output recon pool (off)",
    "picture_control_set_pool_ptr": "picture control set pool",
    "pcs_member": "picture control set members",
    "pcs_bitstream": "bitstream buffer in PCS",
    "md_scratch": "mode-decision scratch (thread context)",
    "md_tx_recon_coeff": "MD tx recon coeff pool",
    "md_tx_recon": "MD tx recon pool",
    "md_tx_quant_coeff": "MD tx quant coeff pool",
    "md_coeff_tmp": "MD per-block coeff temp pool",
    "md_recon_tmp": "MD per-block recon temp pool",
    "md_cand_pred": "MD candidate prediction pool",
    "md_cand_rec_coeff": "MD candidate recon coeff pool",
    "md_cand_quant": "MD candidate quant pool",
}

# Inner allocations inherit the surrounding resource pool for last-use lookup.
POOL_PARENT = {
    "enc_dec_recon_pic": "enc_dec_pool_ptr",
    "enc_dec_coeff_pool": "enc_dec_pool_ptr",
    "pcs_member": "picture_control_set_pool_ptr",
    "pcs_bitstream": "picture_control_set_pool_ptr",
}

MD_TAGS = {
    "md_scratch",
    "md_tx_recon_coeff",
    "md_tx_recon",
    "md_tx_quant_coeff",
    "md_coeff_tmp",
    "md_recon_tmp",
    "md_cand_pred",
    "md_cand_rec_coeff",
    "md_cand_quant",
}

ALLOC_RE = re.compile(r"FCVE_ALLOC t_us=(\d+) ptr=(0x[0-9a-fA-F]+) size=(\d+) tag=(\S+) site=(\S+)")
FREE_RE = re.compile(r"FCVE_FREE t_us=(\d+) ptr=(0x[0-9a-fA-F]+)")
RESOURCE_RE = re.compile(r"FCVE_RESOURCE t_us=(\d+) ptr=(0x[0-9a-fA-F]+) count=(\d+) tag=(\S+)")
TAKE_RE = re.compile(r"FCVE_TAKE t_us=(\d+) resource=(0x[0-9a-fA-F]+) obj=(0x[0-9a-fA-F]+)")
RETURN_RE = re.compile(r"FCVE_RETURN t_us=(\d+) resource=(0x[0-9a-fA-F]+) obj=(0x[0-9a-fA-F]+)")
POOLS_RE = re.compile(r"FCVE_POOLS (.*)")


def read_status(pid: int):
    rss = None
    hwm = None
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1])
            elif line.startswith("VmHWM:"):
                hwm = int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass
    return rss, hwm


def run_encode(args, evidence: Path) -> None:
    command = [
        args.encoder,
        "-i", args.input,
        "-b", args.output,
        "--preset", "9",
        "--lp", "2",
        "--crf", "30",
        "--pred-struct", "0",
        "--keyint", "1",
        "--avif", "0",
    ]
    (evidence / "exact-command.txt").write_text(" ".join(command) + "\n")
    log_path = evidence / "raw-events.log"
    timeline_path = evidence / "rss-timeline.tsv"
    samples = []
    with log_path.open("wb") as log_file:
        start_wall_us = time.time_ns() // 1000
        start_unix = time.time()
        p = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=log_file)
        while p.poll() is None:
            rss, hwm = read_status(p.pid)
            if rss is not None:
                samples.append((time.time_ns() // 1000, rss, hwm or 0))
            time.sleep(0.005)
        p.wait()
        end_wall_us = time.time_ns() // 1000
    with timeline_path.open("w") as f:
        f.write("t_us\tvm_rss_kib\tvm_hwm_kib\n")
        for t, rss, hwm in samples:
            f.write(f"{t}\t{rss}\t{hwm}\n")
    max_usage = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    peak_sample = max(samples, key=lambda x: x[1]) if samples else (0, 0, 0)
    peak_hwm = max((hwm for _, _, hwm in samples), default=0)
    meta = {
        "command": command,
        "start_unix": start_unix,
        "start_unix_us": start_wall_us,
        "end_unix_us": end_wall_us,
        "exit_code": p.returncode,
        "sample_count": len(samples),
        "sample_interval_ms": 5,
        "peak_sample_rss_kib": peak_sample[1] if samples else None,
        "peak_sample_hwm_kib": peak_sample[2] if samples else None,
        "peak_sample_t_us": peak_sample[0] if samples else None,
        "max_sampled_vm_hwm_kib": peak_hwm,
        "rusage_maxrss_kib": max_usage,
        "peak_sample_seconds_from_start": (peak_sample[0] - start_wall_us) / 1e6 if samples else None,
        "recon_output": "off (no --recon option)",
        "avif": "off (--avif 0)",
    }
    (evidence / "run-meta.json").write_text(json.dumps(meta, indent=2) + "\n")


def parse_events(evidence: Path):
    events = []
    resources = {}
    pool_counts_line = None
    with (evidence / "raw-events.log").open(errors="replace") as f:
        for line_no, line in enumerate(f):
            m = POOLS_RE.search(line)
            if m:
                pool_counts_line = m.group(1).strip()
                continue
            m = RESOURCE_RE.search(line)
            if m:
                t, ptr, count, tag = int(m.group(1)), m.group(2), int(m.group(3)), m.group(4)
                resources[ptr] = {"tag": tag, "count": count, "t_us": t}
                continue
            m = ALLOC_RE.search(line)
            if m:
                events.append((int(m.group(1)), line_no, "alloc", {
                    "ptr": m.group(2),
                    "size": int(m.group(3)),
                    "tag": m.group(4),
                    "site": m.group(5),
                }))
                continue
            m = FREE_RE.search(line)
            if m:
                events.append((int(m.group(1)), line_no, "free", {"ptr": m.group(2)}))
                continue
            m = TAKE_RE.search(line)
            if m:
                events.append((int(m.group(1)), line_no, "take", {
                    "resource": m.group(2),
                    "obj": m.group(3),
                }))
                continue
            m = RETURN_RE.search(line)
            if m:
                events.append((int(m.group(1)), line_no, "return", {
                    "resource": m.group(2),
                    "obj": m.group(3),
                }))
                continue
    events.sort(key=lambda e: (e[0], e[1]))
    return events, resources, pool_counts_line


def build_lifetimes(events):
    active = {}
    lifetimes = []
    for t, _, kind, data in events:
        if kind == "alloc":
            rec = dict(data)
            rec["alloc_us"] = t
            rec["free_us"] = None
            active[data["ptr"]] = rec
            lifetimes.append(rec)
        elif kind == "free":
            rec = active.pop(data["ptr"], None)
            if rec is not None:
                rec["free_us"] = t
    return lifetimes


def snapshot_at(events, peak_us):
    active = {}
    for t, _, kind, data in events:
        if t > peak_us:
            break
        if kind == "alloc":
            rec = dict(data)
            rec["alloc_us"] = t
            active[data["ptr"]] = rec
        elif kind == "free":
            active.pop(data["ptr"], None)
    return active


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder")
    ap.add_argument("--input")
    ap.add_argument("--output")
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    evidence = Path(args.evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    if args.run:
        run_encode(args, evidence)
    meta = json.loads((evidence / "run-meta.json").read_text())
    events, resources, pool_counts_line = parse_events(evidence)
    peak_us = meta["peak_sample_t_us"]
    if peak_us is None:
        raise SystemExit("no RSS samples")
    start_us = meta["start_unix_us"]
    lifetimes = build_lifetimes(events)
    alive = snapshot_at(events, peak_us)

    # Take/return events grouped by resource tag.
    use_by_tag = defaultdict(list)
    for t, line_no, kind, data in events:
        if kind not in ("take", "return"):
            continue
        r = resources.get(data["resource"])
        tag = r["tag"] if r else data["resource"]
        use_by_tag[tag].append((t, line_no, kind))

    def last_use_for(tag, at_us):
        if tag in MD_TAGS:
            return None
        parent = POOL_PARENT.get(tag, tag)
        uses = [u for u in use_by_tag.get(parent, []) if u[0] <= at_us]
        if not uses:
            return None
        t, _, kind = uses[-1]
        return t, kind, parent

    def ms(t_us):
        return round((t_us - start_us) / 1000.0, 1) if t_us is not None else None

    def describe_last_use(tag, at_us):
        if tag in MD_TAGS:
            return "mode decision thread (no pool take/return)"
        u = last_use_for(tag, at_us)
        if u is None:
            return "no take/return before peak"
        t, kind, parent = u
        return f"{STAGE_NAMES.get(parent, parent)}: {kind} at {ms(t):.1f} ms"

    peak_mib = meta["peak_sample_rss_kib"] / 1024.0
    top = sorted(alive.values(), key=lambda r: (-r["size"], r["ptr"]))
    rows = []
    for rank, rec in enumerate(top[:20], 1):
        u = last_use_for(rec["tag"], peak_us)
        rows.append({
            "rank": rank,
            "ptr": rec["ptr"],
            "size_bytes": rec["size"],
            "size_mib": round(rec["size"] / 1048576.0, 3),
            "tag": rec["tag"],
            "stage": STAGE_NAMES.get(rec["tag"], rec["tag"]),
            "holder_pool": POOL_PARENT.get(rec["tag"], "mode decision thread" if rec["tag"] in MD_TAGS else rec["tag"]),
            "site": rec["site"],
            "allocated_ms": ms(rec["alloc_us"]),
            "last_use_ms": ms(u[0]) if u else None,
            "last_use_event": u[1] if u else None,
            "last_used_by": describe_last_use(rec["tag"], peak_us),
            "alive_at_peak": True,
        })
    (evidence / "peak-top20.json").write_text(json.dumps({
        "peak_sample_rss_kib": meta["peak_sample_rss_kib"],
        "peak_mib": round(peak_mib, 3),
        "peak_t_us": peak_us,
        "peak_time_ms_from_start": round(meta["peak_sample_seconds_from_start"] * 1000.0, 1),
        "alive_count": len(alive),
        "alive_bytes": sum(r["size"] for r in alive.values()),
        "alive_mib": round(sum(r["size"] for r in alive.values()) / 1048576.0, 3),
        "top20": rows,
    }, indent=2) + "\n")
    with (evidence / "peak-top20.tsv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["rank"], delimiter="\t")
        w.writeheader()
        w.writerows(rows)

    # Full alive snapshot, largest first (for audit and overlap checks).
    all_rows = []
    for rank, rec in enumerate(top, 1):
        u = last_use_for(rec["tag"], peak_us)
        all_rows.append({
            "rank": rank,
            "ptr": rec["ptr"],
            "size_bytes": rec["size"],
            "size_mib": round(rec["size"] / 1048576.0, 3),
            "tag": rec["tag"],
            "stage": STAGE_NAMES.get(rec["tag"], rec["tag"]),
            "holder_pool": POOL_PARENT.get(rec["tag"], "mode decision thread" if rec["tag"] in MD_TAGS else rec["tag"]),
            "site": rec["site"],
            "allocated_ms": ms(rec["alloc_us"]),
            "last_use_ms": ms(u[0]) if u else None,
            "last_use_event": u[1] if u else None,
            "last_used_by": describe_last_use(rec["tag"], peak_us),
        })
    with (evidence / "alive-at-peak-all.tsv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()) if all_rows else ["rank"], delimiter="\t")
        w.writeheader()
        w.writerows(all_rows)

    # Lifecycle rows for requested tags and any other tag with live bytes at peak.
    tags = list(INTERESTING_TAGS)
    seen_tags = sorted({r["tag"] for r in lifetimes})
    for tag in seen_tags:
        if tag not in tags:
            tags.append(tag)
    lifecycle_rows = []
    for tag in tags:
        recs = [r for r in lifetimes if r["tag"] == tag]
        live = [r for r in recs if r["alloc_us"] <= peak_us and (r["free_us"] is None or r["free_us"] > peak_us)]
        parent = POOL_PARENT.get(tag, tag)
        use_events = [] if tag in MD_TAGS else use_by_tag.get(parent, [])
        takes = [t for t, _, k in use_events if k == "take"]
        returns = [t for t, _, k in use_events if k == "return"]
        outstanding = []
        outstanding_count = 0
        for t, _, k in use_events:
            if t > peak_us:
                break
            if k == "take":
                outstanding.append(t)
            elif outstanding:
                outstanding.pop()
        outstanding_count = len(outstanding)
        frees = [r["free_us"] for r in recs if r["free_us"] is not None]
        if tag in MD_TAGS:
            usage_span = "allocated at init; used during every mode-decision call; freed at close (no pool take/return events)"
        else:
            usage_span = f"first take {ms(min(takes)) if takes else None} ms; last return {ms(max(returns)) if returns else None} ms"
        lifecycle_rows.append({
            "tag": tag,
            "stage": STAGE_NAMES.get(tag, tag),
            "holder_pool": parent if tag not in MD_TAGS else "mode decision thread",
            "alloc_count": len(recs),
            "alloc_bytes_total": sum(r["size"] for r in recs),
            "alive_at_peak_count": len(live),
            "alive_at_peak_bytes": sum(r["size"] for r in live),
            "first_alloc_ms": ms(min((r["alloc_us"] for r in recs), default=None)) if recs else None,
            "last_alloc_ms": ms(max((r["alloc_us"] for r in recs), default=None)) if recs else None,
            "first_free_ms": ms(min(frees)) if frees else None,
            "last_free_ms": ms(max(frees)) if frees else None,
            "pool_take_count": len(takes),
            "pool_return_count": len(returns),
            "first_take_ms": ms(min(takes)) if takes else None,
            "last_take_ms": ms(max(takes)) if takes else None,
            "first_return_ms": ms(min(returns)) if returns else None,
            "last_return_ms": ms(max(returns)) if returns else None,
            "outstanding_takes_at_peak": outstanding_count,
            "usage_span": usage_span,
        })
    with (evidence / "lifecycle.tsv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lifecycle_rows[0].keys()), delimiter="\t")
        w.writeheader()
        w.writerows(lifecycle_rows)

    summary = {
        "peak_sample_rss_kib": meta["peak_sample_rss_kib"],
        "peak_mib": round(peak_mib, 3),
        "max_sampled_vm_hwm_kib": meta.get("max_sampled_vm_hwm_kib"),
        "rusage_maxrss_kib": meta["rusage_maxrss_kib"],
        "peak_time_ms_from_start": round(meta["peak_sample_seconds_from_start"] * 1000.0, 1),
        "alive_allocations_at_peak": len(alive),
        "alive_bytes_at_peak": sum(r["size"] for r in alive.values()),
        "alive_mib_at_peak": round(sum(r["size"] for r in alive.values()) / 1048576.0, 3),
        "pool_counts_line": pool_counts_line,
        "event_counts": {
            "alloc": sum(1 for e in events if e[2] == "alloc"),
            "free": sum(1 for e in events if e[2] == "free"),
            "take": sum(1 for e in events if e[2] == "take"),
            "return": sum(1 for e in events if e[2] == "return"),
        },
        "exit_code": meta["exit_code"],
        "command": meta["command"],
        "avif": meta.get("avif"),
        "recon_output": meta.get("recon_output"),
    }
    (evidence / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    md = []
    md.append("# 4K all-intra allocations alive at peak RSS")
    md.append("")
    md.append(f"- Command: `{' '.join(meta['command'])}`")
    md.append(f"- Peak sampled RSS: {peak_mib:.3f} MiB ({meta['peak_sample_rss_kib']} KiB)")
    md.append(f"- Max sampled VmHWM: {meta.get('max_sampled_vm_hwm_kib')} KiB; rusage maxrss: {meta['rusage_maxrss_kib']} KiB")
    md.append(f"- Peak sample at: {summary['peak_time_ms_from_start']:.1f} ms after start; samples: {meta['sample_count']} every ~{meta['sample_interval_ms']} ms")
    md.append(f"- Exit code: {meta['exit_code']}")
    md.append(f"- Pool counts: `{pool_counts_line}`")
    md.append(f"- Events: {json.dumps(summary['event_counts'])}")
    md.append(f"- Alive at peak: {len(alive)} allocations, {summary['alive_mib_at_peak']:.3f} MiB requested bytes")
    md.append("")
    md.append("## Top 20 allocations alive at peak")
    md.append("")
    md.append("| Rank | MiB | Bytes | Stage | Tag | Holder pool | Site | Alloc ms | Last use | Last pool event |")
    md.append("|---:|---:|---:|---|---|---|---|---:|---:|---|")
    for r in rows:
        last = "n/a" if r["last_use_ms"] is None else f"{r['last_use_ms']:.1f}"
        md.append(f"| {r['rank']} | {r['size_mib']:.3f} | {r['size_bytes']} | {r['stage']} | `{r['tag']}` | "
                  f"`{r['holder_pool']}` | `{r['site']}` | {r['allocated_ms']:.1f} | {last} | {r['last_used_by']} |")
    md.append("")
    md.append("## Lifecycle rows")
    md.append("")
    md.append("| Tag | Stage | Holder pool | Allocs | Total alloc MiB | Alive at peak MiB | First alloc ms | Last alloc ms | First free ms | Last free ms | Takes | Returns | First take ms | Last take ms | First return ms | Last return ms | Usage span |")
    md.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in lifecycle_rows:
        if r["tag"] not in INTERESTING_TAGS and r["alive_at_peak_bytes"] == 0:
            continue
        md.append(f"| `{r['tag']}` | {r['stage']} | `{r['holder_pool']}` | {r['alloc_count']} | "
                  f"{r['alloc_bytes_total']/1048576.0:.3f} | {r['alive_at_peak_bytes']/1048576.0:.3f} | "
                  f"{r['first_alloc_ms']} | {r['last_alloc_ms']} | {r['first_free_ms']} | {r['last_free_ms']} | "
                  f"{r['pool_take_count']} | {r['pool_return_count']} | {r['first_take_ms']} | {r['last_take_ms']} | "
                  f"{r['first_return_ms']} | {r['last_return_ms']} | {r['usage_span']} |")
    md.append("")
    md.append("## Notes")
    md.append("")
    md.append("- Stage is the allocation site tag set by the diagnostic instrumentation.")
    md.append("- Last pool event is the latest pool take/return logged for the holder pool before the peak sample.")
    md.append("- MD scratch is a thread-context allocation, not a resource pool; it has no pool take/return events.")
    md.append("- Asked bytes are allocator request sizes, so they are lower than RSS (stacks, code, allocator metadata, page rounding).")
    (evidence / "summary.md").write_text("\n".join(md) + "\n")
    print(json.dumps(summary, indent=2))
    print("\n".join(md))


if __name__ == "__main__":
    main()
