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
export PATH="$HOME/.elan/bin:$PATH"

# Small probe: confirm this toolchain writes .ir files on this runner.
PROBE="$WORK/ir-probe"
rm -rf "$PROBE"
mkdir -p "$PROBE/P"
printf 'leanprover/lean4:v4.34.1\n' > "$PROBE/lean-toolchain"
cat > "$PROBE/lakefile.toml" <<'EOF'
name = "irprobe"
defaultTargets = ["P"]
[[lean_lib]]
name = "P"
EOF
printf 'module\npublic def a : Nat := 1\n' > "$PROBE/P/A.lean"
printf 'module\npublic import P.A\npublic def b : Nat := a + 1\n' > "$PROBE/P/B.lean"
echo "== probe build $(date -u +%FT%TZ)"
( cd "$PROBE" && LEAN_NUM_THREADS=1 lake build +P.B:ir ) >"$OUT/ir-probe.log" 2>&1
probe_rc=$?
probe_ir=0
[ -f "$PROBE/.lake/build/lib/lean/P/B.ir" ] && probe_ir=1
echo "probe_rc=$probe_rc probe_ir=$probe_ir"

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
for m in "${MODULES[@]}"; do TARGETS+=("+${m}:ir"); done
LEAN_NUM_THREADS=1 taskset -c 0,1 lake build "${TARGETS[@]}" >"$OUT/build-DataTraceB.log" 2>&1
rc=$?; bsec=$(( $(date +%s) - start ))
echo "build_rc=$rc seconds=$bsec"
tail -20 "$OUT/build-DataTraceB.log"
if [ "$rc" -ne 0 ]; then exit 1; fi

LEANLIB="$TARGET/.lake/build/lib/lean"
mod_rel() { printf '%s' "${1//./\/}"; }
DIAG="$OUT/ir-diagnostics.txt"
{
  echo "== ir diagnostics $(date -u +%FT%TZ)"
  df -h / | tail -2
  echo "leanlib=$LEANLIB"
  echo "local_modules=${#MODULES[@]}"
  echo "local_olean=$(find "$LEANLIB/IntegerMultBounds" -name '*.olean' 2>/dev/null | wc -l)"
  echo "local_ir=$(find "$LEANLIB/IntegerMultBounds" -name '*.ir' 2>/dev/null | wc -l)"
  echo "local_ir_sig=$(find "$LEANLIB/IntegerMultBounds" -name '*.ir.sig' 2>/dev/null | wc -l)"
  echo "sample BData03 files:"
  find "$LEANLIB/IntegerMultBounds" -path '*DataB/BData03*' -maxdepth 20 -printf '%p %s\n' 2>/dev/null | sort
  echo "sample BData03 setup:"
  grep -o '"isModule": [a-z]*' ".lake/build/ir/IntegerMultBounds/MathlibTM2/M8/Local/DataB/BData03.setup.json" 2>/dev/null || true
  echo "sample BData03 source head:"
  head -3 IntegerMultBounds/MathlibTM2/M8/Local/DataB/BData03.lean
  echo "mathlib counts:"
  MLIB="$TARGET/.lake/packages/mathlib/.lake/build/lib/lean"
  echo "mathlib_olean=$(find "$MLIB" -name '*.olean' 2>/dev/null | wc -l)"
  echo "mathlib_ir=$(find "$MLIB" -name '*.ir' 2>/dev/null | wc -l)"
  echo "mathlib_ir_sig=$(find "$MLIB" -name '*.ir.sig' 2>/dev/null | wc -l)"
  echo "missing local ir before retry:"
  for m in "${MODULES[@]}"; do
    f="$LEANLIB/$(mod_rel "$m").ir"
    [ -f "$f" ] || echo "$m"
  done
} >"$DIAG" 2>&1
cat "$DIAG"

MISSING=()
for m in "${MODULES[@]}"; do
  f="$LEANLIB/$(mod_rel "$m").ir"
  [ -f "$f" ] || MISSING+=("$m")
done

RETRY_SECONDS=0
if [ "${#MISSING[@]}" -gt 0 ]; then
  echo "== retry build for ${#MISSING[@]} modules missing .ir $(date -u +%FT%TZ)"
  RETARGETS=()
  for m in "${MISSING[@]}"; do
    rel="$(mod_rel "$m")"
    rm -f "$LEANLIB/$rel.trace" "$LEANLIB/$rel.ir.hash" "$LEANLIB/$rel.olean.hash" "$LEANLIB/$rel.ilean.hash" "$LEANLIB/$rel.ir.sig.hash"
    RETARGETS+=("+${m}:ir")
  done
  start=$(date +%s)
  LEAN_NUM_THREADS=1 taskset -c 0,1 lake build "${RETARGETS[@]}" >"$OUT/build-DataTraceB-retry.log" 2>&1
  rrc=$?; RETRY_SECONDS=$(( $(date +%s) - start ))
  echo "retry_rc=$rrc retry_seconds=$RETRY_SECONDS"
  tail -20 "$OUT/build-DataTraceB-retry.log"
fi

STILL_MISSING=()
for m in "${MODULES[@]}"; do
  f="$LEANLIB/$(mod_rel "$m").ir"
  [ -f "$f" ] || STILL_MISSING+=("$m")
done
{
  echo "missing local ir after retry:"
  for m in "${STILL_MISSING[@]}"; do echo "$m"; done
  echo "local_ir_after=$(find "$LEANLIB/IntegerMultBounds" -name '*.ir' 2>/dev/null | wc -l)"
  echo "local_ir_sig_after=$(find "$LEANLIB/IntegerMultBounds" -name '*.ir.sig' 2>/dev/null | wc -l)"
} >>"$DIAG" 2>&1
echo "missing_ir_before=${#MISSING[@]} missing_ir_after=${#STILL_MISSING[@]} retry_seconds=$RETRY_SECONDS"

if [ "${#STILL_MISSING[@]}" -gt 0 ]; then
  echo "ERROR: local .ir artifacts are still missing after retry" >&2
  {
    echo "case	tool	verdict	wall_seconds	maxrss_kb	peak_sampled_rss_kb	exit_code	signal	timed_out	memory_mib	limit_seconds"
    echo "leanchecker-serial	leanchecker	IR_ARTIFACT_MISSING	0	0	0	1	None	False	$MEMMIB	$LIMIT"
  } >"$OUT/results.tsv"
  printf '%s\n' "IR artifacts missing after retry: ${STILL_MISSING[*]}" >"$OUT/leanchecker-serial.stderr"
  : >"$OUT/leanchecker-serial.stdout"
  {
    echo "target_commit=$(git -C "$TARGET" rev-parse HEAD)"
    echo "lean_toolchain=$(cat "$TARGET/lean-toolchain")"
    echo "lean_version=$(cd "$TARGET" && lake env lean --version | head -1)"
    echo "source_DataTraceB_sha256=$(sha256sum "$TARGET/IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean" | cut -d' ' -f1)"
    echo "build_seconds=$bsec"
    echo "ir_probe_rc=$probe_rc ir_probe_ir=$probe_ir"
    echo "missing_ir_before=${#MISSING[@]}"
    echo "missing_ir_after=${#STILL_MISSING[@]}"
    echo "retry_seconds=$RETRY_SECONDS"
  } >"$OUT/meta.txt"
  exit 1
fi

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
  echo "ir_probe_rc=$probe_rc ir_probe_ir=$probe_ir"
  echo "missing_ir_before=${#MISSING[@]}"
  echo "missing_ir_after=${#STILL_MISSING[@]}"
  echo "retry_seconds=$RETRY_SECONDS"
} >"$OUT/meta.txt"
echo "== done $(date -u +%FT%TZ)"
