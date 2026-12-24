#!/usr/bin/env python3
"""Strengthened acceptance gate for the FCVE Eliahou audit.

Checks the summary (AUDIT.md verdict + rows.tsv), as the earlier inline gate
did, AND the detailed row-10 evidence, so that a successful summary cannot be
paired with missing, duplicate, failed or different-theorem details.

Accepted (exit 0) only when all of these hold:
  * AUDIT.md has exactly one verdict line, PROVISIONAL, and its
    "Module / declarations" line names the requested module and declarations.
  * rows.tsv has exactly rows 1..10, no duplicates, no empty details, and the
    allowed status sets (rows 1,2,4,5,6,8,10 PASS; 3,8 PARTIAL also allowed;
    7 NEEDS HUMAN; 9 UNRESOLVED).
  * row10-tools.tsv exists: one tool row with a 64-hex sha256; no duplicate tools.
  * independent-check-con-leche.log exists, is byte-identical to
    independent-check.log, has exactly one terminal accepted line
    "con-leche: accepted N declarations (--verified)" with N > 0, and no
    decline / error / not-implemented lines.
  * row10-results.tsv exists with one row per requested declaration, the
    exact requested set, no duplicates, every status PASS, the same checker
    and sha256 as row10-tools.tsv, and a non-empty verdict.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ALLOWED_STATUS = {i: {"PASS"} for i in range(1, 11)}
for _i in (3, 8):
    ALLOWED_STATUS[_i].add("PARTIAL")
ALLOWED_STATUS[7] = {"NEEDS HUMAN"}
ALLOWED_STATUS[9] = {"UNRESOLVED"}

RESULTS_HEADER = ["decl", "status", "checker", "seconds", "binary_sha256", "verdict"]
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
ACCEPT_RE = re.compile(r"^(?:con-leche|con-ron): accepted (\d+) declarations \(--verified\)$")


class GateError(Exception):
    pass


def _read_text(path: Path, what: str) -> str:
    if not path.is_file():
        raise GateError(f"missing {what}: {path.name}")
    return path.read_text()


def _rows(out: Path) -> None:
    p = out / "rows.tsv"
    rows: dict[int, str] = {}
    for line in _read_text(p, "rows.tsv").splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            raise GateError(f"malformed rows.tsv line: {line!r}")
        n, status, detail = parts
        try:
            num = int(n)
        except ValueError:
            raise GateError(f"non-numeric row number: {n!r}")
        if num in rows:
            raise GateError(f"duplicate row {num} in rows.tsv")
        if not detail.strip():
            raise GateError(f"empty evidence in rows.tsv row {num}")
        rows[num] = status
    print(rows)
    if rows.keys() != ALLOWED_STATUS.keys() or any(rows[i] not in ALLOWED_STATUS[i] for i in ALLOWED_STATUS):
        raise GateError("Review required. Patched checker PARTIAL cannot count as independent PASS.")


def _report(out: Path, module: str, decls: list[str]) -> None:
    report = _read_text(out / "AUDIT.md", "AUDIT.md")
    verdicts = re.findall(r"^## Verdict: (.*)$", report, re.M)
    if len(verdicts) != 1 or verdicts[0].split()[:1] != ["PROVISIONAL"]:
        raise GateError(f"Unexpected verdict {verdicts}")
    m = re.search(r"^\| Module / declarations \| `([^`]+)` / (.+) \|$", report, re.M)
    if not m:
        raise GateError("AUDIT.md has no Module / declarations line")
    if m.group(1) != module:
        raise GateError(f"evidence is for module {m.group(1)!r}, requested {module!r}")
    reported = [d.strip().strip("'\"") for d in m.group(2).strip().strip("[]").split(",")]
    reported = [d for d in reported if d]
    if len(reported) != len(set(reported)) or set(reported) != set(decls):
        raise GateError(f"evidence declarations {reported} do not match requested {decls}")


def _tools(out: Path) -> tuple[str, str]:
    p = out / "row10-tools.tsv"
    lines = [l for l in _read_text(p, "row10-tools.tsv").splitlines() if l.strip()]
    if len(lines) != 1:
        raise GateError("row10-tools.tsv must have exactly one tool row")
    cols = lines[0].split("\t")
    if len(cols) < 3:
        raise GateError("row10-tools.tsv needs tool, path, sha256 columns")
    tool, path, sha = cols[0], cols[1], cols[2]
    if tool not in ("con-leche", "con-ron"):
        raise GateError(f"unexpected row-10 checker {tool!r}")
    if not path.strip():
        raise GateError("empty checker path in row10-tools.tsv")
    if not SHA_RE.match(sha):
        raise GateError(f"bad checker sha256 in row10-tools.tsv: {sha!r}")
    return tool, sha


def _checker_log(out: Path) -> None:
    log = _read_text(out / "independent-check-con-leche.log", "independent-check-con-leche.log")
    copy = _read_text(out / "independent-check.log", "independent-check.log")
    if log != copy:
        raise GateError("independent-check.log and independent-check-con-leche.log differ")
    lines = [l for l in log.splitlines() if l.strip()]
    if not lines:
        raise GateError("checker log is empty")
    accepted = [l for l in lines if ACCEPT_RE.match(l)]
    if len(accepted) != 1:
        raise GateError(f"checker log needs exactly one accepted line, found {len(accepted)}")
    if int(ACCEPT_RE.match(accepted[0]).group(1)) <= 0:
        raise GateError("checker accepted zero declarations")
    if lines[-1] != accepted[0]:
        raise GateError("checker accepted line is not the final line (possible error after it)")
    for l in lines:
        if l == accepted[0] or l.startswith(("con-leche: stats:", "con-ron: stats:")):
            continue
        raise GateError(f"checker error or decline in log: {l!r}")


def _results(out: Path, decls: list[str], tool: str, sha: str) -> None:
    p = out / "row10-results.tsv"
    lines = [l for l in _read_text(p, "row10-results.tsv").splitlines() if l.strip()]
    if not lines:
        raise GateError("row10-results.tsv is empty")
    header = lines[0].split("\t")
    if header != RESULTS_HEADER:
        raise GateError(f"unexpected row10-results.tsv header: {header}")
    seen: list[str] = []
    for line in lines[1:]:
        cols = line.split("\t")
        if len(cols) != len(RESULTS_HEADER):
            raise GateError(f"malformed row10-results.tsv line: {line!r}")
        d, status, checker, secs, rsha, verdict = cols
        if d in seen:
            raise GateError(f"duplicate detailed result for {d!r}")
        seen.append(d)
        if status != "PASS":
            raise GateError(f"detailed result for {d!r} is {status!r}, not PASS")
        if checker != tool:
            raise GateError(f"detailed result checker {checker!r} != row10-tools {tool!r}")
        if rsha != sha:
            raise GateError(f"detailed result sha256 {rsha!r} != row10-tools {sha!r}")
        if not verdict.strip():
            raise GateError(f"empty verdict for {d!r}")
    if len(seen) != len(decls) or set(seen) != set(decls):
        raise GateError(f"detailed results are for {seen}, requested {decls}")


def verify(out: Path, module: str, decls: list[str]) -> None:
    if len(set(decls)) != len(decls) or not decls:
        raise GateError("requested declarations must be non-empty and distinct")
    _report(out, module, decls)
    _rows(out)
    tool, sha = _tools(out)
    _checker_log(out)
    _results(out, decls, tool, sha)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--module", required=True)
    ap.add_argument("--decl", required=True, action="append")
    a = ap.parse_args(argv)
    try:
        verify(a.out, a.module, a.decl)
    except GateError as e:
        print(f"REJECTED: {e}", file=sys.stderr)
        return 1
    print("ACCEPTED: summary and detailed row-10 evidence match the requested declarations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
