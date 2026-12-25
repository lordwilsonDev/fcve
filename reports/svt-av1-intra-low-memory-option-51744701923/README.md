# SVT-AV1 coefficient low-memory-release runtime option

Branch: `fcve/svt-av1-intra-memory` · SVT-AV1 revision `997cac9ccb55ca91e763019df61d89e5981a490e` · 4K 120-frame fixture, `--preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1`.

## Option and documentation

- Runtime option: `--low-memory-release 0|1` (SVT config key `low-memory-release`, API field `low_memory_release`), default `0`.
- Source transform: `.github/scripts/svt-av1-intra-coeff/apply_low_memory_option.py` (committed in `e6c44668aaaa3afb04a4793422dc756e0d946032`). The transform adds the option and patches SVT `Docs/Parameters.md` with the `LowMemoryRelease` table row and section, including savings, wall cost, cap result, default, and an example command.
- Option behavior: gates `svt_aom_intra_coeff_buffer_releasable()` in `pcs.c` on `scs->static_config.low_memory_release`; when off, early entropy-coding release, packetization release, and ensure are all disabled, so the default path is the accepted build path.
- Savings: sampled peak RSS falls about 81 MiB on the 4K fixture (80.6–82.1 MiB across runs).
- Wall cost: about +2% to +4% wall time versus accepted (Stage 1 +3.32%, Stage 2 +3.93%, this run +1.97%); user CPU is unchanged and system CPU rises from page faults.
- Cap: with the option on, the 260 MiB swap-off cap passes 3/3 on x86-64 and 3/3 on ARM64; the accepted build fails the cap on ARM64 (0/3) and does not pass reliably on x86-64.
- Output: IVF bytes and decoded-frame MD5 are byte-identical to upstream with the option on or off.

## Measurements (run 51744701923, x86-64, 4 alternating trials)

| Mode | Variant | Sampled peak RSS median | Wall median | Output equal |
|---|---|---:|---:|---|
| Option off | upstream | 266.143 MiB | 2.922 s | yes |
| Option off | accepted | 256.379 MiB | 2.897 s | yes |
| Option off | option candidate (default 0) | 256.838 MiB | 2.908 s | yes |
| Option on | upstream | 266.287 MiB | 2.916 s | yes |
| Option on | accepted | 256.607 MiB | 2.941 s | yes |
| Option on | option candidate (`--low-memory-release 1`) | 175.365 MiB | 2.999 s | yes |

- Option off decision: `log-slot-count-only` (no real drop; within noise). Option on drop vs accepted: **81.24 MiB** sampled peak; paired drops `[82232, 84176, 83300, 82328]` KiB; median wall delta **+0.0579 s (+1.97%)**; user CPU 10.29 s vs 10.275 s; system CPU 0.605 s vs 0.23 s.
- Stage 1 and Stage 2 measurements of the same release path: 174.986 MiB (+3.32% wall) and 176.309 MiB (+3.93% wall), both cap 3/3 on x86-64 and ARM64.

## Gate checks (run 51744701923, x86-64 and ARM64)

- `--help` shows `--low-memory-release  Release coefficient pages after entropy coding to cut peak RSS, default is 0 [0-1]`.
- 260 MiB swap-off cap with option on: x86-64 candidate **3/3** (accepted 0/3 in this run), ARM64 candidate **3/3** (accepted 0/3).
- Chaos gate: option off **pass**, option on **pass**, both architectures (20 result rows each including negative controls).
- Lifecycle regression: option off **passed**, option on **passed**, both architectures.
- Guard negative control: poisoned guarded build crashes with SIGSEGV (`-11`) on both architectures, proving the guard is on the release path; guarded build with option off passes the suites.
- 7-frame and 120-frame image suites: option off **pass** on both architectures; poisoned guard with option off **pass** on both architectures; exact IVF bytes and decoded-frame MD5 matched, 0 fail rows.

## Evidence pointers

- Option workflow: `.github/workflows/svt-av1-intra-low-memory-option.yml` (commit `e6c44668aaaa3afb04a4793422dc756e0d946032`).
- Run: https://github.com/lordwilsonDev/fcve/actions/runs/51744701923 — artifacts `svt-av1-intra-low-memory-option-x86-51744701923`, `svt-av1-intra-low-memory-option-gates-ubuntu-24.04-51744701923`, `svt-av1-intra-low-memory-option-gates-ubuntu-24.04-arm-51744701923` (raw logs, patches, trials, suites, cap rows).
- Compact summary: `measure-summary.json`, `gates-summary.json`.
