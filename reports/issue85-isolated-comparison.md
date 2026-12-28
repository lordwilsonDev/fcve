# Issue 85 — isolated theorem comparison, baseline vs candidate, with negative control

Date: 2026-12-28 (UTC). Author: Buffy (Freebuff), night task. Branch: `fcve/issue85-isolated-comparison` (local branch off `fcve/issue85-full-intake-replay` at `271072e`; not pushed, nothing published, nothing merged). Status: measured in one local Linux sandbox; isolated theorem only.

## 1. What was measured, and what was not

Measured: the one theorem `IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace` from `platypii/integer-mult-bounds-lean` at commit `aaf10926643826a69f868f7e0694cc34cad25060`, exported alone (the theorem plus its dependency closure), checked by one pinned Nanoda binary under one recorded configuration. Baseline (original source) and candidate (candidate patch applied) were both built and exported in the same work folder, then checked with the same binary, the same config keys, the same address-space cap and the same timeout.

Not measured here: the full ~3.25 GB export from the full-intake replay on `cert-machine`. That run (GitHub run 52256935337, branch `fcve/issue85-full-intake-replay`) was running while this measurement was made, and it was not touched. Its result is still unknown.

## 2. Configuration (same for both sides)

| Item | Value |
| --- | --- |
| Lean | `v4.34.1`, commit `5045d0056413266e57c625dcd7c365b10e377c52` (installed with elan into the work folder) |
| Target repo / commit | `platypii/integer-mult-bounds-lean` @ `aaf10926643826a69f868f7e0694cc34cad25060` |
| Exporter | `lean4export` @ `cacf989bd75f608700820f6afc595f32e7a99a4d`, Lean v4.34.1 |
| Export command | `lake env lean4export IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB -- IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace` |
| Checker | `nanoda_bin` from `ammkrn/nanoda_lib` @ `8de7e0c4ed3052745a7f8725164efd9e76d84c56` (issue #85 commit), built with `cargo build --release --locked --bin nanoda_bin`; binary SHA-256 `4dec33e0eaaf7de2c0ea37428ba40c8dbef0f2d89f6fc7fbc4e826bd5d9604ec` |
| Config | keys from `fcve-issue85-same-master-ab.yml`: `permitted_axioms: [propext, Quot.sound, Classical.choice]`, `unpermitted_axiom_hard_error: false`, `num_threads: 1`, `stack_size_bytes: 1073741824`, `nat_extension: true`, `string_extension: true`, `print_success_message: true`, `print_axioms: false`, `use_stdin: false`. Shared-keys SHA-256 `0fee9341554e8a32d20e145f7ebf9fcb81cb9831ef7edeca0a6b414bc77bb6bd`. The two config files differ only in `export_file_path`. |
| Limits | address space cap (RLIMIT_AS) 8192 MiB, timeout 240 s |
| Scope | the single target theorem and the declarations its export contains |
| Candidate patch | `.github/issue85/0001-stage-source-trace-proof.patch` (the same patch the running full-intake replay applies); SHA-256 `cc1c6d2e81642b1661f02058355e5fa3da6b7e4d53f627805b33b7f89ab9995c`. It adds one private helper theorem `fseq_stageWithSourceOps` and does not touch the target theorem's statement text. |
| Source before / after | `19368d255b5d4a426a343fc887e3ad904b42bc09dd2c2aa1d70e98cd2227968c` (matches the recorded baseline source) / `84be5cacd91b4b64c165a2357dc5f366a47de74cd72febd75f5cbe65bc05c04f` (matches the source hash the full-intake workflow asserts) |
| Machine | x86_64 Linux, 4 CPUs, 7936 MiB RAM, 0 swap (this sandbox VM) |

## 3. Exports

| Side | Export bytes | Export SHA-256 | Declaration records | Export wall (s) | Target type hash (structural) | Axioms named in export |
| --- | ---: | --- | ---: | ---: | --- | --- |
| Baseline | 146,791,237 | `4dc994d756470a35990a15e37d63bc7775f77514fb630788ea36031b20f8383b` | 10,878 | 26.782 | `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715` | propext, Quot.sound, Classical.choice |
| Candidate | 146,794,891 (+3,654) | `10ddbc697408f04ee32061ce2016be5a18435ae3abbff1254c05802e1a9cee6f` | 10,878 | 18.225 | `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715` | propext, Quot.sound, Classical.choice |

Both hashes equal the hashes recorded in earlier FCVE runs (baseline `4dc994…` from the isolated export run and candidate `10ddbc69…` from the repeat candidate run). The exports were rebuilt from scratch here and came out byte-identical to those earlier artifacts. In both exports the target theorem appears once and is the final record. Export wall time is one observation per side (candidate exported after a rebuild of only `DataTraceB`); it is not a controlled speed comparison.

## 4. Checker measurements (same binary, config, cap 8192 MiB, timeout 240 s)

Peak RSS comes from `os.wait4` `ru_maxrss` (KiB). Wall time is monotonic time around the child. Two runs, same inputs and configuration.

| Run | Side | Exit | Outcome | Wall (s) | Peak RSS (KiB) | Peak RSS (MiB) | Checker output |
| --- | --- | ---: | --- | ---: | ---: | ---: | --- |
| 1 | Baseline | -9 | killed by SIGKILL, no diagnostic (resource abort; not a proof verdict) | 81.311 | 5,609,340 | 5,477.87 | (empty log) |
| 1 | Candidate | 0 | ACCEPTED | 5.235 | 303,748 | 296.63 | `Checked 11766 declarations with no errors` |
| 2 | Baseline | -9 | killed by SIGKILL, no diagnostic (resource abort; not a proof verdict) | 96.129 | 5,627,648 | 5,495.75 | (empty log) |
| 2 | Candidate | 0 | ACCEPTED | 6.523 | 304,868 | 297.72 | `Checked 11766 declarations with no errors` |

Reading: on this 8 GB VM the baseline did not finish. It was killed by signal 9 after reaching 5.35–5.37 GiB peak RSS, with no checker output. The 8 GiB address-space cap was not the limit that fired here; physical memory was. Earlier runner logs show the same baseline ending in a resource abort at about 6.3 GiB RSS under the same 8 GiB cap. In both cases the baseline produces no accept and no reject. The candidate is accepted, 11,766 declarations, about 297 MiB peak RSS. The measured drop is from "aborted at ≥5.35 GiB" to "accepted at 297 MiB", so there is no baseline accepted-run time to compare with; this is not a speedup claim.

## 5. Theorem type text, verbatim from both sides

The text below is copied character for character from each `DataTraceB.lean`, starting at `theorem stage_source_trace (` and ending just before ` := by`.

Baseline (`DataTraceB.before.lean`):

```lean
theorem stage_source_trace (F : FrameAssignment) (n : Nat) :
    fseq (.inl (.x n)) (stage F) =
      fseq (.inl (.x n)) (opBlocks (dagB.vNow planB) F.source).flatten ++
      fseq (.inl (.x n)) (opBlocks (dagB.vLate planB) F.source).flatten ++
      fseq (.inl (.x n))
        (opBlocks (dagB.vNow planB ++ dagB.vLate planB ++ dagB.opsFirst planB ++
          dagB.opsRest planB).reverse (fun _ => 1)).flatten
```

Candidate (`DataTraceB.candidate.lean`):

```lean
theorem stage_source_trace (F : FrameAssignment) (n : Nat) :
    fseq (.inl (.x n)) (stage F) =
      fseq (.inl (.x n)) (opBlocks (dagB.vNow planB) F.source).flatten ++
      fseq (.inl (.x n)) (opBlocks (dagB.vLate planB) F.source).flatten ++
      fseq (.inl (.x n))
        (opBlocks (dagB.vNow planB ++ dagB.vLate planB ++ dagB.opsFirst planB ++
          dagB.opsRest planB).reverse (fun _ => 1)).flatten
```

Comparison result: equal, character by character. Both texts are 410 characters; SHA-256 of the text is `bd4fdf9e15825483958eb649fddf959cd7f3892cdc2c913102765bff09b21296` on both sides; first differing index: none. Independent of the source text, the structural hash of the target type read from the two export files is also equal (`d4aedcc8…` above). A change to the statement could not pass as a change to the proof.

## 6. Negative control (run before the measurement is accepted)

Mutation: copy `candidate.export` byte for byte, then in the final target-theorem record replace the proof value with the theorem's own type expression (a wrong proof body). All other bytes are identical. Statement unchanged: the target type hash in the mutated export is still `d4aedcc8…`.

| Item | Value |
| --- | --- |
| Control export | 146,794,891 bytes, SHA-256 `6138a3826aafa1dbb54d7cd939f622d4eee556a205c272b8d6e0ab80f4925db4` |
| Checker | same `nanoda_bin`, same config keys, same cap and timeout |
| Exit code | 101 (non-zero) |
| Output, verbatim | `thread 'thread_0' (29202) panicked at src/tc.rs:985:71:` / `assertion failed: self.def_eq(u, v)` / `note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace` |
| Wall / peak RSS | 5.144 s / 317,576 KiB |
| Result | REJECTED. The control did not pass, so the measurement stands. (If the checker had exited 0 on this file, the harness would print `CONTROL_PASSED_MEASUREMENT_DISCARDED`, exit 2, and discard the numbers.) |

The rejection is a type/equality diagnostic from the checker, not a timeout and not a resource failure.

## 7. Verdict

Under the recorded configuration, for the isolated theorem `stage_source_trace`: the baseline export is not accepted by the checker here (resource kill at 5.35 GiB RSS on an 8 GB VM, no verdict); the candidate export is accepted (exit 0, 11,766 declarations, ~297 MiB peak RSS, 5.2–6.5 s). The theorem statement text is identical character for character, and the export type hash is equal. The negative control with a wrong proof body was rejected with exit 101 and `assertion failed: self.def_eq(u, v)`.

Still unknown: the full export (about 3.25 GB, full-intake replay, GitHub run 52256935337 on `fcve/issue85-full-intake-replay`). Nothing here says anything about that run, about dependent theorems, or about other checkers. This is one isolated theorem, one machine, two runs per side.

## 8. Reproduce

```bash
# work folder: issue85-isolated (Lean 4.34.1 via elan in ./elan, target at pinned commit, nanoda pinned build)
# 1. build +DataTraceB:olean and lean4export (cacf989); export baseline (source sha 19368d25...)
lake env lean4export IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB -- \
  IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace > baseline.export
# 2. git apply .github/issue85/0001-stage-source-trace-proof.patch; rebuild +...DataTraceB:olean; export candidate
# 3. compare (this branch)
python3 .github/scripts/issue85_isolated_compare.py \
  --baseline-export out/baseline.export --candidate-export out/candidate.export \
  --baseline-source out/DataTraceB.before.lean --candidate-source out/DataTraceB.candidate.lean \
  --nanoda nanoda/target/release/nanoda_bin --out-dir out/compare \
  --cap-mib 8192 --timeout-seconds 240 \
  --lean-version 4.34.1 --lean-commit 5045d0056413266e57c625dcd7c365b10e377c52 \
  --nanoda-commit 8de7e0c4ed3052745a7f8725164efd9e76d84c56 \
  --exporter-commit cacf989bd75f608700820f6afc595f32e7a99a4d \
  --target-commit aaf10926643826a69f868f7e0694cc34cad25060 \
  --candidate-patch .github/issue85/0001-stage-source-trace-proof.patch \
  --export-command "lake env lean4export IntegerMultBounds.MathlibTM2.M8.Global.DataTraceB -- IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace"
```

Raw result files from the two runs are stored beside this report as `issue85-isolated-comparison-results-run1.json` and `issue85-isolated-comparison-results-run2.json`. Large artifacts (exports, control export, checker logs) stay in the sandbox work folder `issue85-isolated/out/`; they are not committed. The harness script reuses the config keys and `ulimit -v` pattern of `fcve-issue85-same-master-ab.yml`, the ill-typed export mutation shape of `issue85-adversarial.py`, and the statement extraction of the generalized-proof-repeat workflow.
