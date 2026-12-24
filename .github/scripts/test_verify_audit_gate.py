#!/usr/bin/env python3
"""Simulated evidence tests for verify-audit-gate.py (six scenarios).

Covers: correct theorem accepted; different theorem, missing detailed evidence,
duplicate detailed results, failed detailed result, and checker error rejected.
"""
from __future__ import annotations

import io
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_audit_gate as gate  # noqa: E402

DECL = "results_eliahou_theorem_1_1"
MODULE = "Results"
SHA = "a" * 64
ROWS = {
    1: "PASS", 2: "PASS", 3: "PARTIAL", 4: "PASS", 5: "PASS", 6: "PASS",
    7: "NEEDS HUMAN", 8: "PASS", 9: "UNRESOLVED", 10: "PASS",
}


def make_evidence(root: Path, decl: str = DECL) -> Path:
    out = root / "fcve-out"
    out.mkdir(parents=True)
    (out / "AUDIT.md").write_text(
        "# Proof audit: eliahou\n\n## Verdict: PROVISIONAL (test)\n\n"
        "| | |\n|---|---|\n"
        f"| Module / declarations | `{MODULE}` / {decl} |\n"
    )
    (out / "rows.tsv").write_text(
        "".join(f"{n}\t{st}\t{'detail' if n != 10 else 'PASS 1/1 with con-leche'}\n" for n, st in ROWS.items())
    )
    (out / "row10-tools.tsv").write_text(
        f"con-leche\t/usr/local/bin/con-leche\t{SHA}\tupstream checker code; v4.28 pin data added\n"
    )
    log = (
        "con-leche: stats: phases: parse 16.5s (index 0.0s), check 7.7s\n"
        "con-leche: accepted 16313 declarations (--verified)\n"
    )
    (out / "independent-check-con-leche.log").write_text(log)
    (out / "independent-check.log").write_text(log)
    (out / "row10-results.tsv").write_text(
        "decl\tstatus\tchecker\tseconds\tbinary_sha256\tverdict\n"
        f"{decl}\tPASS\tcon-leche\t25\t{SHA}\tcon-leche: accepted 16313 declarations (--verified)\n"
    )
    return out


def run(out: Path, decls: list[str]) -> tuple[int, str]:
    buf_out, buf_err = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            gate.verify(out, MODULE, decls)
        return 0, buf_err.getvalue()
    except gate.GateError as e:
        return 1, str(e)


def check(name: str, want_ok: bool, out: Path, decls: list[str] | None = None) -> bool:
    rc, err = run(out, decls or [DECL])
    ok = (rc == 0) == want_ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {'accepted' if rc == 0 else 'rejected'} ({err or 'no error'})")
    return ok


def main() -> int:
    ok = True
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # 1. correct theorem
        ok &= check("correct theorem", True, make_evidence(root / "1"))
        # 2. different theorem: summary is fine but details and request differ
        e2 = make_evidence(root / "2")
        (e2 / "row10-results.tsv").write_text(
            "decl\tstatus\tchecker\tseconds\tbinary_sha256\tverdict\n"
            f"results_other_theorem\tPASS\tcon-leche\t25\t{SHA}\tcon-leche: accepted 16313 declarations (--verified)\n"
        )
        ok &= check("different theorem in details", False, e2)
        e2b = make_evidence(root / "2b")
        ok &= check("different theorem requested", False, e2b, ["results_other_theorem"])
        # 3. missing detailed evidence
        e3 = make_evidence(root / "3")
        (e3 / "row10-results.tsv").unlink()
        ok &= check("missing detailed evidence", False, e3)
        # 4. duplicate detailed results
        e4 = make_evidence(root / "4")
        line = (e4 / "row10-results.tsv").read_text().splitlines()[1]
        (e4 / "row10-results.tsv").write_text(
            "decl\tstatus\tchecker\tseconds\tbinary_sha256\tverdict\n" + line + "\n" + line + "\n"
        )
        ok &= check("duplicate detailed results", False, e4)
        # 5. failed detailed result
        e5 = make_evidence(root / "5")
        (e5 / "row10-results.tsv").write_text(
            "decl\tstatus\tchecker\tseconds\tbinary_sha256\tverdict\n"
            f"{DECL}\tFAIL\tcon-leche\t25\t{SHA}\trejected\n"
        )
        ok &= check("failed detailed result", False, e5)
        # 6. checker error
        e6 = make_evidence(root / "6")
        (e6 / "independent-check-con-leche.log").write_text(
            "con-leche: not implemented yet: unsupported Nat.div/mod spelling\n"
        )
        (e6 / "independent-check.log").write_text(
            "con-leche: not implemented yet: unsupported Nat.div/mod spelling\n"
        )
        ok &= check("checker error in log", False, e6)
        e6b = make_evidence(root / "6b")
        (e6b / "row10-results.tsv").write_text(
            "decl\tstatus\tchecker\tseconds\tbinary_sha256\tverdict\n"
            f"{DECL}\tTOOL_ERROR\tcon-leche\t25\t{SHA}\texit=2 no accepted verdict\n"
        )
        ok &= check("checker error in detailed result", False, e6b)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
