#!/usr/bin/env bash
# Test a target-side proof correction for #85: use the existing abstract lemma Dag.sideB_isSrc
# instead of inlining List.mem_filter.mp on the concrete dagB.sideB.
# Usage: run-nanoda-85-correction.sh WORK_DIR OUT_DIR ORIGINAL_EXPORT [LIMIT_SECONDS] [MEMORY_MIB]
set -uo pipefail
WORK="${1:?work dir}"; OUT="${2:?out dir}"; ORIGINAL="${3:?original export}"
LIMIT="${4:-300}"; MEMMIB="${5:-8192}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="$WORK/target"
mkdir -p "$OUT"
LOG="$OUT/correction.log"
exec > >(tee -a "$LOG") 2>&1
echo "== start $(date -u +%FT%TZ)"
cd "$TARGET"

echo "== apply proof-only correction $(date -u +%FT%TZ)"
cp IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean "$OUT/DataTraceB.original.lean"
python3 - "$TARGET/IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = """  have hfirst := fseq_sideBlocks_x n (dagB.opsFirst planB) F.side
    (fun op ho => by
      have hm := (dagB.mem_opsFirst planB ho).1
      simpa only [Bool.not_eq_true'] using (List.mem_filter.mp hm).2)
  have hrest := fseq_sideBlocks_x n (dagB.opsRest planB) F.side
    (fun op ho => by
      have hm := (dagB.mem_opsRest planB ho).1
      simpa only [Bool.not_eq_true'] using (List.mem_filter.mp hm).2)"""
new = """  have hfirst := fseq_sideBlocks_x n (dagB.opsFirst planB) F.side
    (fun op ho => dagB.sideB_isSrc op (dagB.mem_opsFirst planB ho).1)
  have hrest := fseq_sideBlocks_x n (dagB.opsRest planB) F.side
    (fun op ho => dagB.sideB_isSrc op (dagB.mem_opsRest planB ho).1)"""
assert old in s, "expected target proof block not found"
open(p, 'w').write(s.replace(old, new, 1))
PY
git diff -- IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean >"$OUT/correction.diff"
cat "$OUT/correction.diff"
echo "original_source_sha256=$(sha256sum "$OUT/DataTraceB.original.lean" | cut -d' ' -f1)"
echo "corrected_source_sha256=$(sha256sum "$TARGET/IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean" | cut -d' ' -f1)"

echo "== cache get $(date -u +%FT%TZ)"
start=$(date +%s)
lake exe cache get >"$OUT/cache.log" 2>&1
rc=$?; echo "cache_get_rc=$rc seconds=$(( $(date +%s) - start ))"
if [ "$rc" -ne 0 ]; then tail -60 "$OUT/cache.log"; exit 1; fi

echo "== build corrected closure $(date -u +%FT%TZ)"
start=$(date +%s)
LEAN_NUM_THREADS=1 taskset -c 0,1 lake build +IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB:olean >"$OUT/build-DataTraceB.log" 2>&1
rc=$?; bsec=$(( $(date +%s) - start ))
echo "build_rc=$rc seconds=$bsec"
tail -20 "$OUT/build-DataTraceB.log"
if [ "$rc" -ne 0 ]; then exit 1; fi

echo "== build lean4export and export corrected theorem $(date -u +%FT%TZ)"
EXP="$WORK/lean4export"
if [ ! -x "$EXP/.lake/build/bin/lean4export" ]; then
  git clone --quiet --filter=blob:none https://github.com/leanprover/lean4export.git "$EXP"
  cd "$EXP"
  git checkout -q cacf989
  printf 'leanprover/lean4:v4.34.1\n' > lean-toolchain
  lake build >"$OUT/lean4export-build.log" 2>&1 || { tail -40 "$OUT/lean4export-build.log"; exit 1; }
fi
cd "$TARGET"
CORRECTED="$OUT/corrected.export"
start=$(date +%s)
/usr/bin/time -v lake env "$EXP/.lake/build/bin/lean4export" \
  IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB -- \
  IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace \
  >"$CORRECTED" 2>"$OUT/export.err"
rc=$?; esec=$(( $(date +%s) - start ))
echo "export_rc=$rc seconds=$esec bytes=$(stat -c '%s' "$CORRECTED")"
echo "corrected_export_sha256=$(sha256sum "$CORRECTED" | cut -d' ' -f1)"
if [ "$rc" -ne 0 ]; then tail -20 "$OUT/export.err"; exit 1; fi

# Negative-control input: replace the target theorem proof value by its type expression (ill-typed).
python3 - "$CORRECTED" "$OUT/corrected-bad.export" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
lines = open(src).readlines()
last = json.loads(lines[-1])
assert 'thm' in last, last
last['thm']['value'] = last['thm']['type']
lines[-1] = json.dumps(last, separators=(',', ':')) + '\n'
open(dst, 'w').writelines(lines)
PY

make_config() {
  local cfg="$1" export="$2"
  python3 -c 'import json,sys; json.dump({"export_file_path":sys.argv[2],"use_stdin":False,"permitted_axioms":["propext","Classical.choice","Quot.sound"],"unpermitted_axiom_hard_error":False,"num_threads":1,"stack_size_bytes":1073741824,"nat_extension":True,"string_extension":True,"print_success_message":True,"print_axioms":False,"pp_declars":[],"pp_to_stdout":False}, open(sys.argv[1],"w"), indent=2)' "$cfg" "$export"
}
make_config "$OUT/nanoda-original-control.json" "$ORIGINAL"
make_config "$OUT/nanoda-corrected.json" "$CORRECTED"
make_config "$OUT/nanoda-corrected-bad.json" "$OUT/corrected-bad.export"

HELPER="$HERE/run_sampled.py"
echo "== negative control: original export, nanoda issue $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-original-control --limit "$LIMIT" --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/nanoda-issue" "$OUT/nanoda-original-control.json" >"$OUT/nanoda-original-control.run.txt"
echo "== positive control: corrected export, nanoda issue $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-corrected --limit "$LIMIT" --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/nanoda-issue" "$OUT/nanoda-corrected.json" >"$OUT/nanoda-corrected.run.txt"
echo "== positive control: corrected export, con-leche $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name con-leche-corrected --limit "$LIMIT" --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/con-leche" --jobs=1 --progress=5s "$CORRECTED" >"$OUT/con-leche-corrected.run.txt"
echo "== negative control: ill-typed corrected export, nanoda issue $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-corrected-bad --limit 60 --memory-mib 2048 --sample-seconds 1 -- "$WORK/bin/nanoda-issue" "$OUT/nanoda-corrected-bad.json" >"$OUT/nanoda-corrected-bad.run.txt"
echo "== negative control: ill-typed corrected export, con-leche $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name con-leche-corrected-bad --limit 60 --memory-mib 2048 --sample-seconds 1 -- "$WORK/bin/con-leche" --jobs=1 --progress=5s "$OUT/corrected-bad.export" >"$OUT/con-leche-corrected-bad.run.txt"

python3 - "$OUT" <<'PY'
import json, re, sys, pathlib
out = pathlib.Path(sys.argv[1])
cases = [
    ("nanoda-original-control", "nanoda", "nanoda-original-control", "negative-baseline"),
    ("nanoda-corrected", "nanoda", "nanoda-corrected", "positive-corrected"),
    ("con-leche-corrected", "con-leche", "con-leche-corrected", "positive-corrected"),
    ("nanoda-corrected-bad", "nanoda", "nanoda-corrected-bad", "negative-illtyped"),
    ("con-leche-corrected-bad", "con-leche", "con-leche-corrected-bad", "negative-illtyped"),
]
rows = []
for label, tool, name, role in cases:
    d = json.load(open(out / (name + ".json")))
    stdout = (out / (name + ".stdout")).read_text(errors="replace")
    stderr = (out / (name + ".stderr")).read_text(errors="replace")
    if tool == "nanoda":
        ok = bool(re.search(r"Checked [0-9]+ declarations with no (?:typechecker )?errors", stdout))
    else:
        ok = "accepted" in (stdout + stderr).lower() and d["exit_code"] == 0
    if d["timed_out"]:
        verdict = "TIMEOUT"
    elif d["exit_code"] == 0 and ok:
        verdict = "ACCEPTED"
    elif d["exit_code"] == 0:
        verdict = "NO_ACCEPT_LINE"
    elif d.get("signal") not in (None, 0):
        verdict = "ABORT"
    else:
        verdict = "ERROR"
    rows.append((label, role, tool, verdict, d["wall_seconds"], d["maxrss_kb"], d["peak_sampled_rss_kb"],
                 d["exit_code"], d["signal"], d["timed_out"], d["memory_mib"], d["limit_seconds"]))
with open(out / "results.tsv", "w") as f:
    f.write("case\trole\ttool\tverdict\twall_seconds\tmaxrss_kb\tpeak_sampled_rss_kb\texit_code\tsignal\ttimed_out\tmemory_mib\tlimit_seconds\n")
    for r in rows:
        f.write("\t".join(str(x) for x in r) + "\n")
print(open(out / "results.tsv").read())
PY

{
  echo "target_commit=$(git -C "$TARGET" rev-parse HEAD)"
  echo "lean_toolchain=$(cat "$TARGET/lean-toolchain")"
  echo "lean_version=$(cd "$TARGET" && lake env lean --version | head -1)"
  echo "build_seconds=$bsec"
  echo "export_seconds=$esec"
  echo "corrected_export_sha256=$(sha256sum "$CORRECTED" | cut -d' ' -f1)"
  echo "corrected_export_bytes=$(stat -c '%s' "$CORRECTED")"
  echo "corrected_export_lines=$(wc -l < "$CORRECTED")"
  echo "correction_diff_sha256=$(sha256sum "$OUT/correction.diff" | cut -d' ' -f1)"
} >"$OUT/meta.txt"
echo "== done $(date -u +%FT%TZ)"
