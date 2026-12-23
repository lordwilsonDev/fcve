#!/usr/bin/env bash
# Build the #85 module closure with Lean v4.34.1, then replay DataTraceB with leanchecker under bounds.
# Usage: run-nanoda-85-leanchecker.sh WORK_DIR OUT_DIR [LIMIT_SECONDS] [MEMORY_MIB]
set -uo pipefail
WORK="${1:?work dir}"; OUT="${2:?out dir}"; LIMIT="${3:-900}"; MEMMIB="${4:-8192}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="$WORK/target"
mkdir -p "$OUT"
LOG="$OUT/leanchecker-build.log"
exec > >(tee -a "$LOG") 2>&1
echo "== start $(date -u +%FT%TZ)"
echo "runner=$(uname -srm) cpus=$(nproc) mem_kb=$(awk '/MemTotal/{print $2}' /proc/meminfo)"
df -h / | tail -2
cd "$TARGET"
echo "== cache get $(date -u +%FT%TZ)"
start=$(date +%s)
lake exe cache get >"$OUT/cache.log" 2>&1
rc=$?; echo "cache_get_rc=$rc seconds=$(( $(date +%s) - start ))"
if [ "$rc" -ne 0 ]; then tail -60 "$OUT/cache.log"; exit 1; fi
echo "== build DataTraceB elaboration and IR artifacts $(date -u +%FT%TZ)"
start=$(date +%s)
mapfile -t MODULES < "$HERE/n85-local-modules.txt"
TARGETS=()
for m in "${MODULES[@]}"; do TARGETS+=("+${m}:irArts"); done
LEAN_NUM_THREADS=1 taskset -c 0,1 lake build "${TARGETS[@]}" >"$OUT/build-DataTraceB.log" 2>&1
rc=$?; bsec=$(( $(date +%s) - start ))
echo "build_rc=$rc seconds=$bsec"
tail -20 "$OUT/build-DataTraceB.log"
if [ "$rc" -ne 0 ]; then exit 1; fi

echo "== leanchecker replay DataTraceB $(date -u +%FT%TZ)"
export LEAN_NUM_THREADS=1
python3 "$HERE/run_sampled.py" --outdir "$OUT" --name leanchecker-serial --limit "$LIMIT" \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- bash -c "cd '$TARGET' && exec lake env leanchecker IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB" >"$OUT/leanchecker.run.txt"

python3 - "$OUT" <<'PY'
import json, re, sys, pathlib
out = pathlib.Path(sys.argv[1])
d = json.load(open(out / "leanchecker-serial.json"))
stdout = (out / "leanchecker-serial.stdout").read_text(errors="replace")
stderr = (out / "leanchecker-serial.stderr").read_text(errors="replace")
accepted = (d["exit_code"] == 0 and "error" not in (stdout + stderr).lower())
if d["timed_out"]:
    verdict = "TIMEOUT"
elif d["exit_code"] == 0 and accepted:
    verdict = "ACCEPTED"
elif d["exit_code"] == 0:
    verdict = "NO_ACCEPT_LINE"
elif d.get("signal") not in (None, 0):
    verdict = "ABORT"
else:
    verdict = "REJECTED_OR_ERROR"
row = ("leanchecker-serial", "leanchecker", verdict, d["wall_seconds"], d["maxrss_kb"], d["peak_sampled_rss_kb"],
       d["exit_code"], d["signal"], d["timed_out"], d["memory_mib"], d["limit_seconds"])
with open(out / "results.tsv", "w") as f:
    f.write("case\ttool\tverdict\twall_seconds\tmaxrss_kb\tpeak_sampled_rss_kb\texit_code\tsignal\ttimed_out\tmemory_mib\tlimit_seconds\n")
    f.write("\t".join(str(x) for x in row) + "\n")
print(open(out / "results.tsv").read())
print("stdout:", stdout[:1000])
print("stderr:", stderr[:1000])
PY
{
  echo "target_commit=$(git -C "$TARGET" rev-parse HEAD)"
  echo "lean_toolchain=$(cat "$TARGET/lean-toolchain")"
  echo "lean_version=$(cd "$TARGET" && lake env lean --version | head -1)"
  echo "source_DataTraceB_sha256=$(sha256sum "$TARGET/IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean" | cut -d' ' -f1)"
  echo "build_seconds=$bsec"
} >"$OUT/meta.txt"
echo "== done $(date -u +%FT%TZ)"
