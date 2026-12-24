# Nanoda issue #44 evidence: bounded benchmark and harness history

Run: https://github.com/lordwilsonDev/fcve/actions/runs/51257540507  
Commit: `040a74b125abfd6d5a60c429ae45781feaac3d1f`  
Status: 3 of 3 fresh jobs succeeded.

## Scope and workload label

- Target: `ammkrn/nanoda_lib` issue #44 (closed 2026-10-12 by PR #45).
- Baseline: nanoda `3a2407216ee84a75f9e1aead6803d0578be06ae7` (before fix).
- Optimized: nanoda `0f88b5f382f0f3f08aed4af0dd6c0e48c3fd7a44` (PR #45 merge). Current master `7aa17cf6d5aca6a298db935f5a317076db2d1e25` was also checked and gave the same results.
- Lean toolchains: `leanprover/lean4:v4.35.0-rc3` and `leanprover/lean4:v4.33.0`; lean4export built at the matching tags.
- **Workload label:** each case was compiled with `lake env lean Module.lean -o Module.olean`. The generated C object was **not** compiled (`lake build` was not run). These numbers cover Lean elaboration, export and Nanoda checking only. They exclude C compilation and native execution.
- Limits: 8 GiB address-space cap (`RLIMIT_AS`) on every Nanoda run; per-command timeout 120 s (`rat_g1e3`), 180 s (`rat_g1e4`, `rat_g1e5`) or 600 s (`rat_g1e6`, `v-rat-rfl`, micro cases).
- Runner: ubuntu-24.04, 4 CPUs, 16 GB RAM, Linux 7.0.0-1018-aws x86_64, rustc 1.100.1.

## Main evidence table (3 fresh runs; median [min–max])

| Input size | Baseline runtime (s) | Optimized runtime (s) | Baseline peak memory (MiB) | Optimized peak memory (MiB) | Verification result | Timeout status |
|---|---|---|---|---|---|---|
| 10^3 factor (`rat_g1e3`) | 0.239 [0.232–0.332] | 0.198 [0.189–0.262] | 27.4 [27.3–27.4] | 12.1 [12.0–12.1] | PASS: Lean OK; baseline OK 1,794 decls; optimized OK 1,794 decls | No |
| 10^4 factor (`rat_g1e4`) | 0.724 [0.641–1.058] | 0.196 [0.190–0.259] | 148.7 [148.5–148.7] | 12.1 [12.0–12.1] | PASS: Lean OK; baseline OK 1,794 decls; optimized OK 1,794 decls | No |
| 10^5 factor (`rat_g1e5`) | 7.202 [5.624–9.701] | 0.196 [0.190–0.261] | 1321.8 [1321.7–1321.9] | 12.0 [12.0–12.1] | PASS: Lean OK; baseline OK 1,794 decls; optimized OK 1,794 decls | No |
| 10^6 factor (issue repro) (`rat_g1e6`) | 93.495 [90.365–117.120] | 0.194 [0.193–0.259] | 6031.5 [6031.4–6031.6] | 12.1 [12.0–12.1] | Baseline: BLOCKED (abort at 8 GiB, no verdict on proof); optimized: PASS 1,794 decls; Lean OK | No (baseline abort, not timeout) |
| v4.33 export (`v-rat-rfl`) | 94.020 [91.617–116.769] | 0.196 [0.195–0.262] | 6031.4 [6031.4–6031.5] | 11.9 [11.8–11.9] | Baseline: BLOCKED (abort at 8 GiB); optimized: PASS 1,769 decls; Lean OK | No (baseline abort, not timeout) |

`rat_g1e6` and `v-rat-rfl` baseline runs abort with exit 134 signal 6 and stderr `memory allocation ... failed`. They are blocked checks, not proof rejections. Current master matched the optimized column on every row.

## Micro cases and negative controls

| Case | Baseline | Optimized (PR #45) | Verification result |
|---|---|---|---|
| `irrelevance-refutes` | CRASH stack overflow, 0.190 [0.182–0.314] s, 30.2 [30.1–30.3] MiB | PASS, 16 decls, 0.003 [0.003–0.004] s, 9.4 [9.2–9.4] MiB | Lean OK; optimized accepts; baseline stack overflow |
| `proj-lazy-struct` | CRASH stack overflow, 6.358 [6.072–9.492] s, 607.9 [607.9–608.0] MiB | PASS, 48 decls, 0.003 [0.003–0.006] s, 9.4 [9.1–9.5] MiB | Lean OK; optimized accepts; baseline stack overflow |
| `bad-axiom-control` (Nanoda) | — | REJECTED in 3/3 runs, exit 1 | `Error: export file declares unpermitted axiom "cheat"` |
| `Invalid` module (Lean) | — | REJECTED in 3/3 runs, exit 1 | `Type mismatch: rfl` / not a definitional equality |

## Instruction counts (Callgrind, `rat_g1e4`)

Hardware `perf` counters were unavailable on the runner (`perf_instructions_available=0`). Callgrind measured instructions on the smallest slow Rat case. Three fresh runs, median [min–max]:

- Baseline `3a24072`: **5,214,839,414 [5,214,839,404–5,214,839,933]** instructions.
- Optimized `0f88b5f`: **1,853,936,309 [1,853,936,293–1,853,937,016]** instructions.
- Reduction: **2.81×** fewer instructions. The issue reported 5.15 G → 1.80 G; these runs are +1.3% / +3.0% from those values.
- Aborting cases were not counted under Callgrind because instruction counts in the 10^10–10^11 range are too slow under instrumentation.

## Reproducibility evidence

- Three fresh `ubuntu-24.04` jobs ran the same script and commands from the same pinned commits and toolchain tags.
- Binary pins were identical across all three runs:
  - `nanoda_before_commit` = `3a2407216ee84a75f9e1aead6803d0578be06ae7`
  - `nanoda_before_sha256` = `f16c54c08daa9ff4490f6981ae91dac234b0f3888bd8748e687f631d59d1f2ab`
  - `nanoda_pr45_commit` = `0f88b5f382f0f3f08aed4af0dd6c0e48c3fd7a44`
  - `nanoda_pr45_sha256` = `5ab25968b8828f5f5249ee735de8a7d1232be8ddb3c213f4abcf394df4e0d45a`
  - `nanoda_master_commit` = `7aa17cf6d5aca6a298db935f5a317076db2d1e25`
  - `nanoda_master_sha256` = `fbc3ee275802f8057df2f5ad4c6c49600044175426fe064e24fa1a5dbf4f280c`
  - `lean4export_v4.35.0-rc3_sha256` = `71043e7c3dce6a88b3472c0471dd5209af086919fcadc0478a0e134a1457bf0e`
  - `lean4export_v4.33.0_sha256` = `b96fdfe07615af1a4cb699a9c18688ab05a0b05fc7533af32a600c508b689280`
- Status, timeout flag, checked declaration count and peak-memory class matched in 3/3 runs. Wall times vary with runner load; ranges are shown in the table. Callgrind instruction counts matched within 723 instructions (under 0.00004%).
- The earlier 3-run run 51256264675 found a harness defect: polling every 50 ms rounded short runtimes. The polling interval was changed to 2 ms in `measure_run.py`; these are the results after that fix.

## Preserved failed harness runs and corrections

These runs are kept on GitHub. Locally preserved output samples are under `reports/evidence/nanoda-44-harness-failures/`.

| Run | Commit | Result | Harness defect | Correction |
|---|---|---|---|---|
| [51243793555](https://github.com/lordwilsonDev/fcve/actions/runs/51243793555) | `7ea04542` | failure | Fast-literal nanoda patch did not apply to nanoda master 0.4.33 | Pin nanoda to `4c544ed` (0.4.17), where the patch applies |
| [51244115621](https://github.com/lordwilsonDev/fcve/actions/runs/51244115621) | `8252de94` | cancelled | Export command lacked `lake env`; GNU time extra status line broke parsing; nanoda ran on a partial export | Invoke via `lake env`; parse the last line of the time file; run nanoda only on complete exports |
| [51246844304](https://github.com/lordwilsonDev/fcve/actions/runs/51246844304) | `b38c6add` | failure | Synthetic target used `termination_by` syntax rejected by Lean v4.28.0 | Build target with `partial def benchPow10` |
| [51247736011](https://github.com/lordwilsonDev/fcve/actions/runs/51247736011) | `48a7b042` | cancelled | Success regex expected `no typechecker errors`; nanoda 0.4.17 prints `Checked 10 declarations with no errors` | Accept both success wordings |
| [51248608089](https://github.com/lordwilsonDev/fcve/actions/runs/51248608089) | `cfab0165` | cancelled | Same success-line mismatch; output had matching stdout but rows marked ERROR | Regex fixed; preserved files in `reports/evidence/nanoda-44-harness-failures/run-51248608089-wording-mismatch/` |
| [51249861904](https://github.com/lordwilsonDev/fcve/actions/runs/51249861904) | `53a00830` | cancelled | `lake build Lit` compiled generated C with 5M/25M-digit literal and stalled | Compile only `.olean`; preserved partial small-size files in `reports/evidence/nanoda-44-harness-failures/run-51249861904-partial-small-sizes/` |
| [51256264675](https://github.com/lordwilsonDev/fcve/actions/runs/51256264675) | `46d081e` | success (timing defect found) | 50 ms polling rounded short wall times | Poll every 2 ms; results in this report are from the fixed run |

Earlier successful runs kept as history: [51254340325](https://github.com/lordwilsonDev/fcve/actions/runs/51254340325) (first single-run #44 baseline), [51252153349](https://github.com/lordwilsonDev/fcve/actions/runs/51252153349) (large-number benchmark, `.olean` workload), [51243944775](https://github.com/lordwilsonDev/fcve/actions/runs/51243944775) (reproducibility).

