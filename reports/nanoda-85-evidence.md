# Nanoda issue #85 — FCVE evidence report
Date: 2026-12-23. Status: original resource failure reproduced; source-proof correction accepted in two Ubuntu environments by three checkers; final release validation pending.

## Scope and provenance

- [Issue #85](https://github.com/ammkrn/nanoda_lib/issues/85).
- Target: `platypii/integer-mult-bounds-lean` commit `aaf10926643826a69f868f7e0694cc34cad25060`, Lean v4.34.1.
- Module: `IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB`.
- Declaration: `IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace`.
- Export: 146,791,237 bytes; 2,926,757 lines; 10,878 declaration records; SHA-256 `4dc994d756470a35990a15e37d63bc7775f77514fb630788ea36031b20f8383b`.
- [Build/export run 51259821845](https://github.com/lordwilsonDev/fcve/actions/runs/51259821845), artifact `fcve-nanoda-85-export`. The 124-local-module closure built in 947 s and export took 11 s. Runner: 4 CPUs, 16,367,500 KiB reported RAM.
- Nanoda issue commit `8de7e0c4ed3052745a7f8725164efd9e76d84c56`; master tested `7aa17cf`; con-leche `2605918cd2ebcb897eb357b29d3a3b7f8298a31e`.
- Issue #85 benchmarks use an 8 GiB **virtual address-space** limit (RLIMIT_AS), not an 8 GiB physical-memory cgroup. Peak RSS below the limit does not contradict an allocation failure.

## Observed measurements

| Case | Result | Wall seconds | Max RSS (KiB) | Run |
|---|---|---:|---:|---|
| Nanoda original | ABORT | 144.290 | 6,337,476 | [51263139679](https://github.com/lordwilsonDev/fcve/actions/runs/51263139679) |
| Con-leche original | ABORT | 91.760 | 4,914,100 | [51263139679](https://github.com/lordwilsonDev/fcve/actions/runs/51263139679) |
| Nanoda dependencies-only | ACCEPTED | 4.599 | 169,556 | [51265543072](https://github.com/lordwilsonDev/fcve/actions/runs/51265543072) |
| Con-leche dependencies-only | ACCEPTED | 5.293 | 180,740 | [51265543072](https://github.com/lordwilsonDev/fcve/actions/runs/51265543072) |
| Nanoda instrumented full | ABORT | 142.865 | 6,337,484 | [51265543072](https://github.com/lordwilsonDev/fcve/actions/runs/51265543072) |
| Nanoda master full | ABORT | 144.033 | 6,338,024 | [51265543072](https://github.com/lordwilsonDev/fcve/actions/runs/51265543072) |
| Nanoda corrected | ABORT | 146.478 | 6,337,720 | [51271288151](https://github.com/lordwilsonDev/fcve/actions/runs/51271288151) |
| Con-leche corrected | ABORT | 93.153 | 4,915,128 | [51271288151](https://github.com/lordwilsonDev/fcve/actions/runs/51271288151) |
| Lean 4.36.0 dependencies-only | ACCEPTED | 8.841 | 345,824 | [51337702122](https://github.com/lordwilsonDev/fcve/actions/runs/51337702122) |
| Lean 4.36.0 full export | ABORT | 121.167 | 6,026,064 | [51337702122](https://github.com/lordwilsonDev/fcve/actions/runs/51337702122) |
| Lean 4.34.1 module replay, 8 GiB address-space cap | ADDRESS_SPACE_LIMIT_READ_FAILURE (`.ir` exists) | 7.170 | 1,552,044 | [51568015513](https://github.com/lordwilsonDev/fcve/actions/runs/51568015513) |
| Lean 4.34.1 module replay, 12 GiB physical cgroup cap | RESOURCE_ABORT_NOT_VERDICT (OOM-kill at 12.0G peak, swap 0) | 83.547 | 12.0G cgroup peak | [51568015513](https://github.com/lordwilsonDev/fcve/actions/runs/51568015513) |
| Lean 4.34.1 module replay, 14 GiB physical cgroup cap | RESOURCE_ABORT_NOT_VERDICT (OOM-kill, swap 0; systemd peak field 3.2M is inconsistent) | 82.905 | 3.2M systemd field (not used as peak evidence) | [51597813122](https://github.com/lordwilsonDev/fcve/actions/runs/51597813122) |

Dependency-only control retained records through line 2,925,879, excluding target record at line 2,926,756 (as reported by the slicing script). It is not evidence of acceptance of the excluded theorem.

## Diagnosis and controls

Instrumented runs [51268393843](https://github.com/lordwilsonDev/fcve/actions/runs/51268393843), [51269226559](https://github.com/lordwilsonDev/fcve/actions/runs/51269226559), [51270136897](https://github.com/lordwilsonDev/fcve/actions/runs/51270136897) preserve diagnostic patches and traces. The investigator reported growth beginning on inference of the target proof, with repeated weak-head normalization of concrete DAG/tree/list definitions. This is consistent with excess unfolding of the concrete compilation computation; the exact causal redex and remedy remain hypotheses, not established upstream fixes. Instrumented binaries are separate from unmodified acceptance controls.

The proof-only substitution of existing `Dag.sideB_isSrc` for inline `List.mem_filter.mp` proofs rebuilt and exported (SHA-256 `dab09c267e557ea8e4fc218cb830d794d21a970648f0d5ce9336ba79219818e2`) but both checkers still aborted. Ill-typed controls returned nonzero (nanoda 101, con-leche 134); error/abort is not by itself a verified logical rejection without inspecting diagnostic reasons. Full evidence: [51271288151](https://github.com/lordwilsonDev/fcve/actions/runs/51271288151).

## Lean kernel replay

The earlier module replay built the selected facets in 1,053 s and stopped with `failed to read file .../BData03.ir`; the pipeline job was green because it collected evidence. Rebuild and replay [run 51568015513](https://github.com/lordwilsonDev/fcve/actions/runs/51568015513) on candidate commit `bcc0ec6` shows that `.ir` files were present, not missing. Lean v4.34.1 (commit `5045d005...`) built 124/124 local `.ir`, 124 `.ir.sig`, 124 `.olean`, and 8,529 Mathlib `.ir` files; a probe `.ir` was also generated. `BData03.ir` is 4,652,976 bytes with SHA-256 `38c4df8a9ec853a2efe51abb1cdf0d9c9f846b83add73feceb0e70ede795392e`. Under the 8,192 MiB address-space cap, the replay starts (`replaying IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB`) and fails the `.ir` read in 7.17 s. This matches Lean `module.cpp` lines 553–563, where the fixed-address mmap fallback cannot allocate a read buffer under the cap; it is an address-space limit failure, not a missing file and not a proof verdict. Under a 12,288 MiB physical cgroup cap with swap 0 and no address-space cap, the replay passes IR loading and is OOM-killed after 83.547 s at a 12.0G memory peak. This is `RESOURCE_ABORT_NOT_VERDICT`, not proof rejection or proof acceptance. A higher [14 GiB physical cgroup run 51597813122](https://github.com/lordwilsonDev/fcve/actions/runs/51597813122) on candidate commit `a90522f` also did not finish. It confirmed the same 124/124 local `.ir` and `BData03.ir` SHA-256 `38c4df8a...`, then was OOM-killed under a 14,336 MiB cap with swap 0 after 82.905 s. It exited 1 with empty stdout and no `replaying` completion or verdict line. Its systemd `Memory peak` field is 3.2M, which is inconsistent with an OOM-kill at the 14 GiB cap and with the 12.0G field from the 12 GiB run, so that field is not used as peak evidence. This remains `RESOURCE_ABORT_NOT_VERDICT`, not proof rejection or proof acceptance. Module replay on Lean v4.34.1 still has no proof verdict, and `AI-02` stays open. The earlier run 51276246313 recorded the same read failure and an ambiguous `REJECTED_OR_ERROR` label; `.ir` was not missing.

A separate [direct-export replay 51337702122](https://github.com/lordwilsonDev/fcve/actions/runs/51337702122) now uses the exact original SHA-256 and Lean v4.36.0 `leanchecker --from-export`, with dependency-only and full controls under the same 8 GiB address-space cap. That checks the exported proof with a newer kernel, not the original v4.34.1 module replay. The direct replay completed: the dependency-only export was accepted in 8.841 s (345,824 KiB peak RSS); the full export aborted in 121.167 s (6,026,064 KiB peak RSS), exit 134/signal 6 with uncaught `std::bad_alloc`. Both inputs were replayed under the same 8192 MiB address-space limit. The standalone checker reports `Lean default kernel accepts the solution` for dependencies only. This establishes a third checker exhibiting the target-containing resource failure, not a rejection of the theorem.

## Verdict and next steps

- Reproduction: demonstrated, using the isolated theorem under a specified resource bound.
- Localization: target-containing export fails while the dependency-only prefix accepts.
- Earlier candidate correction: failed; symbolic chunk candidate passed the initial two-environment gate (see below).
- Whole repository acceptance: not established.
- Next: final structural theorem comparison, additional adversarial export controls, full regressions and another architecture. Never substitute an excluded target or a tool abort for a proof acceptance verdict.

Physical cgroup comparison (8 and 12 GiB): [run 51348234241](https://github.com/lordwilsonDev/fcve/actions/runs/51348234241). Both full-export jobs ended with systemd `oom-kill`, with reported cgroup memory peaks of 8.0G and 12.0G respectively. Dependency-only controls accepted in under 11 s with about 344,000 KiB RSS. These are physical-memory controls without RLIMIT_AS, and corroborate the resource failure independent of that earlier address-space cap. They do not establish a mathematical rejection or a kernel defect.

## Experimental correction release gate

[Separate candidate branch](https://github.com/lordwilsonDev/fcve/tree/fcve/issue85-production-gate), workflow commit `db4c1169988431a4c90e5d97e75ae8d5c8505c91`. Candidate abstracts list-block equality before instantiating the concrete DAG. This is a source-proof strategy, not a kernel modification. The workflow is configured for Ubuntu 22.04 and 24.04 with independent source builds, original statement textual invariance, axiom inspection, checker hashes, two serial positive repetitions per checker per environment, ill-typed negative control per checker, and exact-target identity gate unit controls. Bash and embedded Python syntax checks passed locally. Both matrix jobs subsequently completed successfully. Before release, inspect all diagnostics, compare exported theorem statements structurally, execute actual missing/truncated/duplicate export controls, pin and rerun the full regression suite, and validate across another architecture. No upstream patch has been submitted.


### Completed candidate gate, 2026-12-23

[Run 51355824489](https://github.com/lordwilsonDev/fcve/actions/runs/51355824489) completed successfully on both Ubuntu 22.04 and 24.04. Each job rebuilt the target and exporter, compiled pinned Nanoda, and tested the candidate export under the 8192 MiB address-space cap with a 300-second bound per invocation. Con-leche and Lean standalone checker are from Lean v4.36.0, so the con-leche before/after version differs from the original baseline.

| OS | Checker | Positive times (s) | Positive peak RSS (KiB) | Invalid proof result |
|---|---|---|---|---|
| 24.04 | Nanoda | 3.232 / 3.198 | 169756 / 169860 | exit 101, def_eq assertion |
| 24.04 | Con-leche | 10.522 / 10.280 | 241880 / 241748 | exit 1, target type mismatch |
| 24.04 | Lean | 8.004 / 7.687 | 332048 / 334184 | exit 1, target type mismatch |
| 22.04 | Nanoda | 4.300 / 4.316 | 169640 / 169776 | exit 101, def_eq assertion |
| 22.04 | Con-leche | 13.088 / 12.925 | 240160 / 241768 | exit 1, target type mismatch |
| 22.04 | Lean | 10.540 / 10.236 | 338060 / 339440 | exit 1, target type mismatch |

12/12 valid inputs accepted; 6/6 ill-typed controls failed with type/equality diagnostics, no timeout or resource error. Nanoda output reports 11767 declarations, Con-leche 10875 (different counting conventions; not claimed equal). Both jobs report the exact target's axioms as propext, Classical.choice, Quot.sound. Missing/wrong/non-theorem target identity unit tests pass. The negative Nanoda diagnostic is a panic rather than graceful rejection; it is not an OOM. Raw evidence artifacts are retained in the linked run.

The original baseline aborted rather than completed, so ratios are measured peak RSS reductions and time-to-result comparisons, not successful-run speedups. The correction is an independently checked source-level workaround, not a Lean kernel patch or proof of general AIL superiority. Full downstream regression, structural type comparison, matching versions and additional architectures remain release blockers.


### Native cross-architecture adversarial and physical-memory experiments

- [Adversarial run 51457292329](https://github.com/lordwilsonDev/fcve/actions/runs/51457292329): native Ubuntu 24.04 x86-64 and ARM64. On both, structurally hashed target type (names, universe levels and expression structure; binder names ignored) agrees for original and both corrected exports: `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715`. Both independently rebuilt corrected exports have the exact same SHA-256: `d67218c425ea7b0ad8f3327bb0fb1970a0355deb32c7b661dc18b4ccba54719d`. This compares the statement syntax, not every referenced definition's semantics.
- Actual complete-file mutations (seven per architecture) rejected by the FCVE identity/structure gate: missing target, duplicate target, truncated final record, wrong target name, out-of-range numeric type index 999999999, changed statement type, and theorem-as-axiom substitution. The ill-typed proof control retains the exact statement hash.
- Both native Nanoda runs accept both corrected inputs under 2 GiB RLIMIT_AS and reject ill-typed, numeric-index and axiom-substitution controls. Nanoda accepts the target-removed export (as expected for a valid subset), making the identity gate essential. Con-leche and leanchecker fail with thread-creation errors under 2 GiB RLIMIT_AS in both environments, before meaningful checking; both overall matrix jobs are red. This is not logical rejection. Lean's v4.36.0 runtime source documents default 1 GiB thread stack on 64-bit and LEAN_STACK_SIZE_KB; the reduced-stack replay completed red on both native architectures with the same thread-creation errors: [51458134387](https://github.com/lordwilsonDev/fcve/actions/runs/51458134387).
- [Matched physical-memory run 51457721056](https://github.com/lordwilsonDev/fcve/actions/runs/51457721056): both native environments green. Each uses the same checker binary for original and corrected input under a systemd 512 MiB MemoryMax, swap disabled and no RLIMIT_AS. All six corrected runs are accepted; both corrected Nanoda 256 MiB stretch runs also accepted. On both environments original Nanoda and Lean were OOM-killed, and current bundled Con-leche returned exit 3, `fuel exhausted: whnf loop`, at the identified target. Thus matched current checker versions distinguish original/optimized resource behavior. Systemd emitted implausibly small memory-peak values even for successful checks; do not present those as process RSS or exact peak memory measurements. The cap and verdict are the observations. Native Linux ARM64 is not Android/iOS validation or a fresh ARM64 Lean source rebuild.

Remaining: investigate thread startup under strict address-space caps separately; compare transitive referenced definitions; downstream project regression, more adversarial controls and maintainer review. No proof of universal reliability, no kernel patch, no upstream submission.


### Verified physical cap and independent RSS telemetry

[Run 51458380780](https://github.com/lordwilsonDev/fcve/actions/runs/51458380780) completed green on both architectures. The checker wrapper reads cgroup v2 memory.max and memory.swap.max from within the service before execution and fails if these differ from the specified limits; ulimit -v is unlimited. GNU time reports process peak RSS as an independent measurement. Direct cgroup memory.peak is retained as a different accounting metric; systemd's low final display is not used.

| Native environment | Nanoda at 512 MiB | Con-leche at 512 MiB | Lean at 512 MiB | Nanoda at 256 MiB |
|---|---:|---:|---:|---:|
| x86-64 | 169632 KiB ACCEPT | 241908 KiB ACCEPT | 343812 KiB ACCEPT | 169768 KiB ACCEPT |
| ARM64 | 169128 KiB ACCEPT | 242460 KiB ACCEPT | 348360 KiB ACCEPT | 169212 KiB ACCEPT |

All eight cap-telemetry replays accepted the exact pinned corrected export, with memory.max 536870912 or 268435456 bytes as applicable and memory.swap.max 0. These are Linux native checker replays, not Android or iOS device tests. 2 GiB virtual cap remains an unsupported environment for the two Lean-runtime checkers tested, including with LEAN_STACK_SIZE_KB=65536. Do not conflate physical and virtual memory or reinterpret startup failures as rejection of the theorem.

### Failure-derived rules (AIL)

1. A green checker on a target-removed file does not verify the requested theorem. Require exact unique final theorem and structural type identity before accepting its verdict.
2. Altered theorem name, index, statement, record kind, duplicate or truncated target blocks the release even if a checker accepts a subset or axioms.
3. Startup errors, OOM, fuel exhaustion and type/equality rejection are separate statuses. Never count resource failure as negative proof evidence.
4. A configured resource cap is not a measured limit; inspect actual cgroup settings inside the process and record independent RSS. Distinguish cgroup charged memory from process RSS.
5. Independent source builds with byte-identical exports are valuable; native architecture replay is a distinct test, not a new source build on ARM64.
6. No general release until downstream regression and transitive definition equivalence are examined; no upstream kernel-fix claims for a source-level proof optimization.

### AI-06 closure: adversarial kernel controls under physical cap

- [Adversarial physical-cap run 51470519612](https://github.com/lordwilsonDev/fcve/actions/runs/51470519612) completed all 18 controls on both x86-64 and ARM64 under a 512 MiB cgroup `MemoryMax` cap with `MemorySwapMax=0` and `LEAN_STACK_SIZE_KB` unset. Both architectures passed 18/18 cases with zero resource failures, zero fail-open passes, and no thread-creation errors. Nanoda, con-leche, and leanchecker accepted both the candidate export and the independently rebuilt export on both architectures. Ill-typed, numeric-index, missing-target, and target-as-axiom controls were rejected with diagnostics; for missing-target and target-as-axiom the structural identity gate supplies the rejection diagnostic. Every row records 512 MiB cgroup scope and no stack override. The previous 2 GiB address-space failure and the reduced-stack diagnostic workflow (`LEAN_STACK_SIZE_KB=65536`) are removed from the candidate branch. This is bounded evidence, not full issue #85 proof acceptance.

### AI-06 reopening and classifier hardening

AI-06 was reopened because the classifier at commit `84849eda` accepted five synthetic failure modes: zero or unexpected declaration counts, contradictory positive and negative diagnostics, missing required telemetry fields, executable-not-found counted as proof rejection, and fuel exhaustion or generic panic counted as proof rejection. The permanent regression suite `.github/scripts/test_issue85_adversarial_classify.py` reproduced all five against `84849eda` (11 tests, 18 failures).

Commit `df9896d` hardens `.github/scripts/issue85_adversarial_classify.py`, adds the 11 permanent regression tests, and runs them in the adversarial workflow on both architectures. The proof files were not changed. [Hardened run 51483428633](https://github.com/lordwilsonDev/fcve/actions/runs/51483428633) passed on x86-64 and ARM64. Both artifacts contain 11/11 regression tests, 18/18 passing controls, zero resource failures, zero fail-open passes, no contradictory diagnostics, no missing telemetry, no executable-not-found or tool errors, and no declaration count mismatches. Nanoda ill-typed and numeric-index generic panics remain `INCONCLUSIVE_GENERIC_PANIC` and pass only because an independent genuine proof rejection is established by the other checker or the identity gate. Existing successful artifacts from run 51470519612 and all failed runs are preserved.

### AI-05 closure: reachable constant hashes

[Workflow run 51475816445](https://github.com/lordwilsonDev/fcve/actions/runs/51475816445) ran `issue85_reachable_constants.py` on the original export (`4dc994...`) and the candidate export (`d67218...`). The script parsed both Lean export files, computed canonical SHA-256 hashes for every declaration reachable from the target statement type, and compared the full maps. Both exports contain 11,702 reachable constants with identical per-constant hashes, aggregate hash `046cb4bea8d562ba448dd45c51d49800f391dd2872650d8a1e618a456a98871d`, and target statement hash `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715`. There are zero original-only, candidate-only, changed, or unresolved constants. The only candidate-only declaration is the new private `stage_source_trace_chunks` helper, and it is not in the closure. The target proof value is excluded. This closes AI-05 for these two exported closures; it does not extend to the full issue #85 export.

### Failure ledger and axiom-inversion checks

The failure ledger is [reports/nanoda-85-failure-ledger.md](nanoda-85-failure-ledger.md). The executable checks are `.github/scripts/issue85_axiom_inversions.py`, run by workflow `FCVE issue 85 axiom inversion checks`. Workflow [run 51491316687](https://github.com/lordwilsonDev/fcve/actions/runs/51491316687) ran against frozen artifacts including the original export, candidate export, preserved physical-cap run 51470519612, hardened classifier run 51483428633, and pinned con-leche replay run 51489371668, then exited 2 as intended while release blockers remain; it uploaded `axiom-inversion-results.json`, `axiom-inversions.log`, `reachable-constants.json`, and `reachable-constants.log`. The latest local run of the same script against frozen artifacts including Lean v4.34.1 module replay runs 51568015513 (12 GiB) and 51597813122 (14 GiB) also exited 2 as intended while release blockers remain. The remaining counts are `PASS` 9, `FAIL` 2, `UNRESOLVED` 2, `RESOURCE_ABORT_NOT_VERDICT` 1, `NEEDS_HUMAN` 1. `AI-02` stays open as `RESOURCE_ABORT_NOT_VERDICT`: `.ir` artifacts exist, the 8 GiB address-space replay is a read limit failure, the 12 GiB physical replay is OOM-killed at 12.0G peak, and the 14 GiB physical replay is OOM-killed with a 3.2M systemd peak field that is inconsistent and not used as peak evidence. These aborts are not proof verdicts. AI-01 is `PASS` from the pinned replay, and AI-06 remains `PASS` only while the hardened regression tests and new fields are present. The workflow is fail-closed and uploads artifacts even on failure. A red workflow is expected while blockers are open. The first wrapper attempt [51461406850](https://github.com/lordwilsonDev/fcve/actions/runs/51461406850) failed before checks on a broken-pipe evidence listing; this is kept as failure F-13 in the ledger. The old successful adversarial artifact run 51470519612 and failed runs are preserved.

The pinned con-leche replay [run 51489371668](https://github.com/lordwilsonDev/fcve/actions/runs/51489371668) replayed both the original export (`4dc994...`) and candidate export (`d67218...`) with one Lean v4.36.0 commit `611c117...` con-leche binary per architecture: x86-64 SHA-256 `a6380d...`, ARM64 SHA-256 `693af3...`. The candidate accepted 10,875 declarations with an explicit accept line on both architectures. The original export exited 3 with `fuel exhausted` on both architectures, recorded as `LIMIT_ABORT_NOT_VERDICT`, separate from proof acceptance or rejection. This closes `AI-01`; the older historical baseline con-leche mismatch (`8fa862...`) remains labeled historical in the ledger.

### Upstream review package (prepared, not submitted)

A maintainer and upstream review package is prepared at `reports/nanoda-85-upstream-review/`. It contains the candidate proof patch (`7c9166...`), a copy of the failure ledger, a copy of this evidence report, a draft upstream note marked not posted, a status record, and `MANIFEST.sha256`. The candidate patch changes only `IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean`, with original source hash `19368d...` and candidate source hash `a279d140...`. The patch adds a private helper theorem and leaves the target theorem statement unchanged. The status record says `prepared_not_submitted`, `upstream_submission=false`, `upstream_acceptance=false`, `maintainer_review=false`, and `release_ready=false`. No upstream submission, pull request, issue comment, maintainer review, or upstream acceptance exists. `AI-15` remains `NEEDS_HUMAN` and the release gate stays locked.

Current release gate: **locked / not ready**. Release blockers are Lean v4.34.1 module replay (`AI-02`, `.ir` artifacts verified present; 8 GiB address-space read limit, 12 GiB physical OOM-kill, and 14 GiB physical OOM-kill with an inconsistent 3.2M systemd peak field, all resource failures, not proof verdicts), full export coverage (`AI-03`), full repository/downstream regression (`AI-04`), and maintainer/upstream review (`AI-15`, review package prepared but not submitted). Checker parity (`AI-01`), transitive referenced definition equivalence (`AI-05`), and hardened adversarial kernel controls (`AI-06`) pass after the pinned con-leche replay in run 51489371668 and the classifier reopening in run 51483428633. Non-blocking observed failures are telemetry peak-field inconsistency (`AI-07`) and original con-leche fuel-exhaustion mode at 512 MiB (`AI-09`). Bounded candidate gate, physical-cap acceptance, pinned con-leche parity replay, hardened adversarial kernel controls, reachable-constant closure comparison, structural mutation controls, axiom audit, and source diff currently pass. Aborts and green wrapper workflows are not proof acceptance.
