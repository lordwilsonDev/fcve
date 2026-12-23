#!/usr/bin/env python3
"""Structural theorem identity and fail-closed real export mutation suite."""
import hashlib,json,pathlib,sys
orig,cand,other,out=map(pathlib.Path,sys.argv[1:]);out.mkdir(parents=True,exist_ok=True)
TARGET="IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace"
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def inspect(p,strict=True):
    names={0:()}; levels={0:digest(["zero"])}; expr={}; types=[]; final=None; count=0; axioms=set()
    with p.open("rb") as f:
        for raw in f:
            if not raw.endswith(b"\n"):raise ValueError("truncated line")
            d=json.loads(raw)
            final=d
            if "in" in d:
                k="str" if "str" in d else "num"; v=d[k]
                names[d["in"]]=names[v["pre"]]+((k,v["str"] if k=="str" else v["i"]),)
            elif "il" in d:
                k=next(k for k in d if k!="il");v=d[k]
                if k=="succ":v=levels[v]
                elif k in ("max","imax"):v=[levels[i] for i in v]
                elif k=="param":v=names[v]
                else:raise ValueError("unknown level "+k)
                levels[d["il"]]=digest([k,v])
            elif "ie" in d:
                k=next(k for k in d if k!="ie");v=d[k]
                if k=="sort":v=levels[v]
                elif k=="const":v=[names[v["name"]],[levels[i] for i in v["us"]]]
                elif k=="app":v=[expr[v["fn"]],expr[v["arg"]]]
                elif k in ("lam","forallE"):v=[expr[v["type"]],expr[v["body"]],v["binderInfo"]]
                elif k=="letE":v=[expr[v["type"]],expr[v["value"]],expr[v["body"]],v["nondep"]]
                elif k=="proj":v=[names[v["typeName"]],v["idx"],expr[v["struct"]]]
                elif k=="mdata":v=expr[v["expr"]]
                elif k not in ("bvar","natVal","strVal"):raise ValueError("unknown expr "+k)
                expr[d["ie"]]=digest([k,v])
            elif "thm" in d or "axiom" in d or "def" in d or "opaque" in d:
                k=next(k for k in ("thm","axiom","def","opaque") if k in d);v=d[k]
                name=".".join(str(x[1]) for x in names[v["name"]])
                if k=="axiom":axioms.add(name)
                if name==TARGET:
                    count+=1
                    if k!="thm":raise ValueError("target not theorem")
                    types.append(digest([expr[v["type"]],[names[i] for i in v["levelParams"]]]))
    if count!=1 or not final or "thm" not in final or ".".join(str(x[1]) for x in names[final["thm"]["name"]])!=TARGET:raise ValueError("target missing, duplicate or not final")
    if strict and axioms-{"propext","Classical.choice","Quot.sound"}:raise ValueError("unapproved axioms "+str(axioms))
    return types[0],final
results=[]
def row(test,passed,detail):
    results.append(dict(test=test,passed=passed,detail=detail));print(json.dumps(results[-1]),flush=True)
h0=sha(orig);assert h0=="4dc994d756470a35990a15e37d63bc7775f77514fb630788ea36031b20f8383b",h0
a,_=inspect(orig);b,last=inspect(cand);c,_=inspect(other)
row("structural target type identity across original and two builds",a==b==c,dict(original=a,candidate=b,other=c))
row("export bytes comparison (informational)",True,dict(candidate=sha(cand),other=sha(other),identical=sha(cand)==sha(other)))
# Create actual mutated export files; preserve every preceding byte.
with cand.open("rb") as f, (out/"missing.export").open("wb") as w:
    prev=f.readline()
    for line in f:w.write(prev);prev=line
def writecase(name,records):
    p=out/(name+".export")
    with (out/"missing.export").open("rb") as f,p.open("wb") as w:
        import shutil;shutil.copyfileobj(f,w)
        for r in records:w.write(r if isinstance(r,bytes) else json.dumps(r,separators=(",",":")).encode()+b"\n")
    return p
def changed(**kw):return {"thm":dict(last["thm"],**kw)}
cases={"missing":out/"missing.export","duplicate":writecase("duplicate",[last,last]),"truncated":writecase("truncated",[b'{"thm":']),"wrong-name":writecase("wrong-name",[changed(name=0)]),"numeric-index":writecase("numeric-index",[changed(type=999999999)]),"wrong-statement":writecase("wrong-statement",[changed(type=last["thm"]["value"])]),"target-as-axiom":writecase("target-as-axiom",[{"axiom":{k:v for k,v in last["thm"].items() if k in ("name","type","levelParams")}|{"isUnsafe":False}}])}
for name,p in cases.items():
    try:
        h,_=inspect(p)
        reject=h!=a
        reason="changed theorem type" if reject else "accepted"
    except (ValueError,KeyError,TypeError,IndexError) as e:reject=True;reason=str(e)
    row("reject export "+name,reject,reason)
# Proof-value substitution doesn't change theorem identity; it must be rejected by kernels.
writecase("illtyped",[changed(value=last["thm"]["type"])])
h,_=inspect(out/"illtyped.export")
row("illtyped control preserves statement",h==a,h)
(out/"structure-results.json").write_text(json.dumps(results,indent=2))
if not all(r["passed"] for r in results):sys.exit(1)
