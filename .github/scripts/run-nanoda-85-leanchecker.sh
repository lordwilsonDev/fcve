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
SRC_REL="IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean"
SRC="$TARGET/$SRC_REL"
ORIGINAL_SHA="19368d255b5d4a426a343fc887e3ad904b42bc09dd2c2aa1d70e98cd2227968c"
CORRECTED_SHA="a279d140b726226967bdea2ff9fd6a7d7e2a553fcbb20ca7ded9495e30821a7c"
echo "== apply candidate proof patch $(date -u +%FT%TZ)"
cp "$SRC" "$OUT/DataTraceB.original.lean"
printf '%s  %s\n' "$ORIGINAL_SHA" "$SRC" | sha256sum -c - || { echo "ERROR: unexpected original DataTraceB hash" >&2; exit 1; }
python3 - "$SRC" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1]); s = p.read_text()
marker = "/-- The actual source trace, retaining the plan's source order and repeated frames. -/"
assert s.count(marker) == 1
helper = """-- Abstract all list blocks before constructing the equality proof.
private theorem stage_source_trace_chunks (n : Nat)
    (R1 A S1 C R2 B S2 O U : List (List (FGate LW 23)))
    (hr1 : fseq (.inl (.x n)) R1.flatten = [])
    (hs1 : fseq (.inl (.x n)) S1.flatten = [])
    (hc : fseq (.inl (.x n)) C.flatten = [])
    (hr2 : fseq (.inl (.x n)) R2.flatten = [])
    (hs2 : fseq (.inl (.x n)) S2.flatten = [])
    (ho : fseq (.inl (.x n)) O.flatten = []) :
    fseq (.inl (.x n)) ((R1 ++ A ++ S1) ++ C ++
      (R2 ++ B ++ S2 ++ O ++ U)).flatten =
      fseq (.inl (.x n)) A.flatten ++ fseq (.inl (.x n)) B.flatten ++
        fseq (.inl (.x n)) U.flatten := by
  simp only [List.flatten_append, fseq_append, hr1, hs1, hc, hr2, hs2, ho,
    List.nil_append, List.append_nil, List.append_assoc]

"""
old = """  simp only [stage, blocks, preBlocks, postBlocks, List.flatten_append, fseq_append,
    fseq_readBlocks_x, hfirst, hrest, fseq_outBlocks_x, hc, List.nil_append,
    List.append_assoc]"""
new = """  exact stage_source_trace_chunks n
    (readBlocks F nowSlots) (opBlocks (dagB.vNow planB) F.source)
    (opBlocks (dagB.opsFirst planB) F.side)
    ((List.finRange 23).map (centreBlockAt centreSlots centreTargets))
    (readBlocks F (lateSlots F.readoutOrder)) (opBlocks (dagB.vLate planB) F.source)
    (opBlocks (dagB.opsRest planB) F.side) (outBlocks F)
    (opBlocks (dagB.vNow planB ++ dagB.vLate planB ++ dagB.opsFirst planB ++
      dagB.opsRest planB).reverse (fun _ => 1))
    (fseq_readBlocks_x F nowSlots n) hfirst hc
    (fseq_readBlocks_x F (lateSlots F.readoutOrder) n) hrest (fseq_outBlocks_x F n)"""
assert s.count(old) == 1
new_s = s.replace(marker, helper + marker, 1).replace(old, new, 1)
def signature(t): return t.split("theorem stage_source_trace (", 1)[1].split(":= by", 1)[0]
assert signature(s) == signature(new_s)
assert new_s.replace(helper, "", 1).replace(new, old, 1) == s
p.write_text(new_s)
PY
printf '%s  %s\n' "$CORRECTED_SHA" "$SRC" | sha256sum -c - || { echo "ERROR: candidate patch did not produce expected hash" >&2; exit 1; }
SOURCE_SHA="$CORRECTED_SHA"
echo "source_original_sha256=$ORIGINAL_SHA"
echo "source_candidate_sha256=$SOURCE_SHA"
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
  echo "sample BData03 ir sha256:"
  sha256sum "$LEANLIB/IntegerMultBounds/MathlibTM2/M8/Local/DataB/BData03.ir" 2>/dev/null || true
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

python3 - "$OUT" "$LEANLIB" "${#MODULES[@]}" "${#STILL_MISSING[@]}" "$probe_rc" "$probe_ir" "$bsec" "$RETRY_SECONDS" <<'PY'
import hashlib, json, pathlib, subprocess, sys
out, leanlib, mod_count, missing, probe_rc, probe_ir, build_sec, retry_sec = sys.argv[1:]
leanlib = pathlib.Path(leanlib)
def count(pattern):
    return sum(1 for _ in leanlib.glob(pattern))
bdata = leanlib / "IntegerMultBounds/MathlibTM2/M8/Local/DataB/BData03.ir"
meta = {
    "local_modules": int(mod_count),
    "local_olean": count("IntegerMultBounds/**/*.olean"),
    "local_ir": count("IntegerMultBounds/**/*.ir"),
    "local_ir_sig": count("IntegerMultBounds/**/*.ir.sig"),
    "mathlib_ir": len(list((leanlib.parent.parent.parent / "packages/mathlib/.lake/build/lib/lean").glob("Mathlib/**/*.ir"))),
    "missing_local_ir": int(missing),
    "probe_rc": int(probe_rc),
    "probe_ir": int(probe_ir),
    "build_seconds": int(build_sec),
    "retry_seconds": int(retry_sec),
    "bdata03_ir_exists": bdata.is_file(),
    "bdata03_ir_bytes": bdata.stat().st_size if bdata.is_file() else None,
    "bdata03_ir_sha256": hashlib.sha256(bdata.read_bytes()).hexdigest() if bdata.is_file() else None,
}
pathlib.Path(out, "ir-meta.json").write_text(json.dumps(meta, indent=2) + "\n")
print(json.dumps(meta, indent=2))
PY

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
    echo "source_DataTraceB_original_sha256=$ORIGINAL_SHA"
    echo "source_DataTraceB_sha256=$SOURCE_SHA"
    echo "source_DataTraceB_expected_sha256=$CORRECTED_SHA"
    echo "source_DataTraceB_is_corrected_candidate=true"
    echo "build_seconds=$bsec"
    echo "ir_probe_rc=$probe_rc ir_probe_ir=$probe_ir"
    echo "missing_ir_before=${#MISSING[@]}"
    echo "missing_ir_after=${#STILL_MISSING[@]}"
    echo "retry_seconds=$RETRY_SECONDS"
  } >"$OUT/meta.txt"
  exit 1
fi

REPLAY_SOURCE_SHA="$(sha256sum "$SRC" | cut -d' ' -f1)"
if [ "$REPLAY_SOURCE_SHA" != "$CORRECTED_SHA" ]; then
  echo "ERROR: replay source is not the corrected candidate file: $REPLAY_SOURCE_SHA" >&2
  {
    echo "replay_source_relpath=$SRC_REL"
    echo "replay_source_sha256=$REPLAY_SOURCE_SHA"
    echo "replay_source_expected_sha256=$CORRECTED_SHA"
    echo "replay_source_is_corrected_candidate=false"
  } >"$OUT/replay-source.txt"
  exit 1
fi
{
  echo "replay_source_relpath=$SRC_REL"
  echo "replay_source_sha256=$REPLAY_SOURCE_SHA"
  echo "replay_source_expected_sha256=$CORRECTED_SHA"
  echo "original_source_sha256=$ORIGINAL_SHA"
  echo "replay_source_is_corrected_candidate=true"
} >"$OUT/replay-source.txt"
echo "replay_source_assertion=PASS sha256=$REPLAY_SOURCE_SHA"

echo "== leanchecker replay DataTraceB with 8192 MiB address-space cap $(date -u +%FT%TZ)"
export LEAN_NUM_THREADS=1
python3 "$HERE/run_sampled.py" --outdir "$OUT" --name leanchecker-serial --limit "$LIMIT" \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- bash -c "cd '$TARGET' && exec lake env leanchecker -v IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB" >"$OUT/leanchecker.run.txt"

echo "== leanchecker replay DataTraceB under 14336 MiB (14 GiB) physical cgroup cap $(date -u +%FT%TZ)"
LEAN_PATH_PHYS="$(lake env printenv LEAN_PATH)"
LEANCHECKER_BIN_DIR="$HOME/.elan/toolchains/leanprover--lean4---v4.34.1/bin"
LEANCHECKER_BIN="$LEANCHECKER_BIN_DIR/leanchecker"
echo "lean_path_physical=$LEAN_PATH_PHYS"
echo "leanchecker_bin=$LEANCHECKER_BIN"
python3 "$HERE/run_physical_control.py" --outdir "$OUT" --name leanchecker-physical \
  --memory-mib 14336 --limit 600 -- /usr/bin/env PATH="$LEANCHECKER_BIN_DIR:/usr/bin:/bin" LEAN_PATH="$LEAN_PATH_PHYS" "$LEANCHECKER_BIN" -v IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB >"$OUT/leanchecker-physical.run.txt"
tail -c 1500 "$OUT/leanchecker-physical.stdout" 2>/dev/null; echo
tail -c 1500 "$OUT/leanchecker-physical.stderr" 2>/dev/null; echo

python3 - "$OUT" <<'PY'
import json, re, sys, pathlib
out = pathlib.Path(sys.argv[1])
rows = []
def cgroup_oom_killed(probe):
    if not isinstance(probe, dict):
        return False
    if "cgroup_oom_kill" in probe:
        return bool(probe.get("cgroup_oom_kill"))
    def oom(events):
        events = events or {}
        try:
            return int(events.get("oom_kill", 0) or 0) + int(events.get("oom_group_kill", 0) or 0)
        except (TypeError, ValueError):
            return 0
    start = (probe.get("start") or {}).get("memory_events") or {}
    end = (probe.get("end") or {}).get("memory_events") or {}
    return oom(end) > oom(start)

def classify_log(stdout, stderr, exit_code, timed_out, signal, result_lines, cgroup_probe=None):
    log = (stdout or "") + "\n" + (stderr or "")
    if re.search(r"command not found|executable file not found|could not execute|could not execute external process|No such file or directory", log, re.I):
        return "TOOL_ERROR"
    if re.search(r"failed to read file.*\.ir", log, re.I):
        return "IR_READ_FAILED_UNDER_LIMIT_NOT_VERDICT"
    if re.search(r"out of memory|bad_alloc|oom-kill|memory allocation.*failed|killed by signal|finished with result:\s*oom", log, re.I) or any("oom-kill" in x.lower() for x in result_lines) or cgroup_oom_killed(cgroup_probe):
        return "RESOURCE_ABORT_NOT_VERDICT"
    if result_lines and any(re.search(r"timeout", x, re.I) for x in result_lines):
        return "TIMEOUT_NOT_VERDICT"
    if timed_out:
        return "TIMEOUT_NOT_VERDICT"
    if signal not in (None, 0) or exit_code in (134, 137):
        return "RESOURCE_ABORT_NOT_VERDICT"
    if exit_code == 0:
        if "replaying IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB" in stdout and not re.search(r"error|exception|found a problem", log, re.I):
            return "REPLAY_COMPLETED_EXIT0"
        return "NO_REPLAY_LINE"
    if re.search(r"type mismatch|type error|invalid proof|invalid declaration|not definitionally equal|def_eq|found a problem", log, re.I):
        return "REJECTED_WITH_DIAGNOSTIC"
    return "NONZERO_NO_DIAGNOSTIC"

# Address-space capped run (run_sampled)
d = json.load(open(out / "leanchecker-serial.json"))
stdout = (out / "leanchecker-serial.stdout").read_text(errors="replace")
stderr = (out / "leanchecker-serial.stderr").read_text(errors="replace")
verdict = classify_log(stdout, stderr, d.get("exit_code"), bool(d.get("timed_out")), d.get("signal"), [])
rows.append(("leanchecker-serial", "leanchecker", verdict, d["wall_seconds"], d["maxrss_kb"], d["peak_sampled_rss_kb"],
             d["exit_code"], d["signal"], d["timed_out"], d["memory_mib"], d["limit_seconds"]))
# Physical cgroup run (run_physical_control)
p = out / "leanchecker-physical.json"
if p.exists():
    q = json.load(open(p))
    pstdout = (out / "leanchecker-physical.stdout").read_text(errors="replace")
    pstderr = (out / "leanchecker-physical.stderr").read_text(errors="replace")
    pverdict = classify_log(pstdout, pstderr, q.get("exit_code"), bool(q.get("timed_out")), q.get("signal"), q.get("result_lines", []), q.get("cgroup_probe"))
    rows.append(("leanchecker-physical", "leanchecker", pverdict, q.get("wall_seconds"), q.get("maxrss_kb"), q.get("peak_sampled_process_rss_kb"),
                 q.get("exit_code"), q.get("signal"), q.get("timed_out"), q.get("memory_mib"), q.get("limit_seconds")))
else:
    rows.append(("leanchecker-physical", "leanchecker", "TOOL_ERROR", None, None, None, None, None, False, 14336, 600))
with open(out / "results.tsv", "w") as f:
    f.write("case\ttool\tverdict\twall_seconds\tmaxrss_kb\tpeak_sampled_rss_kb\texit_code\tsignal\ttimed_out\tmemory_mib\tlimit_seconds\n")
    for row in rows:
        f.write("\t".join(str(x) for x in row) + "\n")
print(open(out / "results.tsv").read())
print("serial stdout:", stdout[:1000])
print("serial stderr:", stderr[:1000])
if p.exists():
    print("physical stdout:", pstdout[:2000])
    print("physical stderr:", pstderr[:2000])
    print("physical cgroup_oom_kill:", q.get("cgroup_oom_kill"), "cgroup_memory_peak_bytes:", q.get("cgroup_memory_peak_bytes"), "parent_cgroup:", json.dumps(q.get("parent_cgroup")), "host_meminfo:", json.dumps(q.get("host_meminfo")))
PY

{
  echo "target_commit=$(git -C "$TARGET" rev-parse HEAD)"
  echo "lean_toolchain=$(cat "$TARGET/lean-toolchain")"
  echo "lean_version=$(cd "$TARGET" && lake env lean --version | head -1)"
  echo "source_DataTraceB_original_sha256=$ORIGINAL_SHA"
  echo "source_DataTraceB_sha256=$SOURCE_SHA"
  echo "source_DataTraceB_expected_sha256=$CORRECTED_SHA"
  echo "source_DataTraceB_is_corrected_candidate=true"
  echo "build_seconds=$bsec"
  echo "ir_probe_rc=$probe_rc ir_probe_ir=$probe_ir"
  echo "missing_ir_before=${#MISSING[@]}"
  echo "missing_ir_after=${#STILL_MISSING[@]}"
  echo "retry_seconds=$RETRY_SECONDS"
} >"$OUT/meta.txt"
echo "== done $(date -u +%FT%TZ)"
