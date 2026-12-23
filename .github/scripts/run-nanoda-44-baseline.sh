#!/usr/bin/env bash
# Nanoda issue #44 baseline.
#
# Reproduces the issue's small failing cases, then measures wall time, peak RSS,
# declaration count (correctness) and, when possible, instruction count for:
#   before: 3a24072 (pre-fix)
#   pr45:   0f88b5f (merge of PR #45, the issue fix)
#   master: 7aa17cf (current upstream master)
#
# Usage: run-nanoda-44-baseline.sh WORK_DIR OUT_DIR
set -uo pipefail

WORK="${1:?tool work dir}"; OUT="${2:?output dir}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HELPER="$HERE/measure_run.py"
mkdir -p "$OUT"
RESULTS="$OUT/results.tsv"
CALLGRIND="$OUT/callgrind.tsv"
LEAN_BUILDS="$OUT/lean-builds.tsv"
[ -f "$RESULTS" ] || printf 'lean_tag\ttool\tcommit\tcase\texpected\tstatus\ttimed_out\twall_seconds\tmaxrss_kb\texit_code\tsignal\tchecked_declarations\tinstructions\texport_bytes\tnotes\n' >"$RESULTS"
[ -f "$CALLGRIND" ] || printf 'lean_tag\ttool\tcommit\tcase\tinstructions\twall_seconds\tmaxrss_kb\texit_code\tsignal\tstatus\n' >"$CALLGRIND"
[ -f "$LEAN_BUILDS" ] || printf 'lean_tag\tmodule\texpected\tstatus\texit_code\tlog\n' >"$LEAN_BUILDS"

HAVE_PERF=0
if command -v perf >/dev/null 2>&1 && timeout 10 perf stat -e instructions:u true >/dev/null 2>&1; then
  HAVE_PERF=1
fi
echo "perf_instructions_available=$HAVE_PERF"

make_config() {
  local cfg="$1" export="$2"
  python3 - "$cfg" "$export" <<'PY'
import json, sys
cfg, export = sys.argv[1], sys.argv[2]
json.dump({
    "export_file_path": export,
    "use_stdin": False,
    "permitted_axioms": ["propext", "Classical.choice", "Quot.sound"],
    "unpermitted_axiom_hard_error": True,
    "num_threads": 0,
    "nat_extension": True,
    "string_extension": True,
    "print_success_message": True,
    "print_axioms": False,
    "pp_declars": [],
    "pp_to_stdout": False,
}, open(cfg, "w"), indent=2)
PY
}

append_result() {
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$lean" "$tool" "$commit" "$case_name" "$expected" "$status" "$timed_out" "$wall" "$rss" \
    "$rc" "$sig" "$checked" "$instr" "$export_bytes" "$notes" >>"$RESULTS"
}

run_native() {
  local lean="$1" case_name="$2" tool="$3" bin="$4" cfg="$5" limit="$6" mem="$7" expected="$8" export_bytes="$9"
  local name="native-$lean-$case_name-$tool"
  python3 "$HELPER" --outdir "$OUT" --name "$name" --limit "$limit" --memory-mib "$mem" \
    --perf "$HAVE_PERF" -- "$bin" "$cfg" >/dev/null
  read -r timed_out wall rss rc sig instr errmsg < <(python3 - "$OUT/$name.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(
    str(d["timed_out"]).lower(),
    d["wall_seconds"] if d["wall_seconds"] is not None else "-",
    d["maxrss_kb"] if d["maxrss_kb"] is not None else "-",
    d["exit_code"] if d["exit_code"] is not None else "-",
    d["signal"] if d["signal"] is not None else "-",
    d["instructions"] if d["instructions"] is not None else "NA",
    (d["error"] or "-").replace(" ", "_"),
)
PY
)
  local stdout="$OUT/$name.stdout" stderr="$OUT/$name.stderr"
  local checked=""
  checked=$(grep -oE 'Checked [0-9]+ declarations with no (typechecker )?errors' "$stdout" 2>/dev/null | tail -1 | awk '{print $2}')
  local success=0
  grep -qE 'Checked [0-9]+ declarations with no (typechecker )?errors' "$stdout" 2>/dev/null && success=1
  local status notes=""
  if [ "$expected" = reject ]; then
    if [ "$timed_out" = true ]; then
      status=TIMEOUT
    elif [ "$rc" != 0 ] && [ "$rc" != "-" ]; then
      if grep -qi 'axiom' "$stdout" "$stderr" 2>/dev/null; then
        status=REJECTED
      else
        status=REJECTED_NO_AXIOM_MSG
      fi
    else
      status=ACCEPTED_UNEXPECTED
    fi
    notes="negative_control"
  else
    if [ "$timed_out" = true ]; then
      status=TIMEOUT
    elif [ "$errmsg" != "-" ]; then
      status=LAUNCH_ERROR
      notes="$errmsg"
    elif [ "$rc" = 0 ] && [ "$success" = 1 ]; then
      status=OK
    elif [ "$rc" = 0 ]; then
      status=NO_SUCCESS_LINE
    else
      status=CRASH
    fi
    if [ "$sig" = 6 ] || [ "$sig" = 11 ]; then
      notes="signal=$sig"
    fi
  fi
  if [ -s "$stderr" ]; then
    if grep -qi 'memory allocation' "$stderr" 2>/dev/null; then
      notes="${notes:+$notes; }memory_allocation_failed"
    fi
    if grep -qi 'stack overflow' "$stderr" 2>/dev/null; then
      notes="${notes:+$notes; }stack_overflow"
    fi
  fi
  append_result
  echo "run $lean $case_name $tool: $status wall=$wall rss_kb=$rss rc=$rc sig=$sig checked=${checked:--} instr=$instr"
}

run_callgrind() {
  local lean="$1" case_name="$2" tool="$3" bin="$4" cfg="$5" export_bytes="$6"
  local name="callgrind-$lean-$case_name-$tool"
  local cgout="$OUT/$name.callgrind"
  local prefix
  prefix=$(python3 - "$cgout" <<'PY'
import json, sys
print(json.dumps(["valgrind", "--tool=callgrind", "--quiet", "--callgrind-out-file=" + sys.argv[1]]))
PY
)
  python3 "$HELPER" --outdir "$OUT" --name "$name" --limit 600 --memory-mib 8192 --perf 0 \
    --prefix-json "$prefix" -- "$bin" "$cfg" >/dev/null
  read -r timed_out wall rss rc sig _err < <(python3 - "$OUT/$name.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(
    str(d["timed_out"]).lower(),
    d["wall_seconds"] if d["wall_seconds"] is not None else "-",
    d["maxrss_kb"] if d["maxrss_kb"] is not None else "-",
    d["exit_code"] if d["exit_code"] is not None else "-",
    d["signal"] if d["signal"] is not None else "-",
    (d["error"] or "-").replace(" ", "_"),
)
PY
)
  local instr
  instr=$(grep '^summary:' "$cgout" 2>/dev/null | awk '{print $2}')
  [ -n "$instr" ] || instr=NA
  local status=OK
  if [ "$timed_out" = true ]; then status=TIMEOUT
  elif [ "$rc" != 0 ] && [ "$rc" != "-" ]; then status=CRASH
  fi
  if ! grep -qE 'Checked [0-9]+ declarations with no (typechecker )?errors' "$OUT/$name.stdout" 2>/dev/null; then
    [ "$status" = OK ] && status=NO_SUCCESS_LINE
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$lean" "$tool" "$commit" "$case_name" "$instr" "$wall" "$rss" "$rc" "$sig" "$status" >>"$CALLGRIND"
  echo "callgrind $lean $case_name $tool: $status instructions=$instr wall=$wall rss_kb=$rss rc=$rc"
}

make_project() {
  local tag="$1" proj="$2"; shift 2
  mkdir -p "$proj/.lake/build/lib/lean"
  printf 'leanprover/lean4:%s\n' "$tag" >"$proj/lean-toolchain"
  cat >"$proj/lakefile.toml" <<'TOML'
name = "n44bench"
version = "0.1.0"
TOML
  local m
  for m in "$@"; do
    printf '\n[[lean_lib]]\nname = "%s"\n' "$m" >>"$proj/lakefile.toml"
  done
}

write_cases_435() {
  local proj="$1"
  cat >"$proj/Irr.lean" <<'LEAN'
noncomputable def slowRefl (m : Nat) : m = m :=
  Nat.rec (motive := fun _ => m = m) rfl (fun _ ih => ih) m

def f (m : Nat) (_h : m = m) : Nat := 0

theorem irrelevance_refutes : f 100000 (slowRefl 100000) = f 100001 (slowRefl 100001) := rfl
LEAN
  cat >"$proj/Proj.lean" <<'LEAN'
def loop : Nat → Nat → Nat
  | 0, acc => acc
  | n+1, acc => loop n (acc + 1)

def slow (n : Nat) : Nat := loop n 0

def P (a : Nat) : Nat × Nat := (0, a)
def Q (a : Nat) : Nat × Nat := (0, a)

theorem proj_lazy_struct : (P (slow 100000)).1 = (Q (slow 100001)).1 := rfl
LEAN
  cat >"$proj/Rat.lean" <<'LEAN'
theorem rat_g1e3 : ((1 : Rat) / 1000000000) * ((1000 : Int) : Rat) = 1 / 1000000 := by decide +kernel

theorem rat_g1e4 : ((1 : Rat) / 1000000000) * ((10000 : Int) : Rat) = 1 / 100000 := by decide +kernel

theorem rat_g1e5 : ((1 : Rat) / 1000000000) * ((100000 : Int) : Rat) = 1 / 10000 := by decide +kernel

theorem rat_g1e6 : ((1 : Rat) / 1000000000) * ((1000000 : Int) : Rat) = 1 / 1000 := by decide +kernel
LEAN
  cat >"$proj/Bad.lean" <<'LEAN'
axiom cheat : False

theorem bad_axiom : (1 : Nat) = 2 := cheat.elim
LEAN
  cat >"$proj/Invalid.lean" <<'LEAN'
theorem deliberately_false : (1 : Nat) = 2 := rfl
LEAN
}

write_cases_433() {
  local proj="$1"
  cat >"$proj/VRat.lean" <<'LEAN'
theorem v_rat_rfl : ((1 : Rat) / 2000000 * 1000000) = 1 / 2 := by with_unfolding_all rfl
LEAN
}

check_module() {
  local tag="$1" proj="$2" mod="$3" expected="$4"
  local log="$OUT/build-$tag-$mod.log" rc status
  ( cd "$proj" && lake env lean "$mod.lean" -o ".lake/build/lib/lean/$mod.olean" ) >"$log" 2>&1
  rc=$?
  if [ "$expected" = reject ]; then
    if [ "$rc" -ne 0 ]; then status=REJECTED; else status=UNEXPECTED_ACCEPT; fi
  else
    if [ "$rc" -eq 0 ]; then status=OK; else status=ERROR; fi
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$tag" "$mod" "$expected" "$status" "$rc" "$(basename "$log")" >>"$LEAN_BUILDS"
  echo "lean build $tag $mod expected=$expected: $status rc=$rc"
  if [ "$expected" = accept ] && [ "$rc" -ne 0 ]; then
    echo "FATAL: build $mod failed" >&2; cat "$log" >&2; exit 1
  fi
  if [ "$expected" = reject ] && [ "$rc" -eq 0 ]; then
    echo "FATAL: invalid Lean module $mod unexpectedly accepted" >&2; cat "$log" >&2; exit 1
  fi
}

export_decl() {
  local tag="$1" proj="$2" exp="$3" mod="$4" decl="$5" out="$6"
  ( cd "$proj" && lake env "$exp" "$mod" -- "$decl" ) >"$out" 2>"$out.err"
  local rc=$?
  local bytes; bytes=$(stat -c '%s' "$out" 2>/dev/null || echo 0)
  if [ "$rc" -ne 0 ] || [ "$bytes" -eq 0 ]; then
    echo "FATAL: export failed for $tag $mod $decl rc=$rc bytes=$bytes" >&2
    cat "$out.err" >&2
    exit 1
  fi
  echo "exported $tag $mod.$decl bytes=$bytes"
}

write_meta() {
  echo "runner=$(uname -srm) cpus=$(nproc) mem_kb=$(awk '/MemTotal/{print $2}' /proc/meminfo)"
  echo "rustc=$(rustc --version 2>/dev/null || echo unknown)"
  for tool in before pr45 master; do
    echo "nanoda_${tool}_commit=$(cat "$WORK/bin/nanoda-$tool.sha" 2>/dev/null || echo unknown)"
    echo "nanoda_${tool}_sha256=$(sha256sum "$WORK/bin/nanoda-$tool" 2>/dev/null | cut -d' ' -f1)"
  done
  for tag in v4.35.0-rc3 v4.33.0; do
    echo "lean4export_${tag}_sha256=$(sha256sum "$WORK/lean4export-$tag/.lake/build/bin/lean4export" 2>/dev/null | cut -d' ' -f1)"
  done
  echo "perf_instructions_available=$HAVE_PERF"
}
write_meta >"$OUT/meta.txt"

# ---- v4.35.0-rc3 cases ----
TAG=v4.35.0-rc3
PROJ="$OUT/proj-$TAG"
EXP="$WORK/lean4export-$TAG/.lake/build/bin/lean4export"
make_project "$TAG" "$PROJ" Irr Proj Rat Bad
write_cases_435 "$PROJ"
for mod in Irr Proj Rat Bad; do
  check_module "$TAG" "$PROJ" "$mod" accept
done
check_module "$TAG" "$PROJ" Invalid reject

declare -A EXPORT_BYTES
for pair in "irrelevance-refutes:Irr:irrelevance_refutes" "proj-lazy-struct:Proj:proj_lazy_struct" \
            "rat_g1e3:Rat:rat_g1e3" "rat_g1e4:Rat:rat_g1e4" "rat_g1e5:Rat:rat_g1e5" "rat_g1e6:Rat:rat_g1e6" "bad-axiom-control:Bad:bad_axiom"; do
  case_name=${pair%%:*}; rest=${pair#*:}; mod=${rest%%:*}; decl=${rest#*:}
  f="$OUT/export-$TAG-$case_name.export"
  export_decl "$TAG" "$PROJ" "$EXP" "$mod" "$decl" "$f"
  EXPORT_BYTES[$case_name]=$(stat -c '%s' "$f")
done

run_one() {
  local lean="$1" case_name="$2" tool="$3" limit="$4" mem="$5" expected="$6"
  local bin="$WORK/bin/nanoda-$tool"
  local commit; commit=$(cat "$WORK/bin/nanoda-$tool.sha")
  local f="$OUT/export-$lean-$case_name.export"
  local cfg="$OUT/config-$lean-$case_name-$tool.json"
  make_config "$cfg" "$f"
  local bytes=${EXPORT_BYTES[$case_name]:-$(stat -c '%s' "$f")}
  run_native "$lean" "$case_name" "$tool" "$bin" "$cfg" "$limit" "$mem" "$expected" "$bytes"
}

for case_name in irrelevance-refutes proj-lazy-struct rat_g1e3 rat_g1e4 rat_g1e5 rat_g1e6; do
  case "$case_name" in
    rat_g1e3) limit=120 ;;
    rat_g1e4|rat_g1e5) limit=180 ;;
    *) limit=600 ;;
  esac
  for tool in before pr45 master; do
    run_one "$TAG" "$case_name" "$tool" "$limit" 8192 accept
  done
done
run_one "$TAG" bad-axiom-control pr45 120 8192 reject

if [ "$HAVE_PERF" = 0 ]; then
  if ! command -v valgrind >/dev/null 2>&1; then
    sudo apt-get update -qq >/dev/null && sudo apt-get install -y -qq valgrind >/dev/null
  fi
  for tool in before pr45; do
    bin="$WORK/bin/nanoda-$tool"
    commit=$(cat "$WORK/bin/nanoda-$tool.sha")
    cfg="$OUT/config-$TAG-rat_g1e4-$tool.json"
    run_callgrind "$TAG" rat_g1e4 "$tool" "$bin" "$cfg" "${EXPORT_BYTES[rat_g1e4]}"
  done
fi

# ---- v4.33.0 case (v_rat_rfl) ----
TAG=v4.33.0
PROJ="$OUT/proj-$TAG"
EXP="$WORK/lean4export-$TAG/.lake/build/bin/lean4export"
make_project "$TAG" "$PROJ" VRat
write_cases_433 "$PROJ"
check_module "$TAG" "$PROJ" VRat accept
case_name=v-rat-rfl
f="$OUT/export-$TAG-$case_name.export"
export_decl "$TAG" "$PROJ" "$EXP" VRat v_rat_rfl "$f"
EXPORT_BYTES[$case_name]=$(stat -c '%s' "$f")
for tool in before pr45 master; do
  run_one "$TAG" "$case_name" "$tool" 600 8192 accept
done

echo "==== lean-builds.tsv ===="
cat "$LEAN_BUILDS"
echo "==== results.tsv ===="
cat "$RESULTS"
echo "==== callgrind.tsv ===="
[ -f "$CALLGRIND" ] && cat "$CALLGRIND"
