#!/usr/bin/env python3
"""Hash every constant reachable from the target statement type in two exports.

This reads Lean 4 export v3.1.0 JSON-lines files directly.  It builds a compact
expression DAG, computes canonical hashes for declarations, starts from the
target theorem's type expression, and walks the transitive constant graph:
type/value bodies of definitions, the full inductive block for inductive
constants, and quotient declarations.  The target proof value is excluded, so
a proof-only source change can still have an equal referenced closure.

The comparison fails closed on missing declarations, missing constants, hash
differences, or an unreferenced new declaration leaking into the closure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from array import array
from collections import deque


K_SORT, K_CONST, K_APP, K_LAM, K_FORALL, K_LET, K_PROJ, K_MDATA, K_BVAR, K_NAT, K_STR = range(1, 12)


def digest_bytes(value) -> bytes:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).digest()


def digest_hex(value) -> str:
    return digest_bytes(value).hex()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class Export:
    def __init__(self, path: pathlib.Path, target: str):
        self.path = path
        self.target = target
        self.names = {0: ()}
        self.name_strings = {0: ""}
        self.levels = {0: digest_bytes(["zero"])}
        self.kind = bytearray()
        self.a1 = array("i")
        self.a2 = array("i")
        self.a3 = array("i")
        self.edig = bytearray()
        self.decls = {}
        self.target_type_root = None
        self.target_statement_hash = None
        self.declaration_count = 0
        self.parse()

    def nstr(self, nid: int) -> str:
        s = self.name_strings.get(nid)
        if s is not None:
            return s
        parts = self.names[nid]
        s = ".".join(str(x[1]) for x in parts)
        self.name_strings[nid] = s
        return s

    def ehex(self, eid: int) -> str:
        off = eid * 32
        return self.edig[off:off + 32].hex()

    def lhex(self, lid: int) -> str:
        return self.levels[lid].hex()

    def parse(self):
        with self.path.open("rb") as f:
            for lineno, raw in enumerate(f, 1):
                if not raw.endswith(b"\n"):
                    raise ValueError(f"truncated export line {lineno}")
                line = json.loads(raw)
                if "in" in line:
                    k = "str" if "str" in line else "num"
                    v = line[k]
                    self.names[line["in"]] = self.names[v["pre"]] + ((k, v["str"] if k == "str" else v["i"]),)
                elif "il" in line:
                    k = next(k for k in line if k != "il")
                    v = line[k]
                    if k == "param":
                        v = self.names[v]
                    elif k == "succ":
                        v = self.lhex(v)
                    elif k in ("max", "imax"):
                        v = [self.lhex(i) for i in v]
                    else:
                        raise ValueError(f"unknown level kind {k}")
                    self.levels[line["il"]] = digest_bytes([k, v])
                elif "ie" in line:
                    self.parse_expr(line)
                else:
                    self.parse_decl(line, lineno)
        if self.target_type_root is None:
            raise ValueError(f"target theorem not found: {self.target}")

    def parse_expr(self, line: dict):
        eid = line["ie"]
        if eid != len(self.kind):
            raise ValueError(f"non-sequential expression id {eid}, expected {len(self.kind)}")
        k = next(k for k in line if k != "ie")
        v = line[k]
        c1 = c2 = c3 = 0
        if k == "sort":
            v = self.lhex(v)
            code = K_SORT
        elif k == "const":
            nm = v["name"]
            c1 = nm
            v = [self.names[nm], [self.lhex(i) for i in v["us"]]]
            code = K_CONST
        elif k == "app":
            fn, arg = v["fn"], v["arg"]
            c1, c2 = fn, arg
            v = [self.ehex(fn), self.ehex(arg)]
            code = K_APP
        elif k in ("lam", "forallE"):
            ty, body = v["type"], v["body"]
            c1, c2 = ty, body
            v = [self.ehex(ty), self.ehex(body), v["binderInfo"]]
            code = K_LAM if k == "lam" else K_FORALL
        elif k == "letE":
            ty, val, body = v["type"], v["value"], v["body"]
            c1, c2, c3 = ty, val, body
            v = [self.ehex(ty), self.ehex(val), self.ehex(body), v["nondep"]]
            code = K_LET
        elif k == "proj":
            st, tn = v["struct"], v["typeName"]
            c1, c2 = st, tn
            v = [self.names[tn], v["idx"], self.ehex(st)]
            code = K_PROJ
        elif k == "mdata":
            ex = v["expr"]
            c1 = ex
            v = self.ehex(ex)
            code = K_MDATA
        elif k == "bvar":
            code = K_BVAR
        elif k == "natVal":
            code = K_NAT
        elif k == "strVal":
            code = K_STR
        else:
            raise ValueError(f"unknown expression kind {k} at line {eid}")
        self.kind.append(code)
        self.a1.append(c1)
        self.a2.append(c2)
        self.a3.append(c3)
        self.edig.extend(digest_bytes([k, v]))

    def norm_item(self, item: dict, name_keys=(), name_list_keys=(), expr_keys=()) -> dict:
        out = {}
        for key, val in item.items():
            if key in expr_keys:
                out[key] = self.ehex(val)
            elif key in name_keys:
                out[key] = self.nstr(val)
            elif key in name_list_keys:
                out[key] = [self.nstr(x) for x in val]
            elif key == "rules":
                out[key] = [
                    {"ctor": self.nstr(r["ctor"]), "nfields": r["nfields"], "rhs": self.ehex(r["rhs"])}
                    for r in val
                ]
            else:
                out[key] = val
        return out

    def parse_decl(self, line: dict, lineno: int):
        if "meta" in line:
            return
        qkind = next((k for k in ("thm", "axiom", "def", "opaque", "inductive", "quot") if k in line), None)
        if qkind is None:
            return
        v = line[qkind]
        self.declaration_count += 1
        if qkind == "inductive":
            types = [self.norm_item(x, ("name",), ("all", "ctors", "levelParams"), ("type",)) for x in v["types"]]
            ctors = [self.norm_item(x, ("name", "induct"), ("levelParams",), ("type",)) for x in v["ctors"]]
            recs = [self.norm_item(x, ("name",), ("all", "levelParams"), ("type",)) for x in v["recs"]]
            obj = {"kind": "inductive", "types": types, "ctors": ctors, "recs": recs}
            gh = digest_hex(obj)
            roots = []
            members = []
            for x in v["types"]:
                roots.append(x["type"])
                members.append(self.nstr(x["name"]))
            for x in v["ctors"]:
                roots.append(x["type"])
                members.append(self.nstr(x["name"]))
            for x in v["recs"]:
                roots.append(x["type"])
                members.append(self.nstr(x["name"]))
                for r in x["rules"]:
                    roots.append(r["rhs"])
            for name in members:
                self.decls[name] = {"hash": gh, "roots": roots, "group_members": members, "kind": "inductive"}
            return
        name = self.nstr(v["name"])
        level_params = [self.nstr(i) for i in v["levelParams"]]
        roots = []
        if qkind == "quot":
            obj = {"kind": "quot", "name": name, "levelParams": level_params}
            for key, val in v.items():
                if key == "name" or key == "levelParams":
                    continue
                obj["quot_kind" if key == "kind" else key] = self.ehex(val) if key == "type" else val
            roots = [v["type"]]
            h = digest_hex(obj)
        else:
            ty = self.ehex(v["type"])
            roots = [v["type"]]
            obj = {
                "kind": qkind,
                "name": name,
                "levelParams": level_params,
                "type": ty,
            }
            if "all" in v:
                obj["all"] = [self.nstr(i) for i in v["all"]]
            for key, val in v.items():
                if key in ("name", "levelParams", "type", "value", "all"):
                    continue
                if key == "hints":
                    obj[key] = val
                elif key == "isUnsafe":
                    obj[key] = val
                elif key == "safety":
                    obj[key] = val
                else:
                    obj[key] = self.ehex(val) if key in ("value",) else val
            if qkind == "thm" and name == self.target:
                obj["value"] = "<excluded_target_proof>"
                self.target_type_root = v["type"]
                self.target_statement_hash = digest_hex([ty, [self.names[i] for i in v["levelParams"]]])
                roots = [v["type"]]
            elif "value" in v:
                obj["value"] = self.ehex(v["value"])
                roots.append(v["value"])
            h = digest_hex(obj)
        self.decls[name] = {"hash": h, "roots": roots, "kind": qkind}

    def closure(self) -> dict:
        visited = bytearray(len(self.kind))
        queue = deque()
        closure = set()
        hash_by_name = {}

        def scan(roots, out_names):
            stack = list(roots)
            while stack:
                eid = stack.pop()
                if visited[eid]:
                    continue
                visited[eid] = 1
                code = self.kind[eid]
                if code == K_CONST:
                    out_names.add(self.nstr(self.a1[eid]))
                elif code in (K_APP, K_LAM, K_FORALL):
                    stack.append(self.a1[eid])
                    stack.append(self.a2[eid])
                elif code == K_LET:
                    stack.append(self.a1[eid])
                    stack.append(self.a2[eid])
                    stack.append(self.a3[eid])
                elif code == K_PROJ:
                    stack.append(self.a1[eid])
                    out_names.add(self.nstr(self.a2[eid]))
                elif code == K_MDATA:
                    stack.append(self.a1[eid])

        new_names = set()
        scan([self.target_type_root], new_names)
        queue.extend(sorted(new_names))
        while queue:
            name = queue.popleft()
            if name in closure:
                continue
            closure.add(name)
            decl = self.decls.get(name)
            if decl is None:
                hash_by_name[name] = None
                continue
            hash_by_name[name] = decl["hash"]
            for member in decl.get("group_members", []):
                if member not in closure:
                    queue.append(member)
            out = set()
            scan(decl["roots"], out)
            for n in out:
                if n not in closure:
                    queue.append(n)

        ordered = {name: hash_by_name[name] for name in sorted(closure)}
        unresolved = sorted(name for name, h in ordered.items() if h is None)
        aggregate = digest_hex(ordered)
        return {
            "closure_count": len(ordered),
            "closure_aggregate_sha256": aggregate,
            "unresolved_constants": unresolved,
            "constants": ordered,
        }


def compare(orig_path: pathlib.Path, cand_path: pathlib.Path, target: str) -> dict:
    orig = Export(orig_path, target)
    cand = Export(cand_path, target)
    oc = orig.closure()
    cc = cand.closure()
    originals = oc["constants"]
    candidates = cc["constants"]
    original_only = sorted(set(originals) - set(candidates))
    candidate_only = sorted(set(candidates) - set(originals))
    different = [
        {"name": n, "original_hash": originals[n], "candidate_hash": candidates[n]}
        for n in sorted(set(originals) & set(candidates))
        if originals[n] != candidates[n]
    ]
    orig_decls = set(orig.decls)
    cand_decls = set(cand.decls)
    candidate_only_decls = sorted(cand_decls - orig_decls)
    original_only_decls = sorted(orig_decls - cand_decls)
    target_isolated = target not in originals and target not in candidates
    comparison = {
        "target_statement_hash_equal": orig.target_statement_hash == cand.target_statement_hash,
        "target_statement_hash_original": orig.target_statement_hash,
        "target_statement_hash_candidate": cand.target_statement_hash,
        "closure_equal": (
            orig.target_statement_hash == cand.target_statement_hash
            and originals == candidates
            and not original_only
            and not candidate_only
            and not different
            and not oc["unresolved_constants"]
            and not cc["unresolved_constants"]
            and target_isolated
        ),
        "original_only_constants": original_only,
        "candidate_only_constants": candidate_only,
        "different_constants": different,
        "unresolved_constants_original": oc["unresolved_constants"],
        "unresolved_constants_candidate": cc["unresolved_constants"],
        "target_constant_not_in_closure": target_isolated,
        "target_proof_value_excluded": True,
        "candidate_only_declarations": candidate_only_decls,
        "original_only_declarations": original_only_decls,
        "candidate_only_declarations_in_closure": sorted(set(candidate_only_decls) & set(candidates)),
        "original_only_declarations_in_closure": sorted(set(original_only_decls) & set(originals)),
    }
    return {
        "target": target,
        "method": "canonical SHA-256 over declaration kind, names, universe params, canonical type/value expression DAG; transitive closure from target type over const/proj references and declaration type/value bodies; full inductive blocks; target proof value excluded",
        "original": {
            "path": str(orig_path),
            "export_sha256": sha256_file(orig_path),
            "declaration_count": orig.declaration_count,
            "target_statement_hash": orig.target_statement_hash,
            **oc,
        },
        "candidate": {
            "path": str(cand_path),
            "export_sha256": sha256_file(cand_path),
            "declaration_count": cand.declaration_count,
            "target_statement_hash": cand.target_statement_hash,
            **cc,
        },
        "comparison": comparison,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--original", required=True, type=pathlib.Path)
    ap.add_argument("--candidate", required=True, type=pathlib.Path)
    ap.add_argument("--target", default="IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace")
    ap.add_argument("--out", required=True, type=pathlib.Path)
    a = ap.parse_args()
    result = compare(a.original, a.candidate, a.target)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=2))
    summary = {
        "original_sha256": result["original"]["export_sha256"],
        "candidate_sha256": result["candidate"]["export_sha256"],
        "original_declarations": result["original"]["declaration_count"],
        "candidate_declarations": result["candidate"]["declaration_count"],
        "original_closure_count": result["original"]["closure_count"],
        "candidate_closure_count": result["candidate"]["closure_count"],
        "original_aggregate": result["original"]["closure_aggregate_sha256"],
        "candidate_aggregate": result["candidate"]["closure_aggregate_sha256"],
        "comparison": result["comparison"],
    }
    print(json.dumps(summary, indent=2))
    return 0 if result["comparison"]["closure_equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
