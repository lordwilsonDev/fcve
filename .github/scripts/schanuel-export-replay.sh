#!/usr/bin/env bash
# FCVE export-only benchmark; deliberately not a full source audit.
set -euo pipefail
ROOT=$(cd "${1:?workspace}" && pwd)
BINDIR=$(cd "${2:?Lean v4.36.0 bin directory}" && pwd)
OUT="$ROOT/evidence"; IN="$ROOT/input"; mkdir -p "$OUT" "$IN"
export PATH="$BINDIR:$PATH"
TARGET=OAI.NumberTheory.Transcendence.schanuel
BASE=https://math.mit.edu/~drew/schanuel/exports
CAP_KIB=${CAP_KIB:-8388608}
SECONDS_CAP=${SECONDS_CAP:-2700}
printf 'source=openai/math@0a7d702ba75d\nmodule=OAI.NumberTheory.Transcendence.Schanuel\ntarget=%s\nmode=published-export-replay (not source rebuild)\ncap_kib=%s\ntime_cap_seconds=%s\n' "$TARGET" "$CAP_KIB" "$SECONDS_CAP" > "$OUT/scope.txt"
uname -a >>"$OUT/scope.txt"; nproc >>"$OUT/scope.txt"; free -h >>"$OUT/scope.txt"
for name in challenge solution; do
  if [ ! -s "$IN/$name.ndjson.zst" ]; then
    curl -fL --retry 2 --max-time 600 "$BASE/Schanuel.$name.ndjson.zst" -o "$IN/$name.ndjson.zst.tmp"
    mv "$IN/$name.ndjson.zst.tmp" "$IN/$name.ndjson.zst"
  fi
  zstd -d -f "$IN/$name.ndjson.zst" -o "$IN/$name.ndjson"
done
(cd "$IN"; sha256sum -c <<'SUM'
9bfa6f50ceaf5420107453e7ed71a693e91cab78e1d8488b74f575a2f87cc400  challenge.ndjson
b79c97f7d5e9717965b87f8d491e9661642ddad8f9949be8b7815ecffeb54556  solution.ndjson
SUM
) | tee "$OUT/input-hashes.txt"
sha256sum "$BINDIR/lean" "$BINDIR/lake" "$BINDIR/con-leche" "$BINDIR/nanoda_bin" "$BINDIR/leanchecker" >"$OUT/tool-hashes.txt"
"$BINDIR/lean" --version >"$OUT/lean-version.txt"
printf 'case\texit\tstatus\n' >"$OUT/results.tsv"
run() {
  local name="$1" rc=0; shift
  echo "START $name $(date -u +%FT%TZ)"
  (ulimit -v "$CAP_KIB"; /usr/bin/time -v -o "$OUT/$name.time" timeout --kill-after=10s "$SECONDS_CAP" "$@") >"$OUT/$name.log" 2>&1 || rc=$?
  printf '%s\t%s\t%s\n' "$name" "$rc" "$([ "$rc" = 0 ] && echo EXIT_ZERO || echo UNRESOLVED)" >>"$OUT/results.tsv"
  echo "END $name rc=$rc $(date -u +%FT%TZ)"
}
# Independent replay first. Exact theorem correspondence is separately required.
run con-leche "$BINDIR/con-leche" --jobs=4 "$IN/solution.ndjson"
python3 - "$IN/solution.ndjson" "$IN/nanoda.json" <<'PY'
import json,sys
json.dump(dict(export_file_path=sys.argv[1],use_stdin=False, permitted_axioms=["propext","Classical.choice","Quot.sound"],unpermitted_axiom_hard_error=True,nat_extension=True,string_extension=True,print_success_message=True,print_axioms=True,num_threads=4),open(sys.argv[2],"w"))
PY
run nanoda "$BINDIR/nanoda_bin" "$IN/nanoda.json"
# A successful raw kernel replay is not by itself a statement comparator.
cat >"$IN/comparator.json" <<'JSON'
{"challenge_module":"ComparatorChallenges.Schanuel","solution_module":"OAI.NumberTheory.Transcendence.Schanuel","theorem_names":["OAI.NumberTheory.Transcendence.schanuel"],"permitted_axioms":["propext","Quot.sound","Classical.choice"],"external_kernels":{"con-leche":["con-leche"],"nanoda":["nanoda_bin"]}}
JSON
run comparator "$BINDIR/lake" comparator --config "$IN/comparator.json" --challenge-from-export "$IN/challenge.ndjson" --solution-from-export "$IN/solution.ndjson"
# The challenge declares the target as an axiom. It cannot serve as its own solution.
run negative-control "$BINDIR/lake" comparator --config "$IN/comparator.json" --challenge-from-export "$IN/challenge.ndjson" --solution-from-export "$IN/challenge.ndjson"
python3 - "$OUT" <<'PY'
import csv,pathlib,sys,re
p=pathlib.Path(sys.argv[1]); rows={r["case"]:int(r["exit"]) for r in csv.DictReader((p/"results.tsv").open(),delimiter="\t")}
def log(n):return (p/(n+".log")).read_text(errors="replace")
positive=(rows["comparator"]==0 and "Your solution is okay!" in log("comparator"))
# A nonzero exit alone is not proof of negative control rejection.
negative=(rows["negative-control"]!=0 and bool(re.search(r"axiom|not a theorem|not justified", log("negative-control"), re.I)) and not bool(re.search(r"out of memory|allocation failed|timed out|sandbox|permission denied",log("negative-control"), re.I)))
raw=(rows["con-leche"]==0 and bool(re.search(r"con-leche: accepted [0-9]+ declarations",log("con-leche"))) and rows["nanoda"]==0 and bool(re.search(r"no (?:typechecker )?errors",log("nanoda"),re.I)))
verdict="EXPORT_REPLAY_PASS" if positive and negative and raw else "UNRESOLVED"
(p/"verdict.txt").write_text(f"{verdict}\npositive_comparator={positive}\nnegative_control_rejected={negative}\nraw_checkers={raw}\nNo full source audit or claim of solving the whole-closure memory problem.\n")
print((p/"verdict.txt").read_text())
sys.exit(0 if verdict=="EXPORT_REPLAY_PASS" else 2)
PY
