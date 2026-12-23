# Nanoda issue #85 — failure ledger and axiom-inversion register

Date: 2026-12-23.
Status: **release gate closed**. The candidate passes bounded controls, but unresolved blockers remain.

This ledger applies the `paranoid-failure-engineer` skill to issue #85.
It records every observed failure, separates failure classes, and gives one discriminating check for each unresolved gap.

## Reading rules

- An abort, OOM-kill, timeout, fuel exhaustion, thread-start error, missing artifact, or non-zero exit is **not** proof rejection and **not** proof acceptance.
- A green workflow run is only evidence collection. It is not proof acceptance.
- Only an explicit acceptance line, exit 0, exact target identity, no resource or tool error, and listed scope count as a bounded acceptance.
- `RESOURCE_OR_LIMIT_ABORT` means the checker did not finish its proof check.
- `TOOL_ERROR` means the harness or tool could not perform the check.
- `UNRESOLVED` means no discriminating test has been run yet.
- `NEEDS_HUMAN` means human review or upstream action is required.
- `NEEDS_RUN` means required evidence is missing from the evidence set.

## Failure records

| ID | Failure observed | Evidence | Classification | What it does not prove | Failure to skill rule |
|---|---|---|---|---|---|
| F-01 | Original export storage blow-up: nanoda issue ABORT 144.29 s / 6,337,476 KiB / signal 6 / allocation failed; con-leche ABORT 91.76 s / 4,914,100 KiB; Lean v4.36 standalone ABORT 121.17 s / 6,026,064 KiB / `std::bad_alloc`; physical cgroup runs OOM-killed at 8 GiB and 12 GiB. | Runs 51263139679, 51337702122, 51348234241; dependency-only controls accept in 4.6–8.8 s and under 346 MB. | `BLOCKED_RESOURCE` | Does not prove the theorem is false. Does not prove the theorem is true. | Never use a crash, OOM, or green wrapper as a proof verdict. Keep a bounded dependency-only control beside every full run. |
| F-02 | First correction attempt (`List.mem_filter.mp` replaced by `Dag.sideB_isSrc`) still aborts: nanoda 146.48 s / 6,337,720 KiB; con-leche 93.15 s / 4,915,128 KiB. | Run 51271288151; corrected export SHA-256 `dab09c267e557ea8e4fc218cb830d794d21a970648f0d5ce9336ba79219818e2`. | `FAIL_CANDIDATE_RESOURCE` | Does not prove the replacement proof is invalid. It only fails the resource gate. | Retire a candidate when its positive control aborts. Record the hash and keep the failed export. |
| F-03 | Lean v4.34.1 module replay stops before checking: exit 1 in 3.096 s; stderr `failed to read file .../BData03.ir`; artifact verdict label says `REJECTED_OR_ERROR`. | Run 51276246313; Lean toolchain `v4.34.1`; direct export replay uses Lean v4.36.0 (`2b2ff088...`). | `TOOL_ERROR` | Does not prove proof rejection. Does not close the original-version replay gap. | Missing `.ir` is a tool error. Never copy an ambiguous `REJECTED_OR_ERROR` label into a proof conclusion. |
| F-04 | Adversarial kernel controls fail under a stricter address-space cap: in each of four architecture/suite artifacts, 8 of 18 cases fail and 12 of 18 have `resource_failure=true`; con-leche and Lean exit 134 with `failed to create thread`; 8 stderr files show the thread error. | Runs 51457292329 and 51458134387; Ubuntu 24.04 x86-64 and ARM64; `kernel-results.json`; both matrix jobs red. | `TOOL_ERROR` | Does not prove invalid proofs are accepted. Does not prove the candidate proof is rejected. | Separate thread-start failure from proof checking. Run a thread-creation smoke control before a bounded kernel test; report `failed to create thread` as environment failure. |
| F-05 | Stack-replay classifier is fail-open for some negative cases: `conleche-missing`, `conleche-target-as-axiom`, `lean-missing`, and `lean-target-as-axiom` have `passed=true` while `resource_failure=true` in every suite. | Runs 51457292329 and 51458134387; `kernel-results.json`; workflow logic sets `ok=True` for missing and target-as-axiom without testing `resource_failure`. | `HARNESS_BUG` | Does not create proof acceptance. It does hide resource failure behind a pass label. | Any resource failure forces `passed=false`, including negative controls. A negative control must fail with a diagnostic, not a thread error. |
| F-06 | Telemetry fields disagree: direct cgroup `memory.peak` is lower than GNU time Max RSS for Lean by about 98–100 MiB (x86: 253,730,816 bytes vs 343,812 KiB; ARM64: 256,380,928 vs 348,360 KiB), and systemd `Memory peak` displays only 1.1–1.6 MiB. Nanoda direct peak is also slightly below Max RSS; con-leche direct peak is above Max RSS. | Run 51458380780 logs for both architectures and four candidate cases. | `UNRESOLVED_TELEMETRY` (non-blocking measurement gap) | Does not invalidate explicit acceptance lines, verified `memory.max`, verified swap 0, or Max RSS below cap. Does not provide an exact independent peak measurement. | Do not use the low display or mismatching direct peak as exact peak evidence. Require a measurement method where peak is at least Max RSS and at most the cap. |
| F-07 | Original con-leche at the 512 MiB physical cap exits 3 with `fuel exhausted: whnf loop` at the target, fold position 10904; original nanoda and Lean are OOM-killed. | Run 51457721056, both x86-64 and ARM64, `original-conleche.log`, `original-nanoda.log`, `original-lean.log`. | `LIMIT_ABORT_NOT_REJECTION` | Does not prove proof rejection. Does not prove all baseline failures are OOM-kills. | Classify fuel exhaustion as a checker limit abort. Do not combine it with OOM-kill counts. |
| F-08 | Historical baseline con-leche version differs from the candidate gate: baseline commit `2605918...`, binary SHA-256 `8fa862...`; candidate gate uses bundled Lean v4.36.0 con-leche, SHA-256 `a6380d...`. | Runs 51263139679 and 51355824489; `tools-meta.txt` and `checker-hashes.txt`. Matched physical run 51457721056 uses one binary set per architecture for both original and candidate. | `VERSION_MISMATCH` | Does not prove candidate acceptance came from a different proof. Does not erase the historical cross-version baseline table. | Pin and hash one checker binary/version before any before/after comparison. Label matched runs and historical baseline tables separately. |
| F-09 | Full issue #85 export is not tested: baseline export is 146,791,237 bytes / 10,878 declaration records; candidate export is 146,792,344 bytes / SHA-256 `d67218c4...`; the full issue export is reported about 3.25 GB / 503,343 declarations and is not in the evidence set. | Run 51263139679 `tools-meta.txt`; run 51355824489 `candidate.export` and `input-hashes.txt`; issue #85. | `SCOPE_GAP_UNRESOLVED` | Does not close full-export acceptance. Does not prove failure outside the isolated closure. | Name the exact export hash, size, declaration count, and tested closure in every verdict. A subset acceptance never implies whole-export acceptance. |
| F-10 | Full target repository and downstream regression are not tested: candidate gate rebuilt only the 124-module local closure (2,451 jobs, 124 `Built` lines) and changed only `DataTraceB.lean`. | Run 51355824489 `build.log` and `candidate.diff`. | `SCOPE_GAP_UNRESOLVED` | Does not close whole-repository acceptance. Does not prove dependent modules fail. | Keep closure build and whole-repository regression as different gates. Run the full repository and downstream tests before release. |
| F-11 | Transitive referenced definition equivalence is not checked: statement type hash `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715` agrees across original and two corrected exports on both architectures, and seven mutation controls are rejected per architecture. | Run 51457292329 `structure-results.json` and `structure.log` on x86-64 and ARM64. | `UNRESOLVED_SCOPE` | Does not prove every constant reachable from the theorem type has the same definition body in both exports. | Compare canonical declaration types and values for the full transitive closure of the target type, not only the statement hash. |
| F-12 | No upstream patch, maintainer review, or release approval exists. | Report `reports/nanoda-85-evidence.md`; candidate remains on branch `fcve/issue85-production-gate`. | `NEEDS_HUMAN` | Does not make the source workaround an upstream fix or a kernel patch. | Keep upstream submission and maintainer review as explicit human gates. |

## Bounded controls that pass (not release proof)

| Control | Observed result | Evidence |
|---|---|---|
| Candidate production gate on Ubuntu 22.04 and 24.04 | 12/12 positive runs accepted; 6/6 ill-typed controls rejected with type/equality diagnostics; no timeout or resource error. | Run 51355824489 |
| Exact target axioms and source diff | Target depends only on `propext`, `Classical.choice`, `Quot.sound`; candidate changes only `IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean`. | Run 51355824489 `statement.log`, `candidate.diff` |
| Structural statement identity and mutation controls | Statement hash equal for original and two corrected builds; missing, duplicate, truncated, wrong-name, numeric-index, wrong-statement, target-as-axiom controls rejected on both architectures; ill-typed proof preserves statement hash. | Run 51457292329 on x86-64 and ARM64 |
| Native matched physical-memory candidate acceptance | 6/6 corrected runs accepted at 512 MiB MemoryMax; both corrected nanoda 256 MiB runs accepted; original nanoda and Lean OOM-killed; original con-leche limit-aborted. | Run 51457721056 on x86-64 and ARM64 |
| Verified cap telemetry candidate acceptance | 8/8 candidate runs accepted with verified `memory.max` 512 MiB or 256 MiB, `memory.swap.max=0`, and GNU Max RSS below cap (nanoda about 170 MB, con-leche about 242 MB, Lean about 344–348 MB). | Run 51458380780 on x86-64 and ARM64 |
| Dependency-only export control | Accepted in about 4.6–8.8 s under 8192 MiB address-space cap and under 8/12 GiB physical caps. | Runs 51265543072, 51337702122, 51348234241 |

## Tool and version matrix

| Checker | Original baseline evidence | Candidate gate / matched evidence | Match status |
|---|---|---|---|
| nanoda | Issue commit `8de7e0c4...`; binary SHA-256 `1c0f56...` | Candidate gate binary SHA-256 `1c0f56...`; matched physical run uses pinned binary per architecture | Match for x86 baseline/gate; ARM64 binary hash differs by architecture |
| Lean standalone | Direct export replay Lean v4.36.0 binary SHA-256 `2b2ff...` | Candidate gate same `2b2ff...`; matched physical run same per architecture | Match |
| con-leche | Source commit `2605918...`; binary SHA-256 `8fa862...` (Lean v4.37.0 toolchain per earlier record) | Candidate gate bundled v4.36.0 con-leche SHA-256 `a6380d...`; matched physical run uses same binary for original and candidate on each architecture | Historical baseline mismatch; matched physical run is same-binary per architecture |
| Lean module replay | Target toolchain Lean v4.34.1; missing `.ir` tool error | Direct standalone replay uses Lean v4.36.0 | Original-version module replay unresolved |

## Axiom-inversion register

For each gap: write the missing claim as an explicit assumption, invert it, run a discriminating check, and keep the gap visible when the check cannot pass. The executable checks are in `.github/scripts/issue85_axiom_inversions.py`.

| Check | Missing claim (assumption) | Inversion / falsifier | Discriminating check | Current observed result | Status | Release blocker | Next discriminating test |
|---|---|---|---|---|---|---|---|
| AI-01 | Baseline and candidate use the same checker binaries/versions. | Find a binary hash or commit mismatch. | Compare baseline `tools-meta.txt`, gate `checker-hashes.txt`, direct Lean replay `tool-hashes.txt`, and matched physical binary hashes. | nanoda and Lean hashes match; historical con-leche hashes differ (`8fa862...` vs `a6380d...`); matched physical run uses one binary per architecture for both inputs. | `FAIL` | Yes | Rebuild or replay both original and candidate with one pinned con-leche binary and compare hashes; relabel historical baseline table. |
| AI-02 | Lean v4.34.1 module replay checked the proof or rejected it. | Show missing `.ir` before proof checking and show standalone replay is Lean v4.36.0. | Read run 51276246313 stderr/verdict/meta and run 51337702122 version. | Missing `BData03.ir`; exit 1; verdict label `REJECTED_OR_ERROR`; direct replay is Lean v4.36.0. | `TOOL_ERROR` | Yes | Generate `.ir` artifacts and replay with Lean v4.34.1, or explicitly limit the claim to Lean v4.36.0 export replay. |
| AI-03 | Candidate was replayed against the full issue #85 export (~3.25 GB). | Show checked exports are isolated 124-module closure holds (~147 MB). | Check baseline `export_bytes`, candidate export size/hash, and gate manifest. | Baseline 146,791,237 bytes; candidate 146,792,344 bytes, hash `d67218c4...`; no full-export artifact. | `UNRESOLVED` | Yes | Obtain/rebuild full export; replay dependency-only and full with all three checkers and negative controls. |
| AI-04 | Candidate was tested against full target repository and downstream modules. | Show gate rebuilt only 124-module closure and only target file changed. | Count `Built` modules in gate log and inspect `candidate.diff`. | 124 built modules; 2,451 build jobs; only `DataTraceB.lean` changed; no downstream regression artifact. | `UNRESOLVED` | Yes | Run full target repository build and downstream tests on x86-64 and ARM64; record every failure and resource kill separately. |
| AI-05 | Equal statement syntax proves all referenced definitions have equal meaning. | Compare transitive constant bodies/types, not only statement hash. | Read both architecture `structure-results.json`, `candidate.diff`; record missing closure comparison. | Statement type hashes match (`d4aedcc...`); source diff only target file; transitive definition bodies not compared. | `UNRESOLVED` | Yes | Canonical-hash all constants reachable from target type (names, levels, types, values), excluding target proof value and new helper; compare original/candidate. |
| AI-06 | Adversarial kernel controls completed on both architectures. | Find resource failure, thread failure, or fail-open pass. | Parse `kernel-results.json` for runs 51457292329 and 51458134387 on both architectures. | Four artifacts: each 18 cases, 8 failed, 12 resource failures, 4 fail-open passes; 8 valid-case stderr files show `failed to create thread`. | `FAIL` | Yes | Remove/isolate `LEAN_STACK_SIZE_KB=65536`; fix classifier so any `resource_failure` gives `passed=false`; rerun all 18 controls per architecture; require verification before pass. |
| AI-07 | Direct cgroup `memory.peak` and systemd `Memory peak` are consistent peak measurements. | Compare them with GNU Max RSS and `memory.max`. | Parse all eight telemetry logs and compare peaks to Max RSS and cap. | Lean direct peak is 98–100 MiB below GNU Max RSS; systemd display is 1.1–1.6 MiB; nanoda direct peak slightly below RSS; con-leche direct peak above RSS. | `FAIL` (non-blocker) | No | Use a watcher/inside-cgroup measurement requiring peak >= Max RSS and <= cap; explain differences before using peak fields as evidence. |
| AI-08 | Candidate is accepted under verified physical caps on both architectures. | Check explicit accept line, verified cap/swap lines, GNU Max RSS below cap, no resource diagnostic. | Inspect all eight telemetry cases in run 51458380780. | `memory.max` verified; `memory.swap.max=0`; Max RSS below cap; all 8 candidate runs accepted; no resource failure. | `PASS` | No | Repeat on final release commit and second independent checker build if strict peak telemetry is required. |
| AI-09 | All original baseline checkers fail by OOM-kill under 512 MiB physical cap. | Find a different failure mode: con-leche exits 3 with `fuel exhausted` at low RSS. | Inspect original con-leche/nanoda/Lean logs on both architectures in run 51457721056. | Both architectures: con-leche exits 3 with `fuel exhausted: whnf loop`; original nanoda and Lean are OOM-killed. | `FAIL` (non-blocker) | No | Record con-leche as limit abort, not rejection/OOM; investigate fuel limit separately; do not merge with OOM counts. |
| AI-10 | Candidate gate positive and negative controls pass fail-closed. | Recheck raw exit codes, accept lines, rejection diagnostics, and resource absence for all 9 cases. | Parse `gate-results.json` and raw logs from run 51355824489. | 9/9 gate rows passed; 6 positive accept lines; 3 negative diagnostics; no resource failure. | `PASS` | No | Repeat on matching versions and fresh runners; keep as bounded control only. |
| AI-11 | Candidate uses allowed axioms and changes only target file. | Parse exact target axiom report and diff; extra axiom or changed file fails. | Inspect `statement.log` and `candidate.diff` in run 51355824489. | Axioms: `propext`, `Classical.choice`, `Quot.sound`; only `DataTraceB.lean` changed. | `PASS` | No | Re-run on final release commit and every architecture. |
| AI-12 | Candidate theorem statement is structurally identical and mutations are rejected. | Require equal statement hashes and rejection of all seven mutation controls on both architectures. | Parse both `structure-results.json` files from run 51457292329. | All 10 structural tests pass on each architecture; original/candidate/other hash equal `d4aedcc...`; candidate/other export SHA-256 identical `d67218c4...`. | `PASS` | No | Re-run on final exports; keep residual transitive-definition gap under AI-05. |
| AI-13 | A green wrapper workflow means proof acceptance. | Find green runs with non-accepted verdicts or resource failures; self-test classifier against abort/OOM/fuel/missing IR/empty exit-zero/contradictory accept-plus-abort inputs. | Run classifier self-tests and inspect recorded workflow conclusions plus artifact results. | Self-tests pass; green run 51276246313 contains `REJECTED_OR_ERROR`; green logical run 51348234241 records full `UNRESOLVED` with OOM-kill; green 51457721056 has original OOM/fuel; green 51458380780 has telemetry mismatch. | `PASS` (guard) | No | Keep wrapper green as evidence collection only; require explicit acceptance evidence and human review for release. |
| AI-14 | Original baseline abort was proof rejection or acceptance. | Check baseline results, direct replay diagnostics, and physical cgroup logs for abort/OOM and no accept line. | Read baseline `results.tsv`, direct replay full log, and 8/12 GiB physical logs. | Baseline nanoda/con-leche ABORT; direct Lean full `std::bad_alloc`; physical 8/12 GiB `oom-kill`; no accept or proof-rejection line. | `PASS` (guard) | No | Keep baseline as `BLOCKED_RESOURCE` / not rejection; never count as proof verdict. |
| AI-15 | Candidate has upstream submission or maintainer review. | Find an upstream PR, maintainer review, or release approval; none is present. | Search evidence report for upstream status and check review artifacts. | Report states no upstream submission; no review artifact. | `NEEDS_HUMAN` | Yes | Submit source workaround and this ledger to maintainers; preserve "no upstream kernel fix" statement. |

## Release gate summary

The local dry-run of `.github/scripts/issue85_axiom_inversions.py` against downloaded artifacts reports:

- `release_ready = false`
- Status counts: `PASS` 6, `FAIL` 4, `UNRESOLVED` 3, `TOOL_ERROR` 1, `NEEDS_HUMAN` 1.
- Release blockers: `AI-01`, `AI-02`, `AI-03`, `AI-04`, `AI-05`, `AI-06`, `AI-15`.
- Non-blocking observed failures: `AI-07` telemetry consistency, `AI-09` con-leche baseline failure mode.
- The workflow `FCVE issue 85 axiom inversion checks` is fail-closed. It fails while any release blocker is not `PASS`. It uploads `axiom-inversion-results.json` and `axiom-inversions.log` even on failure. A red workflow is expected now. A green workflow is still not proof acceptance.

Run locally after downloading the named artifacts:

```bash
python3 .github/scripts/issue85_axiom_inversions.py \
  --evidence-root evidence \
  --out axiom-inversion-results.json
```

Exit code 0 means every check is `PASS`. Exit code 2 means at least one release blocker is open.

## Reusable skills derived from these failures

1. **Resource failure is not a verdict.** Treat abort, OOM, timeout, fuel exhaustion, and thread-start errors as blocked resource or tool states. Never convert them into proof acceptance or proof rejection.
2. **Missing side artifacts are tool errors.** A missing `.ir` file stops replay before logical checking. Do not trust an ambiguous `REJECTED_OR_ERROR` label.
3. **Classify by explicit patterns.** Require an explicit accept line, exit 0, exact target identity, and no resource error for acceptance. Require a type/equality diagnostic for rejection. Empty exit 0 is not acceptance.
4. **Negative controls must fail closed.** Any resource failure makes a control fail. A passed negative control with `resource_failure=true` is a harness bug.
5. **Pin and hash checker versions.** Before/after tables need one checker binary per comparison. Label matched and historical baselines separately.
6. **Name the tested scope.** State export hash, size, declaration count, module closure, architecture, and resource cap in every claim. Do not extend closure acceptance to full export or full repository.
7. **Compare transitive definitions, not only statement syntax.** Statement identity is necessary and not sufficient for semantic equality of referenced constants.
8. **Green means workflow collection status only.** Proof acceptance needs explicit evidence and human/upstream review.
