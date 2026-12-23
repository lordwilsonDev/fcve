#!/usr/bin/env bash
# Run nanoda and con-leche on the isolated issue #85 theorem export under bounded resources.
# Usage: run-nanoda-85-checks.sh WORK_DIR OUT_DIR EXPORT_FILE [LIMIT_SECONDS] [MEMORY_MIB]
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

NANODA="$WORK/bin/nanoda-issue"
CLBIN="$WORK/bin/con-leche"
CFG="$OUT/nanoda-issue.json"
make_config "$CFG" "$EXPORT"

echo "== nanoda serial $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name nanoda-issue-serial --limit "$LIMIT" \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- "$NANODA" "$CFG" >"$OUT/nanoda-issue.run.txt"
echo "== con-leche serial $(date -u +%FT%TZ)"
python3 "$HELPER" --outdir "$OUT" --name con-leche-serial --limit "$LIMIT" \
  --memory-mib "$MEMMIB" --sample-seconds 1 -- "$CLBIN" --jobs=1 --progress=5s "$EXPORT" >"$OUT/con-leche.run.txt"

python3 - "$OUT" <<'PY'
import json, re, sys, pathlib
out = pathlib.Path(sys.argv[1])
rows = []
for name, tool in [("nanoda-issue-serial", "nanoda"), ("con-leche-serial", "con-leche")]:
    d = json.load(open(out / (name + ".json")))
    stdout = (out / (name + ".stdout")).read_text(errors="replace")
    stderr = (out / (name + ".stderr")).read_text(errors="replace")
    if tool == "nanoda":
        ok = bool(re.search(r"Checked [0-9]+ declarations with no (?:typechecker )?errors", stdout))
        verdict = "ACCEPTED" if ok and d["exit_code"] == 0 else "NO_ACCEPT_LINE"
    else:
        ok = "accepted" in (stdout + stderr).lower() and d["exit_code"] == 0
        verdict = "ACCEPTED" if ok else "NO_ACCEPT_LINE"
    if d["timed_out"]:
        verdict = "TIMEOUT"
    elif d["exit_code"] not in (0, None):
        verdict = "ABORT" if d.get("signal") not in (None, 0) else "ERROR"
    if d["exit_code"] == 0 and ok:
        verdict = "ACCEPTED"
    rows.append((tool, verdict, d["wall_seconds"], d["maxrss_kb"], d["peak_sampled_rss_kb"],
                 d["exit_code"], d["signal"], d["timed_out"], d["memory_mib"], d["limit_seconds"]))
with open(out / "results.tsv", "w") as f:
    f.write("tool\tverdict\twall_seconds\tmaxrss_kb\tpeak_sampled_rss_kb\texit_code\tsignal\ttimed_out\tmemory_mib\tlimit_seconds\n")
    for r in rows:
        f.write("\t".join(str(x) for x in r) + "\n")
print(open(out / "results.tsv").read())
PY
