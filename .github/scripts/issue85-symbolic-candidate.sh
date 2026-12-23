#!/usr/bin/env bash
# Experimental source-level optimization. No upstream kernel edits.
set -euo pipefail
WORK="$(realpath "$1")"; OUT="$2"; mkdir -p "$OUT"; OUT="$(realpath "$OUT")"
HERE="$(cd "$(dirname "$0")" && pwd)"
TARGET="$WORK/target"
B="$HOME/.elan/toolchains/leanprover--lean4---v4.36.0/bin"
DECL=IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace
MOD=IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB
FILE=IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean
cd "$TARGET"
git rev-parse HEAD | tee "$OUT/source-commit.txt"
test "$(git rev-parse HEAD)" = aaf10926643826a69f868f7e0694cc34cad25060
cp "$FILE" "$OUT/original.lean"
printf '19368d255b5d4a426a343fc887e3ad904b42bc09dd2c2aa1d70e98cd2227968c  %s\n' "$FILE" | sha256sum -c
python3 - "$FILE" <<'PY'
import pathlib,sys
p=pathlib.Path(sys.argv[1]); s=p.read_text()
marker="/-- The actual source trace, retaining the plan's source order and repeated frames. -/"
assert s.count(marker)==1
helper="""-- Abstract all list blocks before constructing the equality proof.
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
old="""  simp only [stage, blocks, preBlocks, postBlocks, List.flatten_append, fseq_append,
    fseq_readBlocks_x, hfirst, hrest, fseq_outBlocks_x, hc, List.nil_append,
    List.append_assoc]"""
new="""  exact stage_source_trace_chunks n
    (readBlocks F nowSlots) (opBlocks (dagB.vNow planB) F.source)
    (opBlocks (dagB.opsFirst planB) F.side)
    ((List.finRange 23).map (centreBlockAt centreSlots centreTargets))
    (readBlocks F (lateSlots F.readoutOrder)) (opBlocks (dagB.vLate planB) F.source)
    (opBlocks (dagB.opsRest planB) F.side) (outBlocks F)
    (opBlocks (dagB.vNow planB ++ dagB.vLate planB ++ dagB.opsFirst planB ++
      dagB.opsRest planB).reverse (fun _ => 1))
    (fseq_readBlocks_x F nowSlots n) hfirst hc
    (fseq_readBlocks_x F (lateSlots F.readoutOrder) n) hrest (fseq_outBlocks_x F n)"""
assert s.count(old)==1
new_s=s.replace(marker,helper+marker,1).replace(old,new,1)
def signature(t):return t.split("theorem stage_source_trace (",1)[1].split(":= by",1)[0]
assert signature(s)==signature(new_s)
assert new_s.replace(helper,"",1).replace(new,old,1)==s
p.write_text(new_s)
PY
git diff -- "$FILE" | tee "$OUT/candidate.diff"
test "$(git diff --name-only)" = "$FILE"
sha256sum "$OUT/original.lean" "$FILE" "$OUT/candidate.diff" > "$OUT/source-hashes.txt"
lake exe cache get >"$OUT/cache.log" 2>&1
LEAN_NUM_THREADS=1 lake build +"$MOD":olean >"$OUT/build.log" 2>&1 || { tail -60 "$OUT/build.log"; exit 1; }
printf 'import %s\n#print axioms %s\n#check %s\n' "$MOD" "$DECL" "$DECL" >"$OUT/Statement.lean"
lake env lean "$OUT/Statement.lean" >"$OUT/statement.log" 2>&1
cat "$OUT/statement.log"
python3 - "$OUT/statement.log" "$DECL" <<'PY'
import re,sys
s=open(sys.argv[1]).read()
m=re.search(r"'"+re.escape(sys.argv[2])+r"' depends on axioms: \[(.*?)\]",s,re.S)
assert m, "no exact target axiom report"
assert set(x.strip() for x in m.group(1).split(",") if x.strip()) <= {"propext","Classical.choice","Quot.sound"},m.group(1)
PY
git clone --quiet --filter=blob:none https://github.com/leanprover/lean4export.git "$WORK/exporter"
git -C "$WORK/exporter" checkout -q cacf989
git -C "$WORK/exporter" rev-parse HEAD >"$OUT/exporter-commit.txt"
printf 'leanprover/lean4:v4.34.1\n' >"$WORK/exporter/lean-toolchain"
(cd "$WORK/exporter" && lake build) >"$OUT/exporter-build.log" 2>&1
E="$OUT/candidate.export"
lake env "$WORK/exporter/.lake/build/bin/lean4export" "$MOD" -- "$DECL" > "$E" 2>"$OUT/export.err"
sha256sum "$E" >"$OUT/input-hashes.txt"
# Validate exact final declaration identity; construct corrupt and missing-proof controls.
python3 - "$E" "$OUT" "$DECL" <<'PY'
import json,pathlib,sys
p=pathlib.Path(sys.argv[1]); out=pathlib.Path(sys.argv[2]); target=sys.argv[3]; names={0:""}; last=None
with p.open("rb") as f:
    for raw in f:
        if not raw.endswith(b"\n"): raise ValueError("truncated export")
        d=json.loads(raw)
        if "in" in d:
            a=d.get("str") or d.get("num")
            if a is not None:
                part=a.get("str",a.get("num"))
                pre=names[a["pre"]]
                names[d["in"]]=(pre+"." if pre else "")+str(part)
        last=d
assert last and "thm" in last and names[last["thm"]["name"]]==target, (last,target)
def gate_final(d):
    if not d or "thm" not in d or names.get(d["thm"]["name"])!=target: raise ValueError("missing exact target")
gate_final(last)
wrong=json.loads(json.dumps(last))
wrong["thm"]["name"]=next(i for i,v in names.items() if v!=target)
for control in (None, wrong, {"def":last["thm"]}):
    try: gate_final(control)
    except ValueError: pass
    else: raise AssertionError("identity gate accepted invalid target")
with p.open("rb") as src, (out/"illtyped.export").open("wb") as dst:
    prev=src.readline()
    for line in src:
        dst.write(prev); prev=line
    last["thm"]["value"]=last["thm"]["type"]
    dst.write(json.dumps(last,separators=(",",":")).encode()+b"\n")
print("target record validated; missing/wrong/non-theorem identity unit tests passed")
PY
# Pinned original Nanoda implementation, plus two independent bundled implementations.
git clone --quiet https://github.com/ammkrn/nanoda_lib.git "$WORK/nanoda"
git -C "$WORK/nanoda" checkout -q 8de7e0c4ed3052745a7f8725164efd9e76d84c56
(cd "$WORK/nanoda" && cargo build --release --locked) >"$OUT/nanoda-build.log" 2>&1
N="$WORK/nanoda/target/release/nanoda_bin"
sha256sum "$N" "$B/con-leche" "$B/leanchecker" "$WORK/exporter/.lake/build/bin/lean4export" >"$OUT/checker-hashes.txt"
python3 - "$OUT" <<'PY'
import json,sys,pathlib
p=pathlib.Path(sys.argv[1])
for n in ("candidate","illtyped"):
    cfg=dict(export_file_path=str(p/(n+".export")),use_stdin=False,permitted_axioms=["propext","Classical.choice","Quot.sound"],unpermitted_axiom_hard_error=True,num_threads=1,stack_size_bytes=1073741824,nat_extension=True,string_extension=True,print_success_message=True,print_axioms=False,pp_declars=[],pp_to_stdout=False)
    (p/(n+".json")).write_text(json.dumps(cfg))
PY
run() {
  local name="$1"; shift
  python3 "$HERE/run_sampled.py" --outdir "$OUT" --name "$name" --limit 300 --memory-mib 8192 --sample-seconds 1 -- "$@"
  tail -c 2000 "$OUT/$name.stdout"; echo
  tail -c 2000 "$OUT/$name.stderr"; echo
}
export LEAN_NUM_THREADS=1
for rep in 1 2; do
  run "nanoda-positive-$rep" "$N" "$OUT/candidate.json"
  run "conleche-positive-$rep" "$B/con-leche" --jobs=1 "$E"
  run "lean-positive-$rep" "$B/leanchecker" --from-export "$E"
done
run nanoda-negative "$N" "$OUT/illtyped.json"
run conleche-negative "$B/con-leche" --jobs=1 "$OUT/illtyped.export"
run lean-negative "$B/leanchecker" --from-export "$OUT/illtyped.export"
# Fail closed: no proof verdict from a resource error, no zero-exit-only success.
python3 - "$OUT" <<'PY'
import json, pathlib,re,sys
p=pathlib.Path(sys.argv[1]); rows=[]
positive={"nanoda":r"Checked [0-9]+ declarations with no (?:typechecker )?errors","conleche":r"con-leche: accepted [0-9]+ declarations \(--verified\)","lean":r"Lean default kernel accepts the solution"}
for tool,pattern in positive.items():
    for suffix in ("positive-1","positive-2","negative"):
        n=tool+"-"+suffix
        d=json.loads((p/(n+".json")).read_text()); log=(p/(n+".stdout")).read_text(errors="replace")+(p/(n+".stderr")).read_text(errors="replace")
        resource=bool(d["timed_out"] or d["error"] or re.search(r"out of memory|bad_alloc|allocation.*failed|stack overflow|failed to create thread|permission denied",log,re.I))
        if suffix=="negative":
            ok=not resource and d["exit_code"] not in (None,0) and bool(re.search(r"type mismatch|type error|type checking|typecheck|type inference|def_eq|not definitionally equal|invalid proof|invalid declaration|theorem.*type",log,re.I))
        else:
            ok=not resource and d["exit_code"]==0 and bool(re.search(pattern,log))
        rows.append(dict(case=n,passed=ok,exit=d["exit_code"],seconds=d["wall_seconds"],maxrss_kib=d["maxrss_kb"]))
(p/"gate-results.json").write_text(json.dumps(rows,indent=2))
print(json.dumps(rows,indent=2))
sys.exit(0 if all(r["passed"] for r in rows) else 2)
PY
