# FCVE issue 85 — Move 3: full export plan that fits the runner budget

Branch: `fcve/issue85-full-export-budget` (off `fcve/issue85-isolated-comparison`, commit `4cd22c1`).
Limits kept: branch only, nothing pushed or published, run 52256935337 and
`fcve/issue85-full-intake-replay` were not touched, no charge, no full replay started.

## 1. Facts read first

### 1.1 Run 52256935337 (finished while this note was written)

Source: GitHub Actions jobs API, job `161601228692`, and its uploaded artifact
`issue85-full-intake-replay` (artifact id 18041933847, 3,357 B). Head `271072e`.
Branch `fcve/issue85-full-intake-replay`. Job started 08:28:56Z, concluded
**failure at 10:31:22Z**. Job timeout 360 min (deadline 14:28:56Z). The job
ended with 237.6 min of its 360 min unused.

| # | Step | State | Start (UTC) | End (UTC) | Time |
|---|------|-------|-------------|-----------|------|
| 1 | Set up job | success | 08:28:57 | 08:28:58 | 1 s |
| 2 | actions/checkout | success | 08:28:58 | 08:28:59 | 1 s |
| 3 | Exercise the fail-closed intake stage gate | success | 08:28:59 | 08:28:59 | 0 s |
| 4 | Install pinned Lean and prepare intake runner | success | 08:28:59 | 08:29:42 | 43 s |
| 5 | Rebuild the recorded intake in gated stages | **failure** | 08:29:42 | 10:31:18 | **7,296 s** |
| 6 | Pin exporter and generate the patched full candidate export | skipped | 10:31:18 | 10:31:18 | 0 s |
| 7 | Check full candidate export with the issue-pinned Nanoda configuration | skipped | 10:31:18 | 10:31:18 | 0 s |
| 8 | actions/upload-artifact | success (logs only) | 10:31:18 | 10:31:19 | 1 s |

Step 5 detail from the uploaded gate files:

| Stage | Exit | Seconds |
|-------|------|---------|
| pin-canonical | 0 | 7.6 |
| pin-claim | 0 | 0.0 |
| toolchain | 0 | 0.0 |
| cache | 0 | 79.8 |
| canonical | 0 | 8.1 |
| assemble (20 files) | 0 | ~0.1 |
| **claim** | **SIGTERM** | **7,200.0** |
| f1 | — | not run (gate FAIL stopped the step) |

The claim stage was killed by its own 7,200 s cap at about 10:31:18Z and had
not finished. `claim.exit` = SIGTERM; `intake-candidate-claim-gate.json` =
FAIL. Steps 6–8 never reached the exporter, export or Nanoda. This is the
third logged claim kill at 7,200 s (after runs 52240932246 and 52240931047).
Foundation total in this run: 95.5 s (cached Lean download faster than the
100–116 s of runs 52184241525 and 52240932246). The node runner exited 0
even though the stage was SIGTERM (`intake-candidate-claim.exit` = 0); the
Move 1 gate JSON FAIL is what failed step 5. Runner environment from the
artifact: 4 vCPU, 15 GiB RAM. The local VM has 4 vCPU and 7.9 GiB RAM.

### 1.2 Earlier attempt that hit the 7,200 s step timeout

Run 52240932246 (head `bcfdd33`, job `161549990017`, started 06:37:38Z, total
job 7,373 s). Stage log lines from the job log:

| Stage | Start (UTC) | Exit | Seconds |
|-------|-------------|------|---------|
| pin-canonical | 06:38:35 | 0 | 8.1 |
| pin-claim | — | 0 | 0.0 |
| toolchain | — | 0 | 0.0 |
| cache (`lake exe cache get`) | 06:38:43 | 0 | 95.2 |
| canonical (`lake build` statement module) | 06:40:15 | 0 | 7.9 |
| assemble (20 files) | 06:40:23 | 0 | ~0.1 |
| **claim** (`lake build Intake.Claim.Module` / claim module) | 06:40:27 | **SIGTERM** | **7,200.0** |
| f1 | — | — | not run (gate failed first) |
| exporter clone + build | — | — | 0 s, step skipped |
| candidate export | — | — | 0 s, step skipped |

Where the 7,343 s before the kill went: setup + checkout + tests 3 s; install
pinned Lean 54 s; foundation 111.4 s; **claim 7,200.0 s = 98.1 %**; patch is
applied inside the step between foundation and claim (under 1 s, no own log);
exporter and export never started. Runs 52240931047 (`2b18a2d`) and 52238825128
(`19396c0`, step 5 = 7,301 s) show the same pattern. Run 52256935337 adds a
third identical kill: step 5 7,296 s, claim SIGTERM at 7,200.0 s.

Run 52184241525 (head `4d2b6aa`, old one-job workflow): step 4 ran stages
`pin,toolchain,cache,canonical,assemble,claim,f1`:

| Stage | Seconds | Result |
|-------|---------|--------|
| pin-canonical | 8.1 | exit 0 |
| cache | 100.1 | exit 0 |
| canonical | 3.2 | exit 0 |
| claim | 7,200.0 | SIGTERM (cap) |
| f1 | 7,200.0 | SIGTERM (cap; it rebuilds the unfinished claim) |
| step total | 14,513 | claimed old `test "$RC" = 0` still passed; the Move 1 gate now catches this |
| next step: exporter + baseline export | 40 s, exit 1 | failed before any export; hash-check `printf` bug fixed later in `271072e` |

### 1.3 What the claim stage builds (new measurement, local)

Source tree: the pinned canonical repo at `aaf10926` (12,656 `.lean` files).
Import closure counted from the source files:

| Module | Repo modules in closure | Source bytes |
|--------|-------------------------|--------------|
| `IntegerMultBounds.MathlibTM2.Statement` (canonical) | 1 | small |
| `IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB` (last Move 2 target) | 124 | 17.2 MB |
| `IntegerMultBounds.MathlibTM2.Theorem` (the claim) | **5,365** | **129.4 MB** |

Local build of the 124-module `DataTraceB` closure (Move 2 artifacts, 4 vCPU
VM, `LEAN_NUM_THREADS=1`, lake child steps sequential): compiled 124 repo
modules, sum of printed compile times 1,212.5 s, wall 1,254 s
(09:37:25Z → 09:58:19Z), average 9.8 s per module.

Size-scaled **estimate** for the claim build: 1,212.5 s × (129.4 / 17.2) =
**9,120 s ≈ 2.5 h** sequential. This is an estimate, not a measurement. It
assumes the average compile time per source byte of the 5,365 modules equals
that of the 124 measured modules. The logged floor is >7,200 s (two kills at
the cap). The in-flight run will add one more point.

## 2. Budget arithmetic

Job limit: 360 min = 21,600 s (GitHub Actions hard limit is 6 h per job).
All values in seconds. "Envelope" means a hard cap set in the workflow or a
conservative bound; "estimate" means scaled from a measurement.

### 2.1 Current single job (why it does not fit)

| Stage | Measured / logged / estimate | Envelope |
|-------|------------------------------|----------|
| setup, checkout, gate tests | 2 (run 52256935337 steps 1–3) | 15 |
| install pinned Lean, cert-machine | 43–54 | 60 |
| foundation (pin/cache/canonical/assemble) | 95.5–116 | 120 |
| patch + hash checks | <1 | 5 |
| claim | floor >7,200; estimate 9,120 | 13,000 (if cap raised) |
| f1 | never reached with a complete claim; inner cap 7,200 | 7,200 |
| exporter clone + build | <40 observed in run 52184241525; 13 local | 300 |
| candidate export | never reached; isolated 146.8 MB / 18.2 s → ≈400 for 3.25 GB | 900 |
| Nanoda run | never reached; cap 18,000; isolated 5.2–6.5 s at 297 MiB | 18,000 |
| upload logs (export excluded) | tiny | 10 |
| **worst-case total** | | **> 39,500** |

Over the 21,600 s limit by more than 17,900 s. Even with every estimate small
(claim 9,120, f1 60, export 400, Nanoda 900) the total is about 11,000 s, but
that is a hope, not a plan: Nanoda alone is allowed 18,000 s by the workflow
and no logged run has reached it. The stages that must move out are **the
Nanoda check (and its export download)**, into a second job.

### 2.2 The plan: two jobs, each inside 360 min

Job B `intake-candidate-export` (cap 21,600 s). `LEAN_INTAKE_BUILD_SECONDS=13000`.

| Stage | Basis | Envelope |
|-------|-------|----------|
| setup, checkout, gate + handoff tests | 2 | 15 |
| install pinned Lean + cert-machine | 43–54 | 60 |
| foundation (pin,toolchain,cache,canonical,assemble) | 106–116 | 120 |
| patch + hash checks | <1 | 5 |
| claim: outer shell `timeout 13300`, inner cap 13,000; estimate 9,120; floor >7,200 | measured floor, estimate | 13,300 |
| f1: outer shell `timeout 3600` (inner 7,200) | never reached; expected short once claim oleans exist | 3,600 |
| exporter clone + build: shell `timeout 300` | 13–40 observed | 300 |
| candidate export: shell `timeout 900` | estimate ≈ 400 | 900 |
| hash + pack handoff (`issue85_handoff.py pack`) | 0.198 s at 147 MB → ≈5 s at 3.25 GB (630 MB/s) | 60 |
| upload artifact `issue85-candidate-export` (≈3.25 GB) | not measured | 900 |
| upload logs artifact (small) | tiny | 10 |
| **worst-case total** | | **19,270** |
| **margin to 21,600 s** | | **2,330 s (38.8 min)** |

Claim estimate 9,120 s sits 3,880 s below the 13,000 s cap. The largest claim
cap that still fits the same envelopes is 15,330 s; 13,000 was chosen to keep
the margin near 40 min.

Job C `nanoda-full-candidate-check` (cap 21,600 s, `needs: intake-candidate-export`).

| Stage | Basis | Envelope |
|-------|-------|----------|
| setup, checkout | 2 | 15 |
| download artifact `issue85-candidate-export` (≈3.25 GB) | not measured | 600 |
| verify handoff (sha256 + manifest + pinned values) | 0.233 s for 147 MB → ≈5.2 s at 3.25 GB | 60 |
| Nanoda clone + `cargo build --release --locked` | 18.56 s local (warm cargo cache) | 300 |
| Nanoda run: `timeout 18000s` on ≈3.25 GB export | not measured; isolated theorem 5.2–6.5 s at 297 MiB | 18,000 |
| summary + upload `issue85-full-replay-outcome` | tiny | 30 |
| **worst-case total** | | **19,005** |
| **margin to 21,600 s** | | **2,595 s (43.3 min)** |

Job C fits by construction: its only unbounded stage (Nanoda) is killed by its
own 18,000 s timeout, and the rest has 3,105 s of envelopes plus margin.

Assumption to check when the job first runs: artifact `issue85-candidate-export`
is about 3.25 GB, under the 10 GB per-artifact limit. Upload and download
times on the runner are unknown; they are covered by the 900 s and 600 s
envelopes, not measured.

### 2.3 If claim exceeds 13,000 s (contingency, not built)

`lake build` is incremental: each built module leaves an `.olean`. A resume
job would re-use `.lake` with `LEAN_INTAKE_KEEP=1`. This needs the `.lake`
build tree carried between jobs (Actions cache or a partial artifact). Its
size is unknown, so it is not part of the plan or of what was built here.
The 13,000 s cap fails closed (gate exits non-zero) and does not hang.

## 3. Split points and hashes

Pins live in `.github/issue85/full-export-handoff.json` (in the repo, so the
second job compares the artifact against values the artifact cannot change):

| Split point | Evidence | Value |
|-------------|----------|-------|
| before patch | `DataTraceB.lean` sha256 | `19368d255b5d4a426a343fc887e3ad904b42bc09dd2c2aa1d70e98cd2227968c` |
| patch | `0001-stage-source-trace-proof.patch` sha256 | `cc1c6d2e81642b1661f02058355e5fa3da6b7e4d53f627805b33b7f89ab9995c` |
| after patch | `DataTraceB.lean` sha256 | `84be5cacd91b4b64c165a2357dc5f366a47de74cd72febd75f5cbe65bc05c04f` |
| canonical source | `Statement.lean` sha256 (spec) | `fdefddb6fe2870e6c2c5f45dd4ac02ef93dee3171ebaaa86e3d059cf0a57c0d5` |
| claim source | `Theorem.lean` sha256 (spec) | `7ee3e902d945847952c14252c2e62dd4e09c2b2c3e7ed3788925835b95e3c1f5` |
| intake wrapper | `Intake/F1.lean` sha256 | `52cd51db386f5ad277aace0c444d57c49d9d4269a9190147c86ea36cc973de28` |
| foundation gate | `intake-foundation-gate.json` (exit, log, seconds of pin/cache/canonical) | copied into handoff, hashed in manifest |
| claim gate | `claim.exit` = 0, `claim.seconds`, `intake-candidate-claim-gate.json` | copied into handoff, hashed in manifest |
| f1 gate | `f1.exit` = 0, `f1.seconds`, `intake-candidate-f1-gate.json` | copied into handoff, hashed in manifest |
| export | `candidate.export` sha256 + bytes | recorded by `issue85_handoff.py pack` into `handoff-B.json` |
| toolchain / tools | `leanprover/lean4:v4.34.1` (`5045d005…`), lean4export `cacf989b…`, Nanoda `8de7e0c4…`, cert-machine `18025327…`, repo `aaf10926…` | pinned in the pins file and compared in job C |

Handoff mechanism (job B → job C):

1. Job B: after the export, `issue85_handoff.py pack` writes
   `full-replay-out/handoff-B.json` with schema
   `fcve.issue85.export-handoff.v1`: export path, sha256, bytes; all pins; the
   sha256 and bytes of each companion file (gate JSONs, stage exit/seconds,
   spec, assemble, pin, Intake.F1.lean, commit files).
2. Job B uploads artifact **`issue85-candidate-export`**: `candidate.export`,
   `handoff-B.json` and all companion files. It uploads the old
   `issue85-full-intake-replay` log artifact (without `*.export`) with
   `if: always()`.
3. Job C downloads the artifact and runs `issue85_handoff.py verify` with the
   pins file from the repository. It re-hashes the export and every companion,
   checks byte counts, schema, pin keys and pin values. Any mismatch or missing
   file exits 2 and stops the job before Nanoda starts. On PASS it writes
   `handoff-verify.json`.
4. Job C runs Nanoda only on the verified path `handoff-in/candidate.export`
   and uploads artifact **`issue85-full-replay-outcome`** (`summary.json`,
   `handoff-verify.json`, Nanoda log/config, commit files).

## 4. What was built and what was run

Files on branch `fcve/issue85-full-export-budget`:

- `.github/scripts/issue85_handoff.py` — `pack` and `verify`, fail-closed,
  standard library only.
- `.github/scripts/test_issue85_handoff.py` — 12 unit tests.
- `.github/issue85/full-export-handoff.json` — pinned values for job C.
- `.github/workflows/fcve-issue85-full-intake-replay.yml` — the existing
  workflow split into the two jobs above (extended, same steps and pins,
  raised claim cap, shell caps, handoff pack/verify, new artifact names).
- `reports/issue85-full-export-budget-dryrun.json` — dry-run record.

Checks run locally (cloud VM, 4 vCPU):

| Check | Result |
|-------|--------|
| `test_issue85_handoff.py` | 12 tests OK |
| `test_issue85_intake_gate.py` | 9 tests OK |
| dry run: pack + verify, real isolated `candidate.export` (146,794,891 B, sha256 `10ddbc69…`) | pack 0.198 s, verify 0.233 s, **PASS**, 38 checks |
| hash rate from verify | 630 MB/s; 3.25 GB verify estimate 5.2 s |
| negative control: flip 1 byte of export | exit 2, FAIL (`export_sha256_vs_manifest`) |
| negative control: alter one pin in manifest | exit 2, FAIL (`pin:source_sha256_after`) |
| negative control: export missing | exit 2, FAIL (`export_present`) |

The dry run proves the handoff artifact is intact and that tampering fails
closed. It used the 146.8 MB isolated export as a stand-in. The workflow was
not executed here (no push allowed; PyYAML was unavailable so the YAML was
not machine-parsed either), so job timing on the runner is not measured.

## 5. Measured vs unknown

Measured (logged on the runner):

- setup + checkout + gate tests 2 s; install pinned Lean 43–54 s.
- foundation 106–116 s (pin-canonical 8.1; cache 95.2–100.1; canonical 3.2–7.9).
- claim killed at 7,200.0 s three times (runs 52240932246, 52240931047 and
  52256935337, which ended failure at 10:31:22Z with steps 6–7 skipped); f1
  killed at 7,200.0 s once in the old one-job workflow (run 52184241525).
- old workflow died on the exporter step after 40 s, before any export.

Measured (local VM, not the runner):

- claim closure = 5,365 repo modules, 129.4 MB; `DataTraceB` closure = 124
  modules, 17.2 MB, built in 1,212.5 s compile time / 1,254 s wall, 9.8 s per
  module.
- isolated candidate export: 146,794,891 B in 18.2 s; Nanoda check 5.2–6.5 s.
- handoff pack 0.198 s, verify 0.233 s at 630 MB/s.
- lean4export build 13 s; Nanoda cargo build 18.56 s.

Not measured (unknown):

- real claim duration (estimate 9,120 s; floor >7,200 s; three kills at the
  7,200 s cap; never observed to finish).
- f1 duration after a complete claim.
- candidate rebuild after patch is inside claim; export time for ≈3.25 GB
  (estimate ≈400 s from linear scaling).
- Nanoda run time on the full export (cap 18,000 s).
- artifact upload/download time for ≈3.25 GB, and `.lake` size for a resume.

## 6. One next action

Wilson: push branch `fcve/issue85-full-export-budget` and dispatch
`fcve-issue85-full-intake-replay.yml` (workflow_dispatch on that branch, or
push the workflow commit to `fcve/issue85-full-intake-replay`). That runs
job B (claim cap 13,000 s) then job C (Nanoda cap 18,000 s) with the verified
handoff. Nothing was pushed from here.
