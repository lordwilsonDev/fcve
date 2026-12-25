# SVT-AV1 all-intra allocation trace snapshot

- Peak RSS (sampled): 257.473 MiB (263652 KiB)
- Peak RSS (/usr/bin/time maxrss): 263460 KiB
- Peak time offset: 5.300548 s
- Alive allocations at peak: 7853 (325.554 MiB of EB allocations)
- Total allocation events: 7986; raw trace events: 156130; unmatched frees: 0

## Top 20 allocations alive at peak

| # | Size (MiB) | Kind | Category | Alloc stage | Alloc function / location | Last stage used | Holder at peak |
|---:|---:|---|---|---|---|---|---|
| 1 | 47.812 | EB_MALLOC_ALIGNED | coeff | init | svt_pic_buf_desc_pool_build (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:391 (discriminator 2)) | PicMgr (pool_handoff) | PicMgr |
| 2 | 47.812 | EB_MALLOC_ALIGNED | coeff | init | svt_pic_buf_desc_pool_build (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:391 (discriminator 2)) | Packetization (pool_handoff) | idle in pool |
| 3 | 14.941 | EB_MALLOC | picture_control_set | init | svt_aom_largest_coding_unit_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/coding_unit.c:114 (discriminator 1)) | PicMgr (pool_handoff) | PicMgr |
| 4 | 14.941 | EB_MALLOC | picture_control_set | init | svt_aom_largest_coding_unit_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/coding_unit.c:114 (discriminator 1)) | Packetization (pool_handoff) | idle in pool |
| 5 | 13.566 | EB_CALLOC_ALIGNED | recon | init | svt_recon_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:518 (discriminator 2)) | PicMgr (pool_handoff) | PicMgr |
| 6 | 13.566 | EB_CALLOC_ALIGNED | recon | init | svt_recon_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:518 (discriminator 2)) | Packetization (pool_handoff) | idle in pool |
| 7 | 13.566 | EB_MALLOC_ALIGNED | reference | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | never used (pool_idle) | idle in pool (never checked out) |
| 8 | 13.566 | EB_MALLOC_ALIGNED | reference | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | never used (pool_idle) | idle in pool (never checked out) |
| 9 | 13.566 | EB_MALLOC_ALIGNED | reference | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | never used (pool_idle) | idle in pool (never checked out) |
| 10 | 8.859 | EB_MALLOC_ALIGNED | input_y8b | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | app (pool_handoff) | app |
| 11 | 8.859 | EB_MALLOC_ALIGNED | input_y8b | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | app (pool_handoff) | app |
| 12 | 8.859 | EB_MALLOC_ALIGNED | input_y8b | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | app (pool_handoff) | app |
| 13 | 8.859 | EB_MALLOC_ALIGNED | input_y8b | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | app (pool_handoff) | app |
| 14 | 8.859 | EB_MALLOC_ALIGNED | input_y8b | init | svt_picture_buffer_desc_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:358 (discriminator 2)) | InitRC (pool_handoff) | idle in pool |
| 15 | 7.471 | EB_CALLOC | picture_control_set | init | picture_control_set_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pcs.c:1081 (discriminator 2)) | PicMgr (pool_handoff) | PicMgr |
| 16 | 7.471 | EB_CALLOC | picture_control_set | init | picture_control_set_ctor (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pcs.c:1081 (discriminator 2)) | Packetization (pool_handoff) | idle in pool |
| 17 | 4.430 | EB_MALLOC_ALIGNED | input_buffer | init | svt_picture_buffer_desc_ctor_noy8b (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:118 (discriminator 2)) | app (pool_handoff) | app |
| 18 | 4.430 | EB_MALLOC_ALIGNED | input_buffer | init | svt_picture_buffer_desc_ctor_noy8b (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:118 (discriminator 2)) | app (pool_handoff) | app |
| 19 | 4.430 | EB_MALLOC_ALIGNED | input_buffer | init | svt_picture_buffer_desc_ctor_noy8b (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:118 (discriminator 2)) | app (pool_handoff) | app |
| 20 | 4.430 | EB_MALLOC_ALIGNED | input_buffer | init | svt_picture_buffer_desc_ctor_noy8b (/home/runner/work/fcve/fcve/encoder/Source/Lib/Codec/pic_buffer_desc.c:118 (discriminator 2)) | app (pool_handoff) | app |

## Lifecycle rows

| Lifecycle | Pools | Owner pools at peak | Alloc total | Alive at peak | Alloc stages | Pool objects (active at peak) | Holder stages at peak | Last used stages at peak | Notes |
|---|---|---|---:|---:|---|---|---|---|---|
| input | input_buffer, input_cmd, input_y8b | input_buffer, input_cmd, input_y8b | 35 / 69676440 B | 35 / 69676440 B | {"init": 35} | 15 (9) | {"app": 9} | {"InitRC": 3, "ResCoord": 1, "app": 27, "never used": 4} |  |
| pa reference | pa_reference | pa_reference | 8 / 15264 B | 8 / 15264 B | {"init": 8} | 4 (4) | {"ResCoord": 4} | {"ResCoord": 8} |  |
| reference | reference | reference | 39 / 45938208 B | 39 / 45938208 B | {"init": 39} | 3 (0) | {} | {"never used": 39} |  |
| recon | - | enc_dec_pool | 6 / 28482816 B | 6 / 28482816 B | {"init": 6} | 0 (0) | {} | {"Packetization": 3, "PicMgr": 3} | output recon pool not created (recon output disabled); PCS recon_pic buffers labeled recon |
| coeff | - | enc_dec_pool | 61 / 107303136 B | 61 / 107303136 B | {"init": 61} | 0 (0) | {} | {"MD": 57, "Packetization": 2, "PicMgr": 2} | PCS quantized_coeff_pool plus MD coeff scratch pools; owner pools listed |
| md scratch | - | - | 204 / 1208370 B | 189 / 1189170 B | {"init": 204} | 0 (0) | {} | {"MD": 189} | ModeDecisionContext scratch; owner is MD context, last user MD |
