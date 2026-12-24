#!/usr/bin/env bash
# Build the dependency closure of IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB
# at the issue #85 commit, then export stage_source_trace alone.
# Usage: build-nanoda-85-export.sh WORK_DIR OUT_DIR
set -uo pipefail
WORK="${1:?work dir}"; OUT="${2:?out dir}"
TAG=v4.34.1
TARGET="$WORK/target"
mkdir -p "$OUT"
LOG="$OUT/build.log"
exec > >(tee -a "$LOG") 2>&1

echo "== start $(date -u +%FT%TZ)"
echo "runner=$(uname -srm) cpus=$(nproc) mem_kb=$(awk '/MemTotal/{print $2}' /proc/meminfo)"
df -h / | tail -2

echo "== cache get $(date -u +%FT%TZ)"
cd "$TARGET"
start=$(date +%s)
lake exe cache get >"$OUT/cache.log" 2>&1
rc=$?; echo "cache_get_rc=$rc seconds=$(( $(date +%s) - start ))"
if [ "$rc" -ne 0 ]; then tail -60 "$OUT/cache.log"; exit 1; fi
df -h / | tail -2

echo "== build DataTraceB olean $(date -u +%FT%TZ)"
start=$(date +%s)
LEAN_NUM_THREADS=1 taskset -c 0,1 lake build +IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB:olean >"$OUT/build-DataTraceB.log" 2>&1
rc=$?; bsec=$(( $(date +%s) - start ))
echo "build_rc=$rc seconds=$bsec"
tail -20 "$OUT/build-DataTraceB.log"
df -h / | tail -2
if [ "$rc" -ne 0 ]; then exit 1; fi

echo "== build lean4export cacf989 $(date -u +%FT%TZ)"
EXP="$WORK/lean4export"
if [ ! -x "$EXP/.lake/build/bin/lean4export" ]; then
  git clone --quiet --filter=blob:none https://github.com/leanprover/lean4export.git "$EXP"
  cd "$EXP"
  git checkout -q cacf989
  printf 'leanprover/lean4:%s\n' "$TAG" > lean-toolchain
  lake build >"$OUT/lean4export-build.log" 2>&1 || { tail -40 "$OUT/lean4export-build.log"; exit 1; }
fi

echo "== export stage_source_trace $(date -u +%FT%TZ)"
cd "$TARGET"
EXPFILE="$OUT/stage_source_trace.export"
start=$(date +%s)
/usr/bin/time -v lake env "$EXP/.lake/build/bin/lean4export" \
  IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB -- \
  IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace \
  >"$EXPFILE" 2>"$OUT/export.err"
rc=$?; esec=$(( $(date +%s) - start ))
echo "export_rc=$rc seconds=$esec bytes=$(stat -c '%s' "$EXPFILE" 2>/dev/null || echo 0)"
echo "export_sha256=$(sha256sum "$EXPFILE" | cut -d' ' -f1)"
grep -E 'Maximum resident|Elapsed|Command being timed' "$OUT/export.err" || true
df -h / | tail -2
if [ "$rc" -ne 0 ]; then tail -20 "$OUT/export.err"; exit 1; fi
# record declaration count and check target is present
echo "export_lines=$(wc -l < "$EXPFILE")"
echo "target_decl_records=$(grep -c 'MathlibTM2.M8.Global.DesignB.stage_source_trace' "$EXPFILE" || true)"

{
  echo "target_commit=$(git -C "$TARGET" rev-parse HEAD)"
  echo "lean_toolchain=$(cat "$TARGET/lean-toolchain")"
  echo "lean_version=$(cd "$TARGET" && lake env lean --version | head -1)"
  echo "lean4export_commit=$(git -C "$EXP" rev-parse HEAD)"
  echo "lean4export_sha256=$(sha256sum "$EXP/.lake/build/bin/lean4export" | cut -d' ' -f1)"
  echo "source_DataTraceB_sha256=$(sha256sum "$TARGET/IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean" | cut -d' ' -f1)"
  echo "build_seconds=$bsec"
  echo "export_seconds=$esec"
  echo "export_bytes=$(stat -c '%s' "$EXPFILE")"
  echo "export_sha256=$(sha256sum "$EXPFILE" | cut -d' ' -f1)"
  echo "export_lines=$(wc -l < "$EXPFILE")"
  echo "cache_get_log_tail=$(tail -c 300 "$OUT/cache.log" | tr '\n' ' ')"
} >"$OUT/meta.txt"
echo "== done $(date -u +%FT%TZ)"
