#!/usr/bin/env python3
"""Check the SVT-AV1 patch against still-image sequences and negative controls.

Derived from the handoff chaos_images.py. Adds per-trial decode time and
encoded output byte size. Comparison rules are unchanged: exact bitstream
and decoded-frame equality are required.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

WIDTH, HEIGHT, FPS = 1280, 720, 24
PATTERNS = {
    "flat": "color=black:s=1280x720:r=24",
    "broadcast-bars": "smptebars=s=1280x720:r=24",
    "gradient": "nullsrc=s=1280x720:r=24,geq=lum='16+219*X/(W-1)':cb=128:cr=128",
    "checkerboard": "nullsrc=s=1280x720:r=24,geq=lum='16+219*mod(floor(X/8)+floor(Y/8),2)':cb=128:cr=128",
    "fine-grain": "nullsrc=s=1280x720:r=24,geq=lum='16+mod(X*7919+Y*104729+X*Y*17,220)':cb=128:cr=128",
    "colored-shapes": "testsrc2=s=1280x720:r=24",
}

class Rejected(Exception):
    """An output failed validation."""

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def invoke(cmd, limit=90, logfile=None):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=limit)
    if logfile:
        logfile.write_bytes(result.stderr + result.stdout)
    if result.returncode:
        raise Rejected(result.stderr.decode(errors="replace")[-2000:])
    return result.stdout

def encode(exe, source, output, logfile):
    return invoke([str(exe), "-i", str(source), "-b", str(output), "--preset", "9",
                   "--lp", "2", "--crf", "30", "--pred-struct", "0", "--keyint", "1"], logfile=logfile)

def inspect(stream, count):
    if not stream.is_file() or stream.stat().st_size <= 32:
        raise Rejected("missing or empty output")
    output_bytes = stream.stat().st_size
    decode_started = time.perf_counter()
    frames = invoke(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(stream),
                     "-map", "0:v:0", "-f", "framemd5", "-"])
    decode_seconds = time.perf_counter() - decode_started
    actual = sum(1 for line in frames.splitlines() if line and not line.startswith(b"#"))
    if actual != count:
        raise Rejected(f"decoded {actual}, expected {count}")
    return {"ivf_sha256": sha(stream), "decoded_sha256": hashlib.sha256(frames).hexdigest(),
            "decoded_frames": actual, "output_bytes": output_bytes, "decode_seconds": decode_seconds}


def verify(stream, count, reference):
    measured = inspect(stream, count)
    keys = ("ivf_sha256", "decoded_sha256")
    if any(measured[key] != reference[key] for key in keys):
        raise Rejected("encoded bytes or decoded frames differ from reference")


def expect_rejection(action):
    try:
        action()
    except Rejected as error:
        return str(error)
    raise RuntimeError("negative control was accepted")

def chaos(controls):
    good, bad, short, changed, reference = controls
    checks = {
        "missing-output": lambda: verify(good.with_name("does-not-exist.ivf"), 2, reference),
        "truncated-output": lambda: verify(bad, 2, reference),
        "valid-wrong-frame-count": lambda: verify(short, 2, reference),
        "valid-wrong-pixels": lambda: verify(changed, 2, reference),
    }
    outcomes = {name: expect_rejection(check) for name, check in checks.items()}
    try:
        invoke([sys.executable, "-c", "import time; time.sleep(5)"], limit=0.15)
    except subprocess.TimeoutExpired:
        outcomes["watchdog-timeout"] = "killed at deadline"
    else:
        raise RuntimeError("watchdog negative control completed")
    verify(good, 2, reference)
    return outcomes

def still(input_args, output):
    if input_args[0] == "-i":
        filters = "scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2"
    else:
        filters = "setsar=1"
    invoke(["ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1", *input_args,
            "-vf", filters, "-frames:v", "1", "-c:v", "png", "-threads", "1",
            "-update", "1", str(output)])

def clip(png, count, output):
    invoke(["ffmpeg", "-nostdin", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS),
            "-i", str(png), "-frames:v", str(count), "-pix_fmt", "yuv420p", str(output)])

def append(path, row):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row) + "\n")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="New evidence directory")
    parser.add_argument("--repeat", default=3, type=int)
    parser.add_argument("--frames", default=120, type=int)
    parser.add_argument("--image", action="append", default=[], type=Path)
    args = parser.parse_args()
    if args.repeat < 1 or args.frames < 7:
        parser.error("Use at least one repeat and seven frames to exercise the old stall boundary.")
    if not shutil.which("ffmpeg"):
        parser.error("FFmpeg is required.")
    binaries = {role: getattr(args, role).resolve(strict=True) for role in ("upstream", "candidate")}
    if sha(binaries["upstream"]) == sha(binaries["candidate"]):
        parser.error("Both paths point to byte-identical binaries.")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    records = out / "results.jsonl"
    append(records, {"event": "start", "utc": datetime.now(timezone.utc).isoformat(),
                     "machine": platform.machine(), "platform": platform.platform(),
                     "fps": FPS, "resolution": [WIDTH, HEIGHT], "repeat": args.repeat,
                     "frames": args.frames,
                     "ffmpeg": invoke(["ffmpeg", "-version"]).decode().splitlines()[0],
                     "binaries": {role: sha(path) for role, path in binaries.items()}})
    with tempfile.TemporaryDirectory(prefix="svt-images-") as temp:
        work = Path(temp)
        inputs = {name: ["-f", "lavfi", "-i", spec] for name, spec in PATTERNS.items()}
        inputs.update({f"provided-{i+1}": ["-i", str(p.resolve(strict=True))] for i, p in enumerate(args.image)})
        for name, inputs_args in inputs.items():
            still(inputs_args, work / f"{name}.png")
        source = work / "input.y4m"
        for label, name, count in (("good", "flat", 2), ("short", "flat", 1), ("changed", "broadcast-bars", 2)):
            clip(work / f"{name}.png", count, source)
            encode(binaries["upstream"], source, work / f"{label}.ivf", out / f"control-{label}.log")
        good = work / "good.ivf"
        bad = work / "truncated.ivf"
        bad.write_bytes(good.read_bytes()[:good.stat().st_size // 2])
        controls = (good, bad, work / "short.ivf", work / "changed.ivf", inspect(good, 2))
        for name in inputs:
            png = work / f"{name}.png"
            clip(png, args.frames, source)
            source_hash = sha(source)
            previous = {}
            for trial in range(1, args.repeat + 1):
                case = f"{name}-{trial}"
                try:
                    outputs = {}
                    roles = list(binaries) if trial % 2 else list(reversed(binaries))
                    for role in roles:
                        append(records, {"event": "chaos_pass", "case": case, "variant": role,
                                         "controls": chaos(controls)})
                        dest = work / f"{case}-{role}.ivf"
                        started = time.perf_counter()
                        encode(binaries[role], source, dest, out / f"{case}-{role}.log")
                        elapsed = time.perf_counter() - started
                        measured = inspect(dest, args.frames)
                        outputs[role] = {"seconds": elapsed,
                                         "frames_per_second": args.frames / elapsed,
                                         "decode_seconds": measured["decode_seconds"],
                                         "output_bytes": measured["output_bytes"],
                                         "ivf_sha256": measured["ivf_sha256"],
                                         "decoded_sha256": measured["decoded_sha256"]}
                        dest.unlink()
                    digests = [(o["ivf_sha256"], o["decoded_sha256"]) for o in outputs.values()]
                    if digests[0] != digests[1] or previous.get("digests", digests) != digests:
                        raise Rejected("upstream/candidate or repeat output mismatch")
                    previous["digests"] = digests
                except (Rejected, RuntimeError, subprocess.TimeoutExpired, OSError) as error:
                    append(records, {"event": "fail", "case": case, "error": str(error)})
                    raise
                append(records, {"event": "pass", "case": case, "image_sha256": sha(png),
                                 "input_sha256": source_hash, "outputs": outputs})
                print(case, "PASS", " ".join(f"{role}={row['seconds']:.3f}s" for role, row in outputs.items()), flush=True)
    append(records, {"event": "complete", "passed": len(inputs) * args.repeat})

if __name__ == "__main__":
    main()
