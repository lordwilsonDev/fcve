# SVT-AV1 all-intra memory work — closing report

Branch `fcve/svt-av1-intra-memory` · SVT-AV1 `997cac9ccb55ca91e763019df61d89e5981a490e` · 4K 120-frame fixture, `--preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1`.

## What was tried

1. **Early coefficient release (accepted path):** release/madvise the 47.8 MiB `quantized_coeff_pool` backing during entropy coding. Stage 1 measured 174.986 MiB (+3.32% wall); Stage 2 measured 176.309 MiB (+3.93% wall). Both passed the 260 MiB cap 3/3 on x86-64 and ARM64.
2. **Alternative release variants:** free/reuse/madvise comparison found ~1,687 page faults per frame on the release path. The `sb` variant held at +12.02% wall. Free and reuse do not avoid the fault cost; the 81 MiB peak drop and the 2–4% wall cost are one trade.
3. **Single-PCS ordering (no early release):** set parent PCS, child PCS, and `enc_dec_pool` init counts to 1 for all-intra lp2. This removed the second backing but serialized the pipeline. Not promoted.
4. **Runtime switch:** put the coefficient madvise release behind `--low-memory-release 1`, default `0`. Promoted as an option.

## What is promoted

- **Option:** `--low-memory-release 0|1` (config key `low-memory-release`, API field `low_memory_release`), default `0`. With the option off, the encoder matches the accepted build.
- **Documentation in SVT:** `apply_low_memory_option.py` patches `Docs/Parameters.md` with the `LowMemoryRelease` row and section. Local Mac how-to: [`docs/low-memory-release.md`](../../docs/low-memory-release.md).
- **Commits:** transform and workflow `e6c44668aaaa3afb04a4793422dc756e0d946032`; promotion report `9cc2709b1d9d5ee6427d23fd5d33006a9f17c5bf`.
- **Option report:** [`reports/svt-av1-intra-low-memory-option-51744701923/README.md`](../svt-av1-intra-low-memory-option-51744701923/README.md).

## Measured numbers and ranges

| Variant | Sampled peak RSS (median, range) | Wall time (median, range) | Notes |
|---|---|---|---|
| Upstream | 266.29 MiB (266.18–266.39) | 2.916 s (2.863–2.944) | Option-on run |
| Accepted | 256.61 MiB (256.11–257.23) | 2.941 s (2.897–3.348) | Option-on run |
| Option on | **175.37 MiB (174.94–176.63)** | **2.999 s (2.991–3.075)** | 4 alternating trials; outputs byte-identical |
| Option off | 256.84 MiB (256.38–257.12) | 2.908 s (2.900–3.003) | Same as accepted within noise |
| Single-PCS ordered | 157.23 MiB (157.13–157.28) | 4.688 s (4.677–4.800) | Fails wall budget; outputs byte-identical |
| Accepted (ordering run) | 256.99 MiB (256.40–257.23) | 3.394 s (3.352–3.954) | 4 alternating trials |

- **Option saving vs accepted:** median **81.24 MiB** sampled peak; paired drops 80.3–82.2 MiB (median 81.24). Wall cost: +1.97% in the option run, +3.32% Stage 1, +3.93% Stage 2 (about 2–4%). User CPU is unchanged; system CPU rises from 0.23 s to 0.605 s because of page faults.
- **Cap with option on:** 260 MiB swap-off cap passes **3/3 on x86-64 and 3/3 on ARM64**. Accepted fails on ARM64 0/3; x86-64 accepted passed 0/3 in the option run, 1/3 in the ordering run.
- **Gates for option:** output IVF bytes and decoded-frame MD5 equal upstream with option on and off; chaos and lifecycle pass both ways on both architectures; guard negative control crashes with SIGSEGV (`-11`) on both; 7- and 120-frame image suites pass on both architectures with 0 fail rows.
- **Ordering trace:** accepted parent PCS 5, child PCS 2, coefficient backings 2 at peak (256.59 MiB); ordered parent PCS 1, child PCS 1, coefficient backing 1 (157.05 MiB). Same IVF SHA-256.

## What failed and why

- **Single-PCS ordering:** peak drop 99.76 MiB, but wall rose **+38.1%** (+1.294 s) and it failed the 1% budget. The trace shows frame N+1 `ENC_DEC_GET`/`CHILD_PCS_GET` waits for frame N `ENC_DEC_PUT`/`CHILD_PCS_PUT` in Packetization. With one wrapper per pool, frame N+1 MD/EC cannot overlap frame N Packetization/RC; the pipeline loses its frame overlap and stalls every frame. Quality, chaos, lifecycle, cap (3/3 both) and image suites passed, but it is not promoted. Do not repeat this ordering.
- **Release-path wall cost:** every freed page is faulted back in the next frame (~1,687 faults/frame). That is the source of both the 81 MiB saving and the 2–4% wall cost; it cannot be tuned away on the madvise path.
- `mip` buffers, `recon_pic`, and reference buffers were left alone in this line of work. No `mip` change was made.

## What to try next, if anyone picks this up

- **Last known lead: the `mip` pair in PCS.** Two PCS `mip` mode-info arrays, allocated in `pcs.c` (`EB_CALLOC_ARRAY(object_ptr->mip, ...)`), are each about 7.47 MiB, about **15 MiB for the pair**, and both are alive at peak. This is the last known non-coefficient lead of that size. It is not worth another run until someone needs those 15 MiB.
- Do not retry the release path or single-PCS ordering unless the requirements change (for example, a much lower memory cap or a new way to keep pipeline overlap).

## Evidence pointers

- Option run: https://github.com/lordwilsonDev/fcve/actions/runs/51744701923 — artifacts `svt-av1-intra-low-memory-option-x86-51744701923`, `svt-av1-intra-low-memory-option-gates-ubuntu-24.04-51744701923`, `svt-av1-intra-low-memory-option-gates-ubuntu-24.04-arm-51744701923`.
- Ordering measure run: https://github.com/lordwilsonDev/fcve/actions/runs/51746069847 — artifact `svt-av1-intra-pcs-order-x86-51746069847`. Gate run: https://github.com/lordwilsonDev/fcve/actions/runs/51744897297.
- Ordering report: [`reports/svt-av1-intra-pcs-order-51746069847/README.md`](../svt-av1-intra-pcs-order-51746069847/README.md).
