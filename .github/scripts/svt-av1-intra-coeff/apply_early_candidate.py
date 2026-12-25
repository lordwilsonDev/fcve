#!/usr/bin/env python3
"""Apply the accepted patch, the coefficient lifecycle candidate, and an early release.

Release points:
  ec             end of entropy coding, once every tile of the frame is done
  packetization  final Packetization entry, after any superres recode decision

The guard build backs the pool with mmap pages, drops the pages and mprotects the
mapping PROT_NONE on release, and keeps the mapping mapped so any stale access
faults loudly. The mapping is leaked until process exit on purpose; this build is
for correctness checking only, not memory measurement.
"""
import argparse
from pathlib import Path

from apply_candidate import apply_accepted, apply_coefficient_candidate, replace_once


def apply_guard(root: Path) -> None:
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.h",
        """    EbPictureBufferDescInitData init_data; // fixed-layout pools can rebuild `backing`
    bool                        is_var; // descriptors use per-slot init data
} SvtPicBufDescPool;""",
        """    EbPictureBufferDescInitData init_data; // fixed-layout pools can rebuild `backing`
    bool                        is_var; // descriptors use per-slot init data
    size_t                      backing_sz; // guard build: mmap backing length
    bool                        backing_guarded; // guard build: backing is an mmap mapping
} SvtPicBufDescPool;""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        '#include <stdlib.h>\n#include <string.h>\n\n#include "pic_buffer_desc.h"',
        '#include <stdlib.h>\n#include <string.h>\n#include <sys/mman.h>\n#include <unistd.h>\n\n#include "pic_buffer_desc.h"',
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        """    pool->count   = count;
    pool->backing = NULL;
    pool->descs   = NULL;
    pool->is_var  = (stride != 0);
    memset(&pool->init_data, 0, sizeof(pool->init_data));""",
        """    pool->count           = count;
    pool->backing         = NULL;
    pool->descs           = NULL;
    pool->is_var          = (stride != 0);
    pool->backing_sz      = 0;
    pool->backing_guarded = false;
    memset(&pool->init_data, 0, sizeof(pool->init_data));""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        """    if (total == 0) {
        return EB_ErrorNone;
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);

    uint64_t offset = 0;""",
        """    if (total == 0) {
        return EB_ErrorNone;
    }
    const size_t guard_sz = (size_t)((total + 4095) & ~(uint64_t)4095);
    void* const  guard_map = mmap(NULL, guard_sz, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (guard_map == MAP_FAILED) {
        return EB_ErrorInsufficientResources;
    }
    pool->backing         = (uint8_t*)guard_map;
    pool->backing_sz      = guard_sz;
    pool->backing_guarded = true;

    uint64_t offset = 0;""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        """void svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool) {
    if (!pool) {
        return;
    }
    EB_FREE_ALIGNED_ARRAY(pool->backing);
    EB_FREE_ARRAY(pool->descs);
    pool->count  = 0;
    pool->is_var = false;
    memset(&pool->init_data, 0, sizeof(pool->init_data));
}""",
        """void svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool) {
    if (!pool) {
        return;
    }
    if (pool->backing) {
        if (pool->backing_guarded) {
            munmap(pool->backing, pool->backing_sz);
        } else {
            EB_FREE_ALIGNED_ARRAY(pool->backing);
        }
    }
    pool->backing         = NULL;
    pool->backing_sz      = 0;
    pool->backing_guarded = false;
    EB_FREE_ARRAY(pool->descs);
    pool->count  = 0;
    pool->is_var = false;
    memset(&pool->init_data, 0, sizeof(pool->init_data));
}""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing) {
        return;
    }
    EB_FREE_ALIGNED_ARRAY(pool->backing);""",
        """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing) {
        return;
    }
    uint8_t* const guarded_backing = pool->backing;
    const size_t   guarded_size    = pool->backing_sz;
    (void)madvise(guarded_backing, guarded_size, MADV_DONTNEED);
    if (mprotect(guarded_backing, guarded_size, PROT_NONE) != 0) {
        fprintf(stderr, "coefficient guard: mprotect failed\\n");
        abort();
    }
    pool->backing         = NULL;
    pool->backing_sz      = 0;
    pool->backing_guarded = false;
    if (getenv("SVT_COEFF_GUARD_NEGATIVE")) {
        volatile uint8_t guard_probe = ((volatile uint8_t*)guarded_backing)[0];
        (void)guard_probe;
    }""",
    )


def apply_early(root: Path, release_point: str, guard: bool) -> None:
    apply_accepted(root)
    apply_coefficient_candidate(root)
    if release_point == "ec":
        replace_once(
            root / "Source/Lib/Codec/ec_process.c",
            '#include "enc_handle.h"\n#include "entropy_coding.h"',
            '#include "enc_handle.h"\n#include "pcs.h"\n#include "pic_buffer_desc.h"\n#include "entropy_coding.h"',
        )
        replace_once(
            root / "Source/Lib/Codec/ec_process.c",
            """    if (frame_entropy_done) {
        if (pcs->ppcs->valid_qindex_area) {""",
            """    if (frame_entropy_done) {
        if (svt_aom_intra_coeff_buffer_releasable(scs) && pcs->ppcs->superres_total_recode_loop == 0) {
            svt_aom_pic_buf_desc_pool_release_backing(&pcs->ppcs->enc_dec_ptr->quantized_coeff_pool);
        }
        if (pcs->ppcs->valid_qindex_area) {""",
        )
    else:
        replace_once(
            root / "Source/Lib/Codec/packetization_process.c",
            """                // Release the Entropy Coding Result
                svt_release_object(entropy_coding_results_wrapper_ptr);
                return EB_ErrorNone;
            }
        }
    }

    if (ppcs->superres_total_recode_loop > 0) {""",
            """                // Release the Entropy Coding Result
                svt_release_object(entropy_coding_results_wrapper_ptr);
                return EB_ErrorNone;
            }
        }
    }

    if (svt_aom_intra_coeff_buffer_releasable(scs)) {
        svt_aom_pic_buf_desc_pool_release_backing(&pcs->ppcs->enc_dec_ptr->quantized_coeff_pool);
    }

    if (ppcs->superres_total_recode_loop > 0) {""",
        )
    if guard:
        apply_guard(root)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    parser.add_argument("--release-point", choices=("ec", "packetization"), required=True)
    parser.add_argument("--guard", action="store_true")
    args = parser.parse_args()
    apply_early(args.encoder.resolve(), args.release_point, args.guard)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
