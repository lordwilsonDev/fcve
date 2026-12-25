# SVT-AV1 single-PCS ordering attempt

Branch: `fcve/svt-av1-intra-memory` · SVT-AV1 revision `997cac9ccb55ca91e763019df61d89e5981a490e` · 4K 120-frame fixture, `--preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1`.

## Question and change

The 81 MiB gap exists because two coefficient-buffer backings are alive at peak. This attempt did not add early release. It limited the all-intra lp2 parent PCS pool, child PCS pool, and `enc_dec_pool` init count to 1 so only one backing can exist at a time, and measured live PCS/backing counts at sampled peak. Transform: `.github/scripts/svt-av1-intra-coeff/apply_order_one_pcs.py`; trace hooks: `patch_pcs_trace.py`; RSS sampler/trace parser: `run_pcs_trace.py`.

## PCS count at peak (PCS trace, run 51746069847)

| Variant | Peak RSS | Parent PCS alive | Child PCS alive (max) | EncDecSet/coeff wrapper alive (max) | Coeff backings alive | Output IVF SHA-256 |
|---|---:|---:|---:|---:|---:|---|
| Accepted | 256.59 MiB | 5 | 2 (2) | 2 (2) | 2 | `421cf6c8…4619e` |
| Single-PCS ordered | 157.05 MiB | 1 | 1 (1) | 1 (1) | 1 | `421cf6c8…4619e` |

Trace event count: 725 accepted, 723 ordered. Trace run wall: 3.41 s accepted, 4.72 s ordered. Both outputs are byte-identical to the accepted reference.

## Peak and wall vs accepted (run 51746069847, 4 alternating trials)

| Variant | Sampled peak RSS median (range) | Wall median (range) | Outputs equal |
|---|---:|---:|---|
| Upstream | 266.129 MiB (265.727–266.270) | 3.404 s (3.369–3.770) | yes |
| Accepted | 256.988 MiB (256.402–257.227) | 3.394 s (3.352–3.954) | yes |
| Single-PCS ordered | 157.230 MiB (157.133–157.277) | 4.688 s (4.677–4.800) | yes |

Paired sampled-peak drop: **99.76 MiB** median (`[101520, 102328, 102108, 102348]` KiB). Median wall delta: **+1.294 s (+38.1%)**. Decision: `log-throughput-regression`; `throughput_holds: false`. It misses the 1% wall budget by a wide margin.

## Same guards and gates (run 51744897297, both architectures)

- Chaos gate: pass on x86-64 and ARM64 (6 pass rows each, negative controls executed).
- Lifecycle regression: passed on x86-64 and ARM64; candidate and accepted output hashes matched.
- 260 MiB swap-off cap: ordered candidate 3/3 on x86-64 and 3/3 on ARM64; accepted 1/3 on x86-64 and 0/3 on ARM64.
- 7-frame and 120-frame image suites: quality pass on both architectures (105 pass rows, 0 fail rows per suite); exact IVF bytes and decoded-frame MD5 matched. Every workload encoded slower with the ordered build, consistent with the serialized pipeline.

## Why ordering cannot get both

The release order is not the only constraint: the next frame cannot start until the previous PCS is released. With one parent PCS, one child PCS, and one EncDecSet, frame N+1's `svt_get_empty_object` waits for frame N's release in Packetization (after RC/EC completion). This removes pipeline overlap between frame N Packetization/RC and frame N+1 MD/EC. The trace shows frame 116 `ENC_DEC_PUT`/`CHILD_PCS_PUT` before frame 117 `ENC_DEC_GET`/`CHILD_PCS_GET`; the gap is small per pair but repeats each frame and accumulates to +38% wall time. Dropping to one backing therefore trades the 81–100 MiB peak drop for a full-pipeline stall. Correctness and cap gates pass, but the wall acceptance fails; this variant is not promoted.

## Evidence pointers

- Ordering workflow: `.github/workflows/svt-av1-intra-pcs-order.yml`; measurement run (fixed trace build): https://github.com/lordwilsonDev/fcve/actions/runs/51746069847 (artifact `svt-av1-intra-pcs-order-x86-51746069847`).
- Gate run: https://github.com/lordwilsonDev/fcve/actions/runs/51744897297 (artifacts `svt-av1-intra-pcs-order-gates-ubuntu-24.04-51744897297` and `-arm-...`).
- Trace fix commit: `d2ade7b508bcac45c1b1e280504cf636b550d69e`; ordering transform/workflow commit: `144fdd93336c2270a3b03312a9a8136b53e4a698`.
