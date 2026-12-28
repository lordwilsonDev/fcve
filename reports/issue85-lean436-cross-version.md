# FCVE issue 85 — Move 4: Lean 4.36 cross-version single-theorem run

Branch: `fcve/issue85-lean436-cross-version` (off `fcve/issue85-full-export-budget` at `481bcb3`; local only).
Limits kept: branch only, nothing pushed, dispatched or merged, nothing published, no charge. Run 52256935337 and branch `fcve/issue85-full-intake-replay` were not touched.

## 1. What changed between the versions

| Item | Lean 4.34.1 (Move 2) | Lean 4.36.0 (this move) |
| --- | --- | --- |
| Lean | `v4.34.1`, commit `5045d005...` | `v4.36.0`, tag `v4.36.0`, commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` (released 2026-11-16) |
| Mathlib | `v4.34.1`, commit `d13f23b7...` (repo lakefile) | `v4.36.0`, commit `fc4f59e577feb1a4956671bc04ac18aaaf8cd842` |
| Lake manifest | repo's own at `aaf10926` | pinned resolved manifest, SHA-256 `b9ee04aa1587d64e40ee5c5a34fd177ed40e847737ae9ad3b2042ce7df9cdfd7` |
| lean4export | `cacf989b...`, toolchain 4.34.1 | same commit `cacf989b...`, toolchain forced to 4.36.0; export format 3.1.0 on both |
| Nanoda | `8de7e0c4...` (binary `4dec33e0...`) | same commit and binary |
| Repo source | `aaf10926` | `aaf10926` + pinned compatibility overlay `b8e08743...` (Section 2) |

Newest Lean release at check time is `v4.37.1`; `v4.38.0-rc2` is a candidate. The move names 4.36, so the pin is `v4.36.0`. `platypii/integer-mult-bounds-lean` (all branches, and master HEAD `47580a68`) still pins 4.34.1.

What changed in the code: Mathlib v4.36.0 added FunLike-based root lemmas `_root_.add_apply`, `_root_.sub_apply`, `_root_.mul_apply`, `_root_.one_apply`, `_root_.zero_apply`, `_root_.neg_apply` (each with a new `IsAddApply`/`IsSubApply`/... class). Under `open Matrix` the bare names now resolve to those root lemmas, not to `Matrix.add_apply` and friends, which still exist by full name. Minimal repro, same machine:

```
import Mathlib.Data.Matrix.Basic
import Mathlib.Data.Real.Basic
open Matrix
example (M N : Matrix (Fin 2) (Fin 2) ℝ) : (M + N) 0 0 = M 0 0 + N 0 0 := by rw [add_apply]
```

It compiles on 4.34.1 + Mathlib v4.34.1 and fails on 4.36.0 + Mathlib v4.36.0 with `pattern (?f + ?g) ?x not found`.

## 2. The way through: a pinned repository compatibility overlay

The unmodified repo does not build on 4.36.0 (see Section 5, "no overlay" row). To get a real theorem verdict on 4.36, I made the smallest edit that makes the names resolve, and pinned it as its own patch: `.github/issue85/lean436-repo-compat.patch` (10,065 bytes, SHA-256 `b8e08743d99bc0b6f6d02bef57e7593b533edb1f122b3c0a0f8814a9c67870c0`).

| File | Change |
| --- | --- |
| `IntegerMultBounds/Swap/LowerTriangular.lean` | 19 bare `add_apply`/`sub_apply`/`mul_apply`/`one_apply`/`zero_apply` become `Matrix.*` |
| `IntegerMultBounds/MathlibTM2/M8/Height.lean` | 4 names (`neg_apply`, `add_apply`, `mul_apply`, `zero_apply`) become `Matrix.*` |
| `IntegerMultBounds/MathlibTM2/M8/Exchange.lean` | 1 `mul_apply` becomes `Matrix.mul_apply` |
| `IntegerMultBounds/MathlibTM2/M8/Frames/Span.lean` | 1 `mul_apply` becomes `Matrix.mul_apply` |
| `IntegerMultBounds/Swap/PivotRank.lean` | 1 `mul_apply` becomes `Matrix.mul_apply` |
| `IntegerMultBounds/MathlibTM2/M8/Global/StageFrames.lean` | `rw [gL_add, mem_touched_add]` + `simp only [decide_eq_true_eq, not_or]` becomes one `simp only [gL_add, mem_touched_add, decide_eq_true_eq, not_or]` (on 4.36 the `rw` under `decide` fails its motive) |

6 files, 22 insertions, 23 deletions. It touches 26 bare lemma names. It does **not** touch `DataTraceB.lean` (SHA-256 stays `19368d25...` before and `84be5cac...` after the candidate patch), the theorem statement, any definition, or any proof idea. The same overlay is applied to the baseline and the candidate build.

The overlay is a no-op for the checker, and that is measured, not assumed. Applied to the Move 2 Lean 4.34.1 target from a clean state:

| Side on 4.34.1 with overlay | Bytes | SHA-256 | Equal to Move 2 export |
| --- | ---: | --- | --- |
| Baseline | 146,791,237 | `4dc994d756470a35...` | **yes, byte-identical** |
| Candidate | 146,794,891 | `10ddbc697408f04e...` | **yes, byte-identical** |

So the overlay changes nothing about the exported terms on the version that built without it. It only lets the same terms resolve on 4.36.0. Details: `reports/issue85-lean436-repo-build.json`.

## 3. Built as its own workflow job, now with the overlay

`.github/workflows/fcve-issue85-lean436-cross-version.yml` (triggers: push to branch `fcve/issue85-lean436-cross-version`, or `workflow_dispatch`). Separate file, separate jobs.

- Job `lean436-isolated-export` (timeout 360 min): gate + handoff tests; install `leanprover/lean4:v4.36.0`; stage `lean436-pin` (cap 1,500 s) clones the repo at `aaf10926`, applies `.github/issue85/lean436-repo-compat.patch`, checks its SHA-256 `b8e08743...`, checks that exactly 6 files changed and `DataTraceB.lean` is not one of them, forces toolchain v4.36.0 and Mathlib rev `v4.36.0`, checks the pinned manifest SHA-256, runs `lake exe cache get`, checks source SHA-256 `19368d25...`; stage `lean436-build-baseline` (cap 2,400 s); build lean4export at `cacf989b...` with toolchain 4.36.0; stage `lean436-export-baseline` (cap 300 s); apply the candidate patch (SHA-256 `cc1c6d2e...`, source after `84be5cac...`), stage `lean436-build-candidate` (cap 900 s), stage `lean436-export-candidate` (cap 300 s); `issue85_handoff.py pack` with `.github/issue85/lean436-handoff-pins.json` (now includes `compat_patch_sha256` and `compat_overlay`); upload artifacts.
- Job `lean436-check` (`needs: lean436-isolated-export`): download; `issue85_handoff.py verify` against the pins before any use; build Nanoda at `8de7e0c4...`; run `issue85_isolated_compare.py` with the Move 2 arguments and Lean 4.36.0.
- Gate: `issue85_intake_gate.py` unchanged this time (5 `lean436-*` stages already added). 12 gate tests OK, 12 handoff tests OK.
- Pins file SHA-256 is now `ec799f13dd29f9ebdeb3b09218ede9246f5395d583b05a81215a4f53c8a7bf5f`.
- Dry run with the updated pins on the 4.36.0 toy export: pack 0.229 s, verify 0.235 s, **PASS 39 checks**; 1 flipped byte → exit 2 FAIL.

## 4. Numbers for both versions (measured locally)

Same theorem `IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace`, same module `DataTraceB`, same repo commit `aaf10926`, same candidate patch `cc1c6d2e...`, same Nanoda commit and binary, same config keys (`permitted_axioms: [propext, Quot.sound, Classical.choice]`, `num_threads: 1`, `stack_size_bytes: 1073741824`, ...), same `RLIMIT_AS` 8192 MiB, same timeout 240 s, same harness. Host: cloud VM, 4 vCPU, 7.9 GiB RAM, 0 swap; the GitHub runner has 15 GiB.

| Item | Lean 4.34.1, no overlay (Move 2) | Lean 4.36.0, with overlay `b8e08743...` (this move) |
| --- | --- | --- |
| Closure build (`+DataTraceB:olean`, 124 repo modules) | built, 124 modules, 1,212.5 s compile / 1,254 s wall | built, 124 modules, 5,062 jobs, exit 0; about **1,430 s** local from scratch (1,350 s for the first 103 modules + 59 s + 20 s) |
| Baseline `DataTraceB.lean` | `19368d25...` | `19368d25...` (same) |
| Candidate `DataTraceB.lean` | `84be5cac...` | `84be5cac...` (same) |
| Baseline export | 146,791,237 B, 26.782 s, `4dc994d7...` | **144,168,781 B, 25.262 s, `f958aac6...`** |
| Candidate export | 146,794,891 B, 18.225 s, `10ddbc69...` | **144,172,418 B, 24.415 s, `7627c30a...`** |
| Export records / target type hash | 11,766 declarations checked; type hash equal | 10,542 declaration records both sides; target occurs once and is the final record; type structural SHA-256 `d4aedcc8...` equal on both sides |
| Nanoda on candidate | **ACCEPTED**, exit 0, 11,766 declarations, 5.235–6.523 s, 303,748–304,868 KiB | **ACCEPTED**, exit 0, **11,419 declarations**, **4.945 s**, **284,320 KiB (277.66 MiB)** |
| Nanoda on baseline | exit **-9** (killed), 5,609,340–5,627,648 KiB, 81.311–96.129 s; no verdict | exit **-6** (SIGABRT, `memory allocation of 2415919120 bytes failed`), **6,335,228 KiB (6,186.75 MiB)**, **126.031 s**; no verdict |
| Statement text (from source) | equal, char by char | **equal, char by char** (410 chars both) |
| Axioms in export | `propext`, `Quot.sound`, `Classical.choice` | **same 3**, both sides |
| Candidate rebuild after patch | ≤ 7 s | 6.176 s (DataTraceB 1.7 s) |
| Negative control (candidate export with proof value := own type; statement unchanged) | REJECTED, exit 101, `src/tc.rs:985:71 assertion failed: self.def_eq(u, v)`, 5.144 s | **REJECTED, exit 101, same message, 5.037 s, 344,012 KiB**; statement hash preserved; control export `3cc0a926...` |
| Toy chain (4.36.0 → lean4export `cacf989b` → Nanoda `8de7e0c4`) | — | accept 104 declarations, 0.009 s, exit 0; toy control exit 101, 0.006 s |

Full 4.36 comparison record: `reports/issue85-lean436-compat-comparison.json` (the harness `results.json`). Export records differ between versions (10,542 vs 11,766) because Mathlib v4.36.0 defines things differently; the comparison inside each version is like for like.

## 5. Verdict

**On Lean 4.36.0 + Mathlib v4.36.0, with the pinned overlay `b8e08743...`, the candidate proof of `stage_source_trace` is ACCEPTED by Nanoda `8de7e0c4`** (exit 0, `Checked 11419 declarations with no errors`, 4.945 s, 277.66 MiB). The baseline export is still a resource abort with no verdict (exit -6 at 6,186.75 MiB after 126.031 s under the 8 GiB cap). The statement text and the export type hash are equal on both sides. The negative control is rejected with the same exit 101 diagnostic as on 4.34.1.

Verdict code from the harness: `BASELINE_RESOURCE_ABORT_CANDIDATE_ACCEPTED_ISOLATED_ONLY`.

So the 4.34.1 finding carries over to 4.36.0: the candidate proof checks, the baseline export still exhausts the checker's memory, and the proof-integrity control still fails as it must. This holds for repo source `aaf10926` **plus** the 6-file overlay; the unmodified repo does not build on 4.36.0.

Still unknown: whether upstream will ship a 4.36-compatible commit (or accept the overlay), and whether the GitHub runner (15 GiB RAM instead of 7.9) gives the same baseline abort mode — the local numbers are one observation on a 4-vCPU / 7.9 GiB VM.

## 6. Timing arithmetic for the 4.36 workflow (estimates marked)

Job limit 21,600 s. "Measured" means here or in Move 2; "estimate" is scaled from a measurement. No 4.36 runner time exists yet.

Job `lean436-isolated-export`:

| Stage | Basis | Estimate (s) | Cap (s) |
| --- | --- | ---: | ---: |
| checkout + gate/handoff tests | measured ~2 s | 5 | — |
| install Lean 4.36.0 | measured 43 s for 4.34.1 on runner | 45 | — |
| `lean436-pin` (clone, overlay apply + sha check, pins, cache get) | measured 62 s local for `lake update` + cache; 80–100 s runner | 180 | 1,500 |
| `lean436-build-baseline` | measured ~1,430 s local (4 vCPU, 7.9 GiB) | 1,430–1,700 | 2,400 |
| lean4export build | measured ~8 s local job time | 30 | 300 |
| `lean436-export-baseline` | measured 25.3 s local | 60 | 300 |
| `lean436-build-candidate` | measured 6.2 s local | 60 | 900 |
| `lean436-export-candidate` | measured 24.4 s local | 60 | 300 |
| pack handoff + upload ~288 MB | hash measured 0.2 s at 630 MB/s; upload not measured | 300 | — |
| **typical total (estimate)** | | **≈ 2,170** | |
| **worst case with caps** | 5 + 45 + 1,500 + 2,400 + 300 + 300 + 900 + 300 + 300 (pack/upload estimate) | **6,050** | |
| **margin to 21,600 s** | | **15,550 s (259 min)** | |

Job `lean436-check`:

| Stage | Basis | Estimate (s) | Cap (s) |
| --- | --- | ---: | ---: |
| checkout + download artifact (~288 MB) | not measured | 60 | — |
| handoff verify | measured 0.235 s on 141 KB; 288 MB at 630 MB/s ≈ 0.5 s plus companions | 60 | — |
| Nanoda build | measured 18.56 s local cargo build (warm cache) | 120 | 300 |
| comparison harness (baseline + candidate + control) | local 4.36 run: export inspect + 126 s abort + 5 s accept + 5 s control + overhead ≈ 170 s; 240 s timeout × 3 worst case | 780 | — |
| upload outcome | not measured | 30 | — |
| **worst case** | | **≈ 1,475** | |
| **margin to 21,600 s** | | **20,125 s (335 min)** | |

## 7. What I need from Wilson

One action: **push branch `fcve/issue85-lean436-cross-version` and dispatch `.github/workflows/fcve-issue85-lean436-cross-version.yml`** so the overlay run is confirmed on the GitHub runner. The overlay patch is also ready to offer upstream as-is; if upstream merges an equivalent 4.36 fix, the repo commit and the two source SHA-256 values in `.github/issue85/lean436-handoff-pins.json` must be updated and the overlay dropped.

Nothing was pushed or dispatched here.
