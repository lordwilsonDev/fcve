from pathlib import Path
import hashlib
import difflib

path = Path("IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean")
source = path.read_text()
old = """      have hm := (dagB.mem_opsFirst planB ho).1
      simpa only [Bool.not_eq_true'] using (List.mem_filter.mp hm).2)"""
new = """      have hside := (List.mem_filter.mp ho).1
      exact dagB.sideB_isSrc op hside)"""
if source.count(old) != 1:
    raise SystemExit(f"opsFirst anchor count {source.count(old)}")
source = source.replace(old, new, 1)
old = """      have hm := (dagB.mem_opsRest planB ho).1
      simpa only [Bool.not_eq_true'] using (List.mem_filter.mp hm).2)"""
new = """      have hside := (List.mem_filter.mp ho).1
      exact dagB.sideB_isSrc op hside)"""
if source.count(old) != 1:
    raise SystemExit(f"opsRest anchor count {source.count(old)}")
source = source.replace(old, new, 1)
path.write_text(source)
Path("n85-source-before.sha256").write_text(hashlib.sha256((path.read_bytes()).__class__(b"")).hexdigest() + "\n")
print("candidate_source_sha256=" + hashlib.sha256(path.read_bytes()).hexdigest())
print("candidate_source_bytes=" + str(path.stat().st_size))
