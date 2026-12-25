# SVT-AV1 all-intra coefficient-buffer experiment

Branch: `fcve/svt-av1-intra-memory` · SVT-AV1 revision `997cac9ccb55ca91e763019df61d89e5981a490e` · 4K 120-frame fixture, `--preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1`.

## Hypothesis (stated before the change)

The touched allocation is the rank-2 50,135,040-byte PCS `quantized_coeff_pool` buffer in `enc_dec_pool`. If the second copy is truly idle, releasing its backing when the PCS no longer needs it should lower sampled peak RSS by roughly 48 MiB or more without changing bytes or frames. The hypothesis is wrong if sampled peak RSS does not repeat above baseline variation, output bytes/frames differ, or throughput drops materially. The encoder could break if a PCS still reads coefficients after release, if end-of-stream cleanup frees the same backing twice, or if MD reuses a wrapper whose backing was released too early.

## Lifetime check

- `enc_dec_pool` contains two `EncDecSet` wrappers with distinct 50,135,040-byte `SvtPicBufDescPool` backing allocations at `0x7f72443f9040` and `0x7f7240647040`. The idle copy is a real second allocation, not an alias.
- The pool count is 2 for all-intra lp2 (`enc_handle.c:554`). PicMgr checks out a wrapper and increments its live count; the wrapper is active through MD/EC. Packetization releases the wrapper only at `packetization_process.c:907`; no coefficient use was found after MD/EC. No inter-frame caller shares this pool path.
- All modes share the `EncDecSet` path, so the change is gated by `svt_aom_intra_coeff_buffer_releasable(scs)`: `allintra && ALL_INTRA && lp == 2 && !avif && !recon_enabled`.

## Change

One candidate: `svt-aom-pic-buf-desc-pool` gains `ensure_backing` and `release_backing` helpers and saves the fixed-layout init data. PicMgr ensures backing at checkout. Packetization releases the backing just before it releases `enc_dec_wrapper`. The destructor remains idempotent and frees any remaining backing. Source transformation is in `.github/scripts/svt-av1-intra-coeff/apply_candidate.py`; patches are retained in the `svt-av1-intra-coeff-51727241874` workflow artifact.

## Correctness checks

- Existing chaos gate ran first and passed all 6 patterns (`flat`, `broadcast-bars`, `gradient`, `checkerboard`, `fine-grain`, `colored-shapes`). Negative controls (missing output, truncation, wrong frame count, wrong pixels, timeout) ran per encode; the intact control passed. See `chaos-gate.log`.
- Focused lifecycle regression test `lifecycle_test.py` passed all phases: `boundary-7` (shortest input across the old stall), `reuse-48` (repeated reuse), `eos-cleanup-7` (`MALLOC_CHECK_=3`), and `inter-control-7` (gated mode control). Candidate output hashes matched accepted in every phase. See `lifecycle-regression.json`.

## x86-64 measurements (4 trials, alternating order)

`x86-trials.tsv` has every trial row. Memory values are KiB; wall time is seconds.

| Trial | Variant | Sampled peak RSS | `/usr/bin/time` max RSS | Wall | User | Sys |
|---:|---|---:|---:|---:|---:|---:|
| 1 | upstream | 272984 | 272744 | 2.946331 | 10.46 | 0.25 |
| 1 | accepted | 262596 | 262904 | 2.950926 | 10.42 | 0.23 |
| 1 | candidate | 185100 | 186616 | 3.042624 | 10.40 | 0.63 |
| 2 | candidate | 184780 | 185144 | 3.075172 | 10.28 | 0.63 |
| 2 | accepted | 263052 | 263168 | 2.958209 | 10.38 | 0.23 |
| 2 | upstream | 271388 | 272676 | 2.945228 | 10.39 | 0.24 |
| 3 | upstream | 273076 | 272924 | 2.918572 | 10.33 | 0.22 |
| 3 | accepted | 263068 | 263008 | 3.027537 | 10.44 | 0.19 |
| 3 | candidate | 185632 | 186544 | 3.099271 | 10.34 | 0.63 |
| 4 | candidate | 179552 | 186028 | 3.043497 | 10.39 | 0.61 |
| 4 | accepted | 262244 | 262616 | 2.923645 | 10.28 | 0.23 |
| 4 | upstream | 272412 | 272392 | 2.926642 | 10.35 | 0.22 |

Medians and ranges (`x86-outcomes.json`):

| Variant | Sampled peak RSS median (range) | max RSS median (range) | Wall median (range) |
|---|---:|---:|---:|
| upstream | 266.307 MiB (265.027–266.676) | 266.318 MiB (266.008–266.527) | 2.936 s (2.919–2.946) |
| accepted | 256.664 MiB (256.098–256.902) | 256.793 MiB (256.461–257.000) | 2.955 s (2.924–3.028) |
| candidate | 180.605 MiB (175.344–181.281) | 181.920 MiB (180.805–182.242) | 3.059 s (3.043–3.099) |

Incremental candidate vs accepted: sampled-peak median drop **76.06 MiB**, paired drops `[77496, 78272, 77436, 82692]` KiB (every candidate trial is below the accepted minimum); median max-RSS drop **76,670 KiB (74.87 MiB)**; median wall delta **+0.105 s (~3.5%)**, under the 5% threshold; user CPU unchanged (10.365 s vs 10.40 s median). All outputs equal upstream reference IVF SHA-256 `421cf6c83707ef1c7e27d6a1ed23b197a47956369be607451ab7d2a66654819e` and frame-MD5 `51513a1e70dfe6c789e8be47b8095c7943f8ec694e6f1727d93726f5c7f7d96c`. Decision: **promote**. The drop is far above 2 MiB, so it is not slot-count-only.

## Promotion checks

- 7-frame and 120-frame image suites passed on x86-64 and ARM64 in run `51728404845` (35 inputs = 6 synthetic patterns + 29 provided images, 3 repeats; each suite 105 pass rows, 210 chaos-control rows, 0 fail rows; exact IVF bytes and decoded-frame MD5 set matched). Concise results: `promotion/suites-summary.json`. Full suite results are in the run artifacts `svt-av1-intra-coeff-promotion-ubuntu-24.04-51728404845` and `svt-av1-intra-coeff-promotion-ubuntu-24.04-arm-51728404845`.
- 4K 120-frame physical cap test at 260 MiB with swap off (`MemorySwapMax=0`) passed in run `51730879558` after fixing a validation bug that read `systemctl show` after systemd unloaded successful units: the script now reads the inside-cgroup start snapshot. Results: `promotion/cap-x86-summary.json` and `promotion/cap-arm-summary.json`.
  - x86-64: candidate 3/3 pass, cgroup peak 201.05–201.40 MB, max RSS 177,908–184,024 KiB; accepted 3/3 pass but touched the 272,629,760-byte cap exactly (max RSS 262,796–262,908 KiB).
  - ARM64: candidate 3/3 pass, cgroup peak 198.16–198.19 MB, max RSS 173,076–173,156 KiB; accepted was OOM-killed 3/3.
  - Candidate outputs matched the same reference IVF/frame-MD5 hashes on both architectures.

## Next bottleneck in the new profile

The candidate trace run `51728714243` (raw log is the `svt-av1-intra-coeff-trace` workflow artifact, not committed) sampled peak RSS 180.055 MiB (`/usr/bin/time` max RSS 184,888 KiB) and still found two 47.8125 MiB coefficient backings alive at peak. Raw events show the first backing allocated at 196.773647 s and the second at 196.793013 s, while the first is freed only at 196.813901 s in `packetization_k`; the sampled peak falls in that ~20 ms overlap window because release happens just before the wrapper release at the end of Packetization. The next experiment should release the coefficient backing earlier (at the end of MD/EC or at Packetization entry) instead of just before `svt_release_object(enc_dec_wrapper)`. Other large live allocations at peak (`trace/peak-top20.tsv`, `trace/summary.md`): two 14.941 MiB PCS largest-coding-unit buffers, two 13.566 MiB recon buffers, three never-checked-out 13.566 MiB reference buffers (untouched; earlier slot cuts on these moved peak by ≤0.2 MiB), five 8.859 MiB `input_y8b` buffers, two 7.471 MiB PCS buffers, and four 4.430 MiB input buffers.

## Evidence pointers

- x86 experiment run (4 trials, lifecycle, chaos): https://github.com/lordwilsonDev/fcve/actions/runs/51727241874 — artifact `svt-av1-intra-coeff-51727241874` (includes raw tests and patches; the previous 28 MB raw trace log is not in git and remains only in the `svt-av1-intra-allocation-trace` artifact from run `51724386601`).
- Promotion suites run: https://github.com/lordwilsonDev/fcve/actions/runs/51728404845; corrected cap-only run: https://github.com/lordwilsonDev/fcve/actions/runs/51730879558.
- Candidate allocation trace run (new profile): https://github.com/lordwilsonDev/fcve/actions/runs/51728714243 — artifact `svt-av1-intra-coeff-trace`; raw 38 MB log stays in the artifact only.
