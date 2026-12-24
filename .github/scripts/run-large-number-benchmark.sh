#!/usr/bin/env bash
# Large-number benchmark: synthetic Lean module with one N-digit Nat literal.
# Compares pristine and patched lean4export + nanoda under one timeout per command.
# Usage: run-large-number-benchmark.sh SIZE LIMIT_SECONDS WORK_DIR OUT_DIR
set -uo pipefail

SIZE="${1:?size in digits}"; LIMIT="${2:?timeout seconds}"; WORK="${3:?tool work dir}"; OUT="${4:?output dir}"
TAG="v4.28.0"
EXP_ORIG="$WORK/lean4export-$TAG/.lake/build/bin/lean4export"
EXP_FAST="$WORK/lean4export-$TAG-fastnat/.lake/build/bin/lean4export"
NAN_ORIG="$WORK/nanoda_lib/target/release/nanoda_bin"
NAN_FAST="$WORK/nanoda_lib-fastparse/target/release/nanoda_bin"
for b in "$EXP_ORIG" "$EXP_FAST" "$NAN_ORIG" "$NAN_FAST"; do
  [ -x "$b" ] || { echo "FATAL: missing tool $b" >&2; exit 1; }
done
mkdir -p "$OUT"
RESULTS="$OUT/results.tsv"
[ -f "$RESULTS" ] || printf 'size_digits\tstage\ttool\tstatus\tseconds\toutput_bytes\tmaxrss_kb\texit_code\n' >"$RESULTS"

# Target project: one definition whose value is the nat literal 10^(SIZE-1)+1 (SIZE digits).
TARGET="$OUT/target-$SIZE"
mkdir -p "$TARGET"
printf 'leanprover/lean4:v4.28.0\n' >"$TARGET/lean-toolchain"
cat >"$TARGET/lakefile.toml" <<'TOML'
name = "litbench"
version = "0.1.0"
defaultTargets = ["Lit"]

[[lean_lib]]
name = "Lit"
TOML
cat >"$TARGET/Lit.lean" <<LEAN
import Lean
open Lean Elab Term

-- binary exponentiation, so 10^(k-1) is O(log k) big-number multiplications
partial def benchPow10 (e : Nat) : Nat :=
  if e = 0 then 1
  else if e % 2 = 0 then
    let h := benchPow10 (e / 2)
    h * h
  else
    let h := benchPow10 (e / 2)
    h * h * 10

elab "big_lit(" n:num ")" : term => do
  let k := n.getNat
  let v : Nat := benchPow10 (k - 1) + 1
  return Lean.mkNatLit v

def big : Nat := big_lit($SIZE)
LEAN
# Only the .olean is needed by the exporter. Do not run `lake build`: it also compiles the
# generated C, which embeds the huge numeral as a C string literal and is slow / can exhaust memory.
( cd "$TARGET" && mkdir -p .lake/build/lib/lean && lake env lean Lit.lean -o .lake/build/lib/lean/Lit.olean >"$OUT/build-$SIZE.log" 2>&1 ) \
  || { echo "FATAL: target build failed, see $OUT/build-$SIZE.log" >&2; exit 1; }

write_meta() {
  echo "size_digits=$SIZE limit_seconds=$LIMIT"
  echo "runner=$(uname -srm) cpus=$(nproc)"
  echo "lean4export_original_sha256=$(sha256sum "$EXP_ORIG" | cut -d' ' -f1)"
  echo "lean4export_patched_sha256=$(sha256sum "$EXP_FAST" | cut -d' ' -f1)"
  echo "nanoda_original_sha256=$(sha256sum "$NAN_ORIG" | cut -d' ' -f1)"
  echo "nanoda_patched_sha256=$(sha256sum "$NAN_FAST" | cut -d' ' -f1)"
  echo "nanoda_commit=$(git -C "$WORK/nanoda_lib" rev-parse HEAD 2>/dev/null || echo unknown)"
}
write_meta >"$OUT/meta-$SIZE.txt"

# run_export TOOL_LABEL BINARY OUT_EXPORT: stdout of the exporter is the export file.
run_export() {
  local label="$1" bin="$2" file="$3"
  local tf="$OUT/export-$SIZE-$label.time"
  local start; start=$(date +%s)
  ( cd "$TARGET" && /usr/bin/time -o "$tf" -f '%e %M' \
      timeout -k 5 "${LIMIT}s" lake env "$bin" Lit -- big ) >"$file" 2>"$OUT/export-$SIZE-$label.err"
  local rc=$? wall=$(( $(date +%s) - start ))
  local secs="-" rss="-" bytes
  [ -s "$tf" ] && { secs=$(tail -n 1 "$tf" | awk '{print $1}'); rss=$(tail -n 1 "$tf" | awk '{print $2}'); }
  [ "$secs" = "-" ] && secs="$wall"
  bytes=$(stat -c '%s' "$file" 2>/dev/null || echo 0)
  local status=OK
  if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then status=TIMEOUT
  elif [ "$rc" -ne 0 ]; then status=ERROR
  elif [ "$bytes" -eq 0 ]; then status=ERROR
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$SIZE" export "$label" "$status" "$secs" "$bytes" "$rss" "$rc" >>"$RESULTS"
  echo "size=$SIZE export $label: $status secs=$secs bytes=$bytes rss_kb=$rss rc=$rc"
  LAST_EXPORT_STATUS="$status"
}

# run_nanoda TOOL_LABEL BINARY EXPORT_FILE INPUT_LABEL
run_nanoda() {
  local label="$1" bin="$2" export="$3" input_label="$4"
  local stage="nanoda-on-$input_label-export"
  local cfg="$OUT/nanoda-$SIZE-$label-$input_label.json"
  python3 - "$cfg" "$export" <<'PY'
import json, sys
cfg, export = sys.argv[1], sys.argv[2]
json.dump({
    "export_file_path": export, "use_stdin": False,
    "permitted_axioms": ["propext", "Classical.choice", "Quot.sound"],
    "unpermitted_axiom_hard_error": False,
    "nat_extension": True, "string_extension": True,
    "print_success_message": True, "print_axioms": False,
    "pp_declars": [], "pp_to_stdout": False,
}, open(cfg, "w"), indent=2)
PY
  local out="$OUT/nanoda-$SIZE-$label-$input_label.stdout"
  local err="$OUT/nanoda-$SIZE-$label-$input_label.stderr"
  local tf="$OUT/nanoda-$SIZE-$label-$input_label.time"
  local start; start=$(date +%s)
  ( cd "$(dirname "$(dirname "$bin")")" && /usr/bin/time -o "$tf" -f '%e %M' timeout -k 5 "${LIMIT}s" "$bin" "$cfg" ) >"$out" 2>"$err"
  local rc=$? wall=$(( $(date +%s) - start ))
  local secs="-" rss="-" bytes
  [ -s "$tf" ] && { secs=$(tail -n 1 "$tf" | awk '{print $1}'); rss=$(tail -n 1 "$tf" | awk '{print $2}'); }
  [ "$secs" = "-" ] && secs="$wall"
  bytes=$(stat -c '%s' "$export" 2>/dev/null || echo 0)
  local status=OK
  if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then status=TIMEOUT
  elif [ "$rc" -ne 0 ]; then status=ERROR
  elif ! grep -qE 'Checked [0-9]+ declarations with no (typechecker )?errors' "$out"; then status=ERROR
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$SIZE" "$stage" "$label" "$status" "$secs" "$bytes" "$rss" "$rc" >>"$RESULTS"
  echo "size=$SIZE $stage $label: $status secs=$secs input_bytes=$bytes rss_kb=$rss rc=$rc"
}

EXP_ORIG_FILE="$OUT/export-$SIZE-original.export"
EXP_FAST_FILE="$OUT/export-$SIZE-patched.export"
run_export original "$EXP_ORIG" "$EXP_ORIG_FILE"; ORIG_STATUS="$LAST_EXPORT_STATUS"
run_export patched "$EXP_FAST" "$EXP_FAST_FILE"; FAST_STATUS="$LAST_EXPORT_STATUS"
# nanoda runs only on a complete export (a timed-out exporter leaves a partial stream that is not a proof file).
if [ "$ORIG_STATUS" = OK ]; then
  run_nanoda original "$NAN_ORIG" "$EXP_ORIG_FILE" original
  run_nanoda patched "$NAN_FAST" "$EXP_ORIG_FILE" original
fi
if [ "$FAST_STATUS" = OK ]; then
  run_nanoda original "$NAN_ORIG" "$EXP_FAST_FILE" patched
  run_nanoda patched "$NAN_FAST" "$EXP_FAST_FILE" patched
fi
# Keep the full result table; delete export blobs to keep the artifact small.
rm -f "$EXP_ORIG_FILE" "$EXP_FAST_FILE"
cat "$RESULTS" | tail -n 20
