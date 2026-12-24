#!/usr/bin/env bash
# Diagnosis runs for issue #85: dependency-only partition, instrumented progress, and current nanoda master.
# Usage: run-nanoda-85-diag.sh WORK_DIR OUT_DIR EXPORT_FILE [LIMIT_SECONDS] [MEMORY_MIB]
set -uo pipefail
WORK="${1:?work dir}"; OUT="${2:?out dir}"; EXPORT="${3:?export file}"
LIMIT="${4:-900}"; MEMMIB="${5:-8192}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HELPER="$HERE/run_sampled.py"
mkdir -p "$OUT"

make_config() {
  local cfg="$1" export="$2"
  python3 - "$cfg" "$export" <<'PY'
import json, sys
cfg, export = sys.argv[1], sys.argv[2]
json.dump({
    "export_file_path": export,
    "use_stdin": False,
    "permitted_axioms": ["propext", "Classical.choice", "Quot.sound"],
    "unpermitted_axiom_hard_error": False,
    "num_threads": 1,
    "stack_size_bytes": 1073741824,
    "nat_extension": True,
    "string_extension": True,
    "print_success_message": True,
    "print_axioms": False,
    "pp_declars": [],
    "pp_to_stdout": False,
}, open(cfg, "w"), indent=2)
PY
}

# Dependency-only partition: keep the export through the declaration before the final target theorem.
python3 - "$EXPORT" "$OUT/deps-only.export" <<'PY'
import re, sys
src, dst = sys.argv[1], sys.argv[2]
pat = re.compile(rb'^\{"(thm|def|axiom|opaque|quot|inductive)":')
decl_lines = []
with open(src, 'rb') as f:
    for i, line in enumerate(f):
        if pat.match(line):
            decl_lines.append(i)
assert len(decl_lines) >= 2, decl_lines
cut_after = decl_lines[-2]
print(f"export declarations={len(decl_lines)} keeping through line={cut_after} (drop target at line={decl_lines[-1]})")
with open(src, 'rb') as f, open(dst, 'wb') as g:
    for i, line in enumerate(f):
        if i > cut_after:
            break
        g.write(line)
PY

DEPS="$OUT/deps-only.export"
make_config "$OUT/nanoda-deps-only.json" "$DEPS"
make_config "$OUT/nanoda-full-progress.json" "$EXPORT"
make_config "$OUT/nanoda-master-full.json" "$EXPORT"

echo "== nanoda issue 8de7e0c4 on deps-only $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-deps-only --limit 300 \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/nanoda-issue" "$OUT/nanoda-deps-only.json" >"$OUT/nanoda-deps-only.run.txt"
echo "== con-leche 2605918 on deps-only $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name con-leche-deps-only --limit 300 \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/con-leche" --jobs=1 --progress=5s "$DEPS" >"$OUT/con-leche-deps-only.run.txt"
echo "== nanoda issue instrumented on full export $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-full-progress --limit "$LIMIT" \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/nanoda-issue-progress" "$OUT/nanoda-full-progress.json" >"$OUT/nanoda-full-progress.run.txt"
echo "== nanoda master 7aa17cf on full export $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-master-full --limit "$LIMIT" \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- "$WORK/bin/nanoda-master" "$OUT/nanoda-master-full.json" >"$OUT/nanoda-master-full.run.txt"

python3 - "$OUT" <<'PY'
import json, re, sys, pathlib
out = pathlib.Path(sys.argv[1])
cases = [
    ("nanoda-issue-deps-only", "nanoda", "nanoda-deps-only"),
    ("con-leche-deps-only", "con-leche", "con-leche-deps-only"),
    ("nanoda-issue-progress-full", "nanoda", "nanoda-full-progress"),
    ("nanoda-master-full", "nanoda", "nanoda-master-full"),
]
rows = []
for label, tool, name in cases:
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
    rows.append((label, tool, verdict, d["wall_seconds"], d["maxrss_kb"], d["peak_sampled_rss_kb"],
                 d["exit_code"], d["signal"], d["timed_out"], d["memory_mib"], d["limit_seconds"]))
with open(out / "results.tsv", "w") as f:
    f.write("case\ttool\tverdict\twall_seconds\tmaxrss_kb\tpeak_sampled_rss_kb\texit_code\tsignal\ttimed_out\tmemory_mib\tlimit_seconds\n")
    for r in rows:
        f.write("\t".join(str(x) for x in r) + "\n")
print(open(out / "results.tsv").read())
PY
