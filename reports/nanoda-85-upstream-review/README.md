# Nanoda issue #85 upstream review package

Review status: **prepared, not submitted**.

No upstream submission, pull request, issue comment, maintainer review, or release approval exists for this package. This package does not claim upstream acceptance. The FCVE release gate stays locked.

## Purpose

This package gives maintainers the candidate proof change and the FCVE failure ledger for review of nanoda issue #85.

- Issue: https://github.com/ammkrn/nanoda_lib/issues/85
- Candidate source repository: https://github.com/platypii/integer-mult-bounds-lean
- Candidate gate target commit: `aaf10926643826a69f868f7e0694cc34cad25060`
- Integration workflow base commit: `47580a68e414bcbf06f2dbcd87d5ef4a99ee0618`
- FCVE candidate branch: `fcve/issue85-production-gate`
- FCVE evidence branch: `fcve/cloud-eliahou-check`

The candidate is a source-level change in one Lean file. It is not a Lean kernel patch and not a nanoda checker patch.

## Contents

| File | Purpose |
|---|---|
| `candidate-proof.patch` | Candidate source change for `IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean` |
| `failure-ledger.md` | Copy of the failure ledger `reports/nanoda-85-failure-ledger.md` |
| `evidence-report.md` | Copy of the evidence report `reports/nanoda-85-evidence.md` |
| `upstream-issue-draft.md` | Draft maintainer note; marked not posted |
| `status.json` | Machine-readable status record with no-submission and no-acceptance flags |
| `MANIFEST.sha256` | SHA-256 hashes for the package files |

Check the package hashes from this directory:

```bash
sha256sum -c MANIFEST.sha256
```

## Candidate change

The patch adds a private helper theorem `stage_source_trace_chunks` and replaces an inline `simp only [...]` step with `exact stage_source_trace_chunks ...`.

The helper abstracts list-block equality before the proof instantiates the concrete DAG. The target theorem statement is unchanged. Only `IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean` changes.

- Candidate patch SHA-256: `7c9166003172efb2f37a0528a3820ba09aaa6f4f85b71c4f1d0793bd1a73254d`
- Original source file SHA-256: `19368d255b5d4a426a343fc887e3ad904b42bc09dd2c2aa1d70e98cd2227968c`
- Candidate source file SHA-256: `a279d140b726226967bdea2ff9fd6a7d7e2a553fcbb20ca7ded9495e30821a7c`
- Original export SHA-256: `4dc994d756470a35990a15e37d63bc7775f77514fb630788ea36031b20f8383b` (146,791,237 bytes)
- Candidate export SHA-256: `d67218c425ea7b0ad8f3327bb0fb1970a0355deb32c7b661dc18b4ccba54719d` (146,792,344 bytes)
- Target statement type hash: `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715`
- Reachable constant closure: 11,702 constants per export; aggregate hash `046cb4bea8d562ba448dd45c51d49800f391dd2872650d8a1e618a456a98871d`

## Evidence summary

| Control | Observed result | Run |
|---|---|---|
| Candidate production gate | 12/12 positive runs accepted; 6/6 ill-typed controls rejected with type or equality diagnostics; target axioms `propext`, `Classical.choice`, `Quot.sound`; only `DataTraceB.lean` changed | 51355824489 |
| Structural statement identity and mutations | Statement hash equal for original and two builds; seven mutation controls rejected per architecture; ill-typed control preserves statement hash | 51457292329 |
| Hardened adversarial kernel controls | 18/18 controls pass on x86-64 and ARM64; 11/11 classifier regression tests pass; zero resource failures and zero fail-open passes | 51483428633 |
| Matched physical-memory and telemetry runs | Candidate accepted under verified 512 MiB physical caps; original nanoda and Lean OOM-killed and original con-leche limit-aborted; telemetry peak mismatch remains non-blocking AI-07 | 51457721056, 51458380780 |
| Pinned con-leche parity replay | One Lean v4.36.0 con-leche binary per architecture replayed both exports; candidate accepted 10,875 declarations on both; original exited 3 with fuel exhaustion recorded as a limit abort, not a proof verdict | 51489371668 |
| Reachable-constant closure comparison | 11,702 constants per export; zero missing, changed, or unresolved constants; helper excluded from closure; target proof value excluded | 51475816445; recorded in 51489811096 |
| Fail-closed axiom-inversion workflow | `release_ready=false`; status counts `PASS` 9, `FAIL` 2, `UNRESOLVED` 2, `TOOL_ERROR` 1, `NEEDS_HUMAN` 1 | 51489811096 |

## Open gaps and limits

The release gate is locked. The following remain open:

- `AI-02`: Lean v4.34.1 module replay stops on a missing `.ir` file. This is a tool error, not proof rejection.
- `AI-03`: the full issue #85 export (reported about 3.25 GB and 503,343 declarations) is not tested.
- `AI-04`: full target repository and downstream regression are not tested.
- `AI-15`: this package has no upstream submission, pull request, maintainer review, or approval.
- Non-blocking observed failures: `AI-07` telemetry peak disagreement and `AI-09` original con-leche fuel-exhaustion mode at 512 MiB.

No claim is made for general checker reliability or for an upstream kernel fix. Aborts, OOM-kills, timeouts, missing files, and green wrapper workflows are not proof acceptance or proof rejection.

## Review questions for maintainers

1. Does the candidate patch apply cleanly to the chosen upstream commit?
2. Does the target project build and pass its own test and audit commands after the patch?
3. Is the proof change acceptable as a source-level workaround for issue #85?
4. Which upstream tests or comparisons should run before any merge or decision?
5. Should the issue report remain open until `AI-02`, `AI-03`, and `AI-04` close?

## Human steps before AI-15 can close

1. A person submits this package to the maintainers with the draft note or a short message.
2. Maintainers review the patch and record a decision or review comment.
3. FCVE records the external link, review outcome, and any requested changes.
4. `AI-15` stays `NEEDS_HUMAN` until external review exists. Do not mark it `PASS` from package preparation alone.

## Current status record

`status.json` records:

- `status`: `prepared_not_submitted`
- `upstream_submission`: `false`
- `upstream_acceptance`: `false`
- `maintainer_review`: `false`
- `release_ready`: `false`

No upstream acceptance is claimed.
