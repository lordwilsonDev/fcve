"""Check actual FCVE issue 85 telemetry and exercise 23 evidence mutations."""
import pathlib,sys,json,re,os
P=pathlib.Path
N="candidate-nanoda";L="candidate-lean";C="candidate-conleche";T=N+"-256"
markers={N:"Checked 11767 declarations with no errors",C:"con-leche: accepted 10875 declarations (--verified)",L:"Lean default kernel accepts the solution"}
markers[T]=markers[N]
def audit(records):
    if set(records)!=set(markers):return "missing or extra case"
    for n,(rc,s) in records.items():
        cap=268435456 if n==T else 536870912
        if rc!="0":return "nonzero exit"
        lines=[x.strip() for x in s.splitlines()]
        for prefix,expected in [("verified_cgroup=",f"verified_cgroup=/sys/fs/cgroup/system.slice/fcve-{n}.service"),("memory.max=",f"memory.max={cap} memory.swap.max=0 virtual_limit=unlimited"),("Finished with result:","Finished with result: success"),("Exit status:","Exit status: 0")]:
            if [x for x in lines if x.startswith(prefix)]!=[expected]:return n+" "+prefix
        verdict=[x for x in lines if x.startswith(("Checked ","con-leche: accepted","Lean default kernel accepts"))]
        if verdict!=[markers[n]]:return n+" verdict"
        if re.search(r"oom-kill|failed to create thread|type mismatch|bad_alloc|fuel exhausted|timed out|stack overflow|panic|out of memory|invalid proof",s,re.I):return n+" conflicting diagnostic"
        for prefix in ("Maximum resident set size (kbytes):","direct_cgroup_memory_peak="):
            vals=[x[len(prefix):].strip() for x in lines if x.startswith(prefix)]
            if len(vals)!=1 or not vals[0].isdigit() or int(vals[0])<=0:return n+" invalid measurement"
            if prefix.startswith("direct") and int(vals[0])>cap:return n+" over cap, investigate"
    return "accepted"
def mutations(d):
    yield "empty",{}
    for n in d:yield "omit "+n,{k:v for k,v in d.items() if k!=n}
    yield "failed stretch",dict(d,**{T:("1",d[T][1])})
    yield "swapped logs",{**d,N:d[T],T:d[N]}
    yield "extra case",{**d,N+"-extra":d[N]}
    for key,a,b in [("zero count","11767","0"),("subset","11767","11766"),("duplicate success",markers[N],markers[N]+"\n"+markers[N]),("negated success",markers[N],"Never "+markers[N]),("late OOM","result: success","result: oom-kill"),("stale unit","verified_cgroup=","stale="),("missing RSS","Maximum resident","missing resident"),("missing peak","direct_cgroup_memory_peak=","missing="),("timeout",markers[N],markers[N]+"\ntimed out"),("wrong swap","swap.max=0","swap.max=1"),("wrong cap","536870912","1073741824"),("wrong process exit","Exit status: 0","Exit status: 1"),("conflicting cap","virtual_limit=unlimited","virtual_limit=unlimited\nmemory.max=1"),("missing verdict",markers[N],""),("starter failure",markers[N],markers[N]+"\nfailed to create thread")]:
        rc,s=d[N]
        if a not in s:raise ValueError(key)
        yield key,{**d,N:(rc,s.replace(a,b))}
p=P(sys.argv[1])
data={f.stem:(f.read_text().strip(),f.with_suffix(".log").read_text()) for f in p.glob("*.exit")}
baseline=audit(data)
print("Baseline",baseline)
if baseline!="accepted":sys.exit(1)
rows=[]
for name,case in mutations(data):
    verdict=audit(case)
    rows.append(dict(observed_state=os.environ.get("GITHUB_RUN_ID","local"),action_taken=name,authority_chain="isolated test copy",failure_delta=dict(expected="hold",observed=verdict)))
    print(name,verdict)
(p/"failure-traces.json").write_text(json.dumps(rows,indent=2))
if len(rows)!=23 or any(r["failure_delta"]["observed"]=="accepted" for r in rows):sys.exit(1)
(p/"results.json").write_text(json.dumps({k:{"accepted":True,"exit":v[0],"rss_kib":int(re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)",v[1])[1])} for k,v in data.items()},indent=2))
print("PASS 4 genuine cases and 23 rejected mutations")
