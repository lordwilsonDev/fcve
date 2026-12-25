#!/usr/bin/env python3
"""Apply the accepted all-intra DPB patch and optional coefficient-buffer lifecycle candidate."""
import argparse
from pathlib import Path


def replace_once(path: Path, before: str, after: str) -> None:
    source = path.read_text()
    assert source.count(before) == 1, f"{path}: expected one match for {before[:80]!r}"
    path.write_text(source.replace(before, after))


def apply_accepted(root: Path) -> None:
    replace_once(
        root / "Source/Lib/Globals/enc_handle.c",
        "    const uint8_t  dpb_frames =\n        REF_FRAMES;",
        """    const bool reduce_intra_dpb = scs->allintra && scs->static_config.pred_structure == ALL_INTRA &&
                  lp == PARALLEL_LEVEL_2 && !scs->static_config.avif && !scs->static_config.recon_enabled;
              const uint8_t dpb_frames = reduce_intra_dpb ? 0 : REF_FRAMES;""",
    )
    before = "        if (!scs->enable_dec_order &&\n            entry_ppcs->decode_order >\n                (context_ptr->consecutive_dec_order + scs->reference_picture_buffer_init_count - REF_FRAMES)) {\n            continue;\n        }"
    after = "\n".join(
        [
            "        const bool reduce_intra_dpb = scs->allintra && scs->static_config.pred_structure == ALL_INTRA &&",
            "            scs->lp == 2 && !scs->static_config.avif && !scs->static_config.recon_enabled &&",
            "            scs->reference_picture_buffer_init_count < REF_FRAMES;",
            "        const uint8_t reserved_refs = reduce_intra_dpb ? 0 : REF_FRAMES;",
            before.replace(" - REF_FRAMES", " - reserved_refs"),
        ]
    )
    replace_once(root / "Source/Lib/Codec/pic_manager_process.c", before, after)


def apply_coefficient_candidate(root: Path) -> None:
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.h",
        """typedef struct SvtPicBufDescPool {
    uint8_t*             backing; // single aligned backing buffer for all descriptors
    EbPictureBufferDesc* descs; // contiguous array of `count` descriptors
    uint32_t             count;
} SvtPicBufDescPool;""",
        """typedef struct SvtPicBufDescPool {
    uint8_t*                    backing; // single aligned backing buffer for all descriptors
    EbPictureBufferDesc*        descs; // contiguous array of `count` descriptors
    uint32_t                    count;
    EbPictureBufferDescInitData init_data; // fixed-layout pools can rebuild `backing`
    bool                        is_var; // descriptors use per-slot init data
} SvtPicBufDescPool;""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.h",
        "void        svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool);",
        """void        svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool);
EbErrorType svt_aom_pic_buf_desc_pool_ensure_backing(SvtPicBufDescPool* pool);
void        svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool);""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        '#include <stdlib.h>\n\n#include "pic_buffer_desc.h"',
        '#include <stdlib.h>\n#include <string.h>\n\n#include "pic_buffer_desc.h"',
    )
    old_pool = """static EbErrorType svt_pic_buf_desc_pool_build(SvtPicBufDescPool* pool, const EbPictureBufferDescInitData* base_id,
                                               size_t stride, uint32_t count) {
    pool->count   = count;
    pool->backing = NULL;
    pool->descs   = NULL;
    if (count == 0) {
        return EB_ErrorNone;
    }
    EB_CALLOC_ARRAY(pool->descs, count);

    uint64_t total = 0;
    for (uint32_t i = 0; i < count; ++i) {
        const EbPictureBufferDescInitData* d = (const EbPictureBufferDescInitData*)((const char*)base_id +
                                                                                    (size_t)i * stride);
        uint32_t                           bs[3], bbi[3], bpp;
        uint32_t                           sz = svt_pic_buf_desc_calc(&pool->descs[i], d, bs, bbi, &bpp);
        sz += pic_buf_layout_offset(&pool->descs[i], d, bpp);
        total += (uint64_t)((sz + (ALVALUE - 1)) & ~(uint32_t)(ALVALUE - 1));
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);

    uint64_t offset = 0;
    for (uint32_t i = 0; i < count; ++i) {
        const EbPictureBufferDescInitData* d = (const EbPictureBufferDescInitData*)((const char*)base_id +
                                                                                    (size_t)i * stride);
        uint32_t                           bs[3], bbi[3], bpp;
        uint32_t                           sz            = svt_pic_buf_desc_calc(&pool->descs[i], d, bs, bbi, &bpp);
        const uint32_t                     layout_offset = pic_buf_layout_offset(&pool->descs[i], d, bpp);
        svt_pic_buf_desc_assign(&pool->descs[i], d, pool->backing + offset + layout_offset, bs, bbi, bpp);
        pool->descs[i].buffer_alloc_sz = sz;
        offset += (uint64_t)((sz + layout_offset + (ALVALUE - 1)) & ~(uint32_t)(ALVALUE - 1));
    }
    assert(offset == total);
    return EB_ErrorNone;
}"""
    new_pool = """static EbErrorType svt_pic_buf_desc_pool_alloc_backing(SvtPicBufDescPool* pool) {
    const EbPictureBufferDescInitData* d = &pool->init_data;
    uint64_t                           total = 0;
    for (uint32_t i = 0; i < pool->count; ++i) {
        uint32_t bs[3], bbi[3], bpp;
        uint32_t sz = svt_pic_buf_desc_calc(&pool->descs[i], d, bs, bbi, &bpp);
        sz += pic_buf_layout_offset(&pool->descs[i], d, bpp);
        total += (uint64_t)((sz + (ALVALUE - 1)) & ~(uint32_t)(ALVALUE - 1));
    }
    if (total == 0) {
        return EB_ErrorNone;
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);

    uint64_t offset = 0;
    for (uint32_t i = 0; i < pool->count; ++i) {
        uint32_t       bs[3], bbi[3], bpp;
        uint32_t       sz            = svt_pic_buf_desc_calc(&pool->descs[i], d, bs, bbi, &bpp);
        const uint32_t layout_offset = pic_buf_layout_offset(&pool->descs[i], d, bpp);
        svt_pic_buf_desc_assign(&pool->descs[i], d, pool->backing + offset + layout_offset, bs, bbi, bpp);
        pool->descs[i].buffer_alloc_sz = sz;
        offset += (uint64_t)((sz + layout_offset + (ALVALUE - 1)) & ~(uint32_t)(ALVALUE - 1));
    }
    assert(offset == total);
    return EB_ErrorNone;
}

static EbErrorType svt_pic_buf_desc_pool_build(SvtPicBufDescPool* pool, const EbPictureBufferDescInitData* base_id,
                                               size_t stride, uint32_t count) {
    pool->count   = count;
    pool->backing = NULL;
    pool->descs   = NULL;
    pool->is_var  = (stride != 0);
    memset(&pool->init_data, 0, sizeof(pool->init_data));
    if (count == 0) {
        return EB_ErrorNone;
    }
    if (!pool->is_var) {
        pool->init_data = *base_id;
    }
    EB_CALLOC_ARRAY(pool->descs, count);
    if (!pool->is_var) {
        return svt_pic_buf_desc_pool_alloc_backing(pool);
    }

    uint64_t total = 0;
    for (uint32_t i = 0; i < count; ++i) {
        const EbPictureBufferDescInitData* d = (const EbPictureBufferDescInitData*)((const char*)base_id +
                                                                                    (size_t)i * stride);
        uint32_t                           bs[3], bbi[3], bpp;
        uint32_t                           sz = svt_pic_buf_desc_calc(&pool->descs[i], d, bs, bbi, &bpp);
        sz += pic_buf_layout_offset(&pool->descs[i], d, bpp);
        total += (uint64_t)((sz + (ALVALUE - 1)) & ~(uint32_t)(ALVALUE - 1));
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);

    uint64_t offset = 0;
    for (uint32_t i = 0; i < count; ++i) {
        const EbPictureBufferDescInitData* d = (const EbPictureBufferDescInitData*)((const char*)base_id +
                                                                                    (size_t)i * stride);
        uint32_t                           bs[3], bbi[3], bpp;
        uint32_t                           sz            = svt_pic_buf_desc_calc(&pool->descs[i], d, bs, bbi, &bpp);
        const uint32_t                     layout_offset = pic_buf_layout_offset(&pool->descs[i], d, bpp);
        svt_pic_buf_desc_assign(&pool->descs[i], d, pool->backing + offset + layout_offset, bs, bbi, bpp);
        pool->descs[i].buffer_alloc_sz = sz;
        offset += (uint64_t)((sz + layout_offset + (ALVALUE - 1)) & ~(uint32_t)(ALVALUE - 1));
    }
    assert(offset == total);
    return EB_ErrorNone;
}"""
    replace_once(root / "Source/Lib/Codec/pic_buffer_desc.c", old_pool, new_pool)
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.c",
        """void svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool) {
    if (!pool) {
        return;
    }
    EB_FREE_ALIGNED_ARRAY(pool->backing);
    EB_FREE_ARRAY(pool->descs);
    pool->count = 0;
}""",
        """void svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool) {
    if (!pool) {
        return;
    }
    EB_FREE_ALIGNED_ARRAY(pool->backing);
    EB_FREE_ARRAY(pool->descs);
    pool->count  = 0;
    pool->is_var = false;
    memset(&pool->init_data, 0, sizeof(pool->init_data));
}

EbErrorType svt_aom_pic_buf_desc_pool_ensure_backing(SvtPicBufDescPool* pool) {
    if (!pool || pool->count == 0 || pool->backing) {
        return EB_ErrorNone;
    }
    if (pool->is_var) {
        return EB_ErrorInsufficientResources;
    }
    return svt_pic_buf_desc_pool_alloc_backing(pool);
}

void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing) {
        return;
    }
    EB_FREE_ALIGNED_ARRAY(pool->backing);
    for (uint32_t i = 0; i < pool->count; ++i) {
        EbPictureBufferDesc* desc = &pool->descs[i];
        desc->buffer_alloc     = NULL;
        desc->buffer_alloc_raw = NULL;
        desc->y_buffer         = NULL;
        desc->u_buffer         = NULL;
        desc->v_buffer         = NULL;
        desc->y_buffer_bit_inc = NULL;
        desc->u_buffer_bit_inc = NULL;
        desc->v_buffer_bit_inc = NULL;
    }
}""",
    )
    replace_once(
        root / "Source/Lib/Codec/pcs.h",
        "EbErrorType svt_aom_recon_coef_creator(EbPtr* object_dbl_ptr, EbPtr object_init_data_ptr);",
        """EbErrorType svt_aom_recon_coef_creator(EbPtr* object_dbl_ptr, EbPtr object_init_data_ptr);
bool        svt_aom_intra_coeff_buffer_releasable(const struct SequenceControlSet* scs);""",
    )
    replace_once(
        root / "Source/Lib/Codec/pcs.c",
        """EbErrorType svt_aom_recon_coef_creator(EbPtr* object_dbl_ptr, EbPtr object_init_data_ptr) {""",
        """bool svt_aom_intra_coeff_buffer_releasable(const struct SequenceControlSet* scs) {
    return scs->allintra && scs->static_config.pred_structure == ALL_INTRA && scs->lp == 2 &&
        !scs->static_config.avif && !scs->static_config.recon_enabled;
}

EbErrorType svt_aom_recon_coef_creator(EbPtr* object_dbl_ptr, EbPtr object_init_data_ptr) {""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_manager_process.c",
        """        EncDecSet* enc_dec_ptr = (EncDecSet*)enc_dec_wrapper->object_ptr;
        // if resolution has changed, and the recon pic settings do not match scs settings, update recon coeff params""",
        """        EncDecSet* enc_dec_ptr = (EncDecSet*)enc_dec_wrapper->object_ptr;
        if (svt_aom_intra_coeff_buffer_releasable(entry_scs_ptr)) {
            const EbErrorType coeff_err = svt_aom_pic_buf_desc_pool_ensure_backing(&enc_dec_ptr->quantized_coeff_pool);
            if (coeff_err != EB_ErrorNone) {
                svt_release_object(enc_dec_wrapper);
                return coeff_err;
            }
        }
        // if resolution has changed, and the recon pic settings do not match scs settings, update recon coeff params""",
    )
    replace_once(
        root / "Source/Lib/Codec/packetization_process.c",
        """    svt_release_object(pcs->ppcs->enc_dec_ptr->enc_dec_wrapper); // Child""",
        """    if (svt_aom_intra_coeff_buffer_releasable(scs)) {
        svt_aom_pic_buf_desc_pool_release_backing(&pcs->ppcs->enc_dec_ptr->quantized_coeff_pool);
    }
    svt_release_object(pcs->ppcs->enc_dec_ptr->enc_dec_wrapper); // Child""",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    parser.add_argument("--mode", choices=("accepted", "candidate"), default="candidate")
    args = parser.parse_args()
    root = args.encoder.resolve()
    apply_accepted(root)
    if args.mode == "candidate":
        apply_coefficient_candidate(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
