#!/usr/bin/env python3
"""Apply the madvise early coefficient release plus the sb_final_blk_arr_pool release."""
from pathlib import Path

import apply_release_variant as arv
from apply_candidate import replace_once


def apply_sb_madvise(root: Path) -> None:
    replace_once(
        root / "Source/Lib/Codec/pcs.h",
        "    EcBlkStruct*           sb_final_blk_arr_pool;\n",
        "    EcBlkStruct*           sb_final_blk_arr_pool;\n"
        "    size_t                 sb_final_blk_arr_pool_sz;\n"
        "    bool                   sb_final_blk_arr_released;\n",
    )
    replace_once(
        root / "Source/Lib/Codec/pcs.h",
        "bool        svt_aom_intra_coeff_buffer_releasable(const struct SequenceControlSet* scs);",
        "bool        svt_aom_intra_coeff_buffer_releasable(const struct SequenceControlSet* scs);\n"
        "void        svt_aom_sb_final_blk_arr_release(PictureControlSet* pcs);",
    )
    replace_once(
        root / "Source/Lib/Codec/pcs.c",
        "    uint32_t total_tile_cnt = init_data_ptr->tile_row_count * init_data_ptr->tile_column_count;\n"
        "    uint32_t tile_idx       = 0;",
        "    uint32_t total_tile_cnt = init_data_ptr->tile_row_count * init_data_ptr->tile_column_count;\n"
        "    uint32_t tile_idx       = 0;\n"
        "    object_ptr->sb_final_blk_arr_pool     = NULL;\n"
        "    object_ptr->sb_final_blk_arr_pool_sz  = 0;\n"
        "    object_ptr->sb_final_blk_arr_released = false;",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_manager_process.c",
        "    child_pcs->enc_dec_coded_sb_count = 0;\n"
        "    child_pcs->sb_final_blk_arr_used  = 0;",
        "    child_pcs->enc_dec_coded_sb_count    = 0;\n"
        "    child_pcs->sb_final_blk_arr_used     = 0;\n"
        "    child_pcs->sb_final_blk_arr_released = false;",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_manager_process.c",
        "        child_pcs->enc_dec_coded_sb_count = 0;\n"
        "        child_pcs->sb_final_blk_arr_used  = 0;",
        "        child_pcs->enc_dec_coded_sb_count    = 0;\n"
        "        child_pcs->sb_final_blk_arr_used     = 0;\n"
        "        child_pcs->sb_final_blk_arr_released = false;",
    )
    cu = root / "Source/Lib/Codec/coding_unit.c"
    replace_once(
        cu,
        '#include <stdlib.h>\n#include <stdint.h>\n',
        '#include <stdlib.h>\n#include <stdint.h>\n#include <sys/mman.h>\n#include <unistd.h>\n',
    )
    replace_once(
        cu,
        "void svt_aom_largest_coding_unit_dctor(EbPtr p) {",
        "void svt_aom_sb_final_blk_arr_release(PictureControlSet* pcs) {\n"
        "    if (!pcs || !pcs->sb_final_blk_arr_pool || pcs->sb_final_blk_arr_released) {\n"
        "        return;\n"
        "    }\n"
        "    void* const raw = (void*)pcs->sb_final_blk_arr_pool;\n"
        "    const uintptr_t lo = ((uintptr_t)raw + 4095) & ~(uintptr_t)4095;\n"
        "    const uintptr_t hi = ((uintptr_t)raw + pcs->sb_final_blk_arr_pool_sz) & ~(uintptr_t)4095;\n"
        "    if (hi > lo) {\n"
        "        (void)madvise((void*)lo, (size_t)(hi - lo), MADV_DONTNEED);\n"
        "    }\n"
        "    pcs->sb_final_blk_arr_released = true;\n"
        "}\n\n"
        "void svt_aom_largest_coding_unit_dctor(EbPtr p) {",
    )
    replace_once(
        cu,
        """    if (sb_index == 0) {
        // This ctor is re-run per frame on the resize/superres path (superres_setup_child_pcs),
        // so free any pool from a prior setup before reallocating (NULL-safe on first use).
        EB_FREE_ARRAY(pcs->sb_final_blk_arr_pool);
        EB_FREE_ARRAY(pcs->sb_av1xd_pool);
        EB_FREE_ARRAY(pcs->sb_ptree_pool);
        EB_MALLOC_ARRAY(pcs->sb_final_blk_arr_pool, (size_t)all_sb * tot_blk_num);
        pcs->sb_final_blk_arr_used = 0;
        EB_MALLOC_ARRAY(pcs->sb_av1xd_pool, all_sb);
        EB_CALLOC_ARRAY(pcs->sb_ptree_pool, (size_t)all_sb * blocks_to_alloc);
    }""",
        """    if (sb_index == 0) {
        // This ctor is re-run per frame on the resize/superres path (superres_setup_child_pcs).
        // Keep the mapping across frames; EC releases its pages with madvise(DONTNEED).
        const size_t sb_pool_elems = (size_t)all_sb * tot_blk_num;
        const size_t sb_pool_sz    = sb_pool_elems * sizeof(EcBlkStruct);
        EB_FREE_ARRAY(pcs->sb_av1xd_pool);
        EB_FREE_ARRAY(pcs->sb_ptree_pool);
        if (pcs->sb_final_blk_arr_pool && pcs->sb_final_blk_arr_pool_sz != sb_pool_sz) {
            EB_FREE_ARRAY(pcs->sb_final_blk_arr_pool);
            pcs->sb_final_blk_arr_pool_sz = 0;
        }
        if (!pcs->sb_final_blk_arr_pool) {
            EB_MALLOC_ARRAY(pcs->sb_final_blk_arr_pool, sb_pool_elems);
            pcs->sb_final_blk_arr_pool_sz = sb_pool_sz;
        }
        pcs->sb_final_blk_arr_released = false;
        pcs->sb_final_blk_arr_used     = 0;
        EB_MALLOC_ARRAY(pcs->sb_av1xd_pool, all_sb);
        EB_CALLOC_ARRAY(pcs->sb_ptree_pool, (size_t)all_sb * blocks_to_alloc);
    }""",
    )
    replace_once(
        root / "Source/Lib/Codec/ec_process.c",
        """        if (svt_aom_intra_coeff_buffer_releasable(scs) && pcs->ppcs->superres_total_recode_loop == 0) {
            svt_aom_pic_buf_desc_pool_release_backing(&pcs->ppcs->enc_dec_ptr->quantized_coeff_pool);
        }""",
        """        if (svt_aom_intra_coeff_buffer_releasable(scs) && pcs->ppcs->superres_total_recode_loop == 0) {
            svt_aom_pic_buf_desc_pool_release_backing(&pcs->ppcs->enc_dec_ptr->quantized_coeff_pool);
            svt_aom_sb_final_blk_arr_release(pcs);
        }""",
    )


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    args = parser.parse_args()
    root = args.encoder.resolve()
    from apply_candidate import apply_accepted, apply_coefficient_candidate
    apply_accepted(root)
    apply_coefficient_candidate(root)
    arv.patch_pool_struct(root, reuse=False)
    arv.patch_common(root, "madvise", False)
    arv.patch_early_ec(root)
    apply_sb_madvise(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
