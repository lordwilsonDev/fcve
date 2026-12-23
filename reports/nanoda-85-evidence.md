# Nanoda issue #85 — FCVE evidence report
Date: 2026-12-23. Status: reproduced with three checkers under the address-space cap; no validated correction; physical-memory comparison completed; candidate release gate not yet validated.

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
| Lean 4.34.1 module replay | TOOL_ERROR: missing IR | 3.096 | 1,551,444 | [51276246313](https://github.com/lordwilsonDev/fcve/actions/runs/51276246313) |

Dependency-only control retained records through line 2,925,879, excluding target record at line 2,926,756 (as reported by the slicing script). It is not evidence of acceptance of the excluded theorem.

## Diagnosis and controls

Instrumented runs [51268393843](https://github.com/lordwilsonDev/fcve/actions/runs/51268393843), [51269226559](https://github.com/lordwilsonDev/fcve/actions/runs/51269226559), [51270136897](https://github.com/lordwilsonDev/fcve/actions/runs/51270136897) preserve diagnostic patches and traces. The investigator reported growth beginning on inference of the target proof, with repeated weak-head normalization of concrete DAG/tree/list definitions. This is consistent with excess unfolding of the concrete compilation computation; the exact causal redex and remedy remain hypotheses, not established upstream fixes. Instrumented binaries are separate from unmodified acceptance controls.

The proof-only substitution of existing `Dag.sideB_isSrc` for inline `List.mem_filter.mp` proofs rebuilt and exported (SHA-256 `dab09c267e557ea8e4fc218cb830d794d21a970648f0d5ce9336ba79219818e2`) but both checkers still aborted. Ill-typed controls returned nonzero (nanoda 101, con-leche 134); error/abort is not by itself a verified logical rejection without inspecting diagnostic reasons. Full evidence: [51271288151](https://github.com/lordwilsonDev/fcve/actions/runs/51271288151).

## Lean kernel replay

The latest module replay successfully built the selected facets in 1,053 s but failed to read `IntegerMultBounds/MathlibTM2/M8/Local/DataB/BData03.ir`. Exit 1 is infrastructure failure, not mathematical rejection. The pipeline job was green because it collected evidence, not because Lean verified the proof.

A separate [direct-export replay 51337702122](https://github.com/lordwilsonDev/fcve/actions/runs/51337702122) now uses the exact original SHA-256 and Lean v4.36.0 `leanchecker --from-export`, with dependency-only and full controls under the same 8 GiB address-space cap. That checks the exported proof with a newer kernel, not the original v4.34.1 module replay. The direct replay completed: the dependency-only export was accepted in 8.841 s (345,824 KiB peak RSS); the full export aborted in 121.167 s (6,026,064 KiB peak RSS), exit 134/signal 6 with uncaught `std::bad_alloc`. Both inputs were replayed under the same 8192 MiB address-space limit. The standalone checker reports `Lean default kernel accepts the solution` for dependencies only. This establishes a third checker exhibiting the target-containing resource failure, not a rejection of the theorem.

## Verdict and next steps

- Reproduction: demonstrated, using the isolated theorem under a specified resource bound.
- Localization: target-containing export fails while the dependency-only prefix accepts.
- Candidate correction: not validated.
- Whole repository acceptance: not established.
- Next: compare physical cgroup limits with address-space limits; only then investigate targeted changes preventing excessive unfolding, maintaining statement identity and independent acceptance. Never substitute an excluded target or a tool abort for a proof acceptance verdict.

Physical cgroup comparison (8 and 12 GiB): [run 51348234241](https://github.com/lordwilsonDev/fcve/actions/runs/51348234241). Both full-export jobs ended with systemd `oom-kill`, with reported cgroup memory peaks of 8.0G and 12.0G respectively. Dependency-only controls accepted in under 11 s with about 344,000 KiB RSS. These are physical-memory controls without RLIMIT_AS, and corroborate the resource failure independent of that earlier address-space cap. They do not establish a mathematical rejection or a kernel defect.

## Experimental correction release gate

[Separate candidate branch](https://github.com/lordwilsonDev/fcve/tree/fcve/issue85-production-gate), workflow commit `db4c1169988431a4c90e5d97e75ae8d5c8505c91`. Candidate abstracts list-block equality before instantiating the concrete DAG. This is a source-proof strategy, not a kernel modification. The workflow is configured for Ubuntu 22.04 and 24.04 with independent source builds, original statement textual invariance, axiom inspection, checker hashes, two serial positive repetitions per checker per environment, ill-typed negative control per checker, and exact-target identity gate unit controls. Bash and embedded Python syntax checks passed locally; no candidate acceptance result is asserted. Before release, inspect all diagnostics, compare exported theorem statements structurally, execute actual missing/truncated/duplicate export controls, pin and rerun the full regression suite, and validate across another architecture. No upstream patch has been submitted.
