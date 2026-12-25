#!/usr/bin/env python3
"""Apply the accepted all-intra patch and diagnostic allocation tracing in CI.

Usage: instrument.py <encoder-source-dir>
The allocation tracer is not part of the accepted patch; it is only added here
for the CI diagnostic build.
"""
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent


def replace_once(path: pathlib.Path, old: str, new: str, label: str) -> None:
    text = path.read_text()
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected 1 match in {path}, found {count}")
    path.write_text(text.replace(old, new, 1))


def main() -> None:
    root = pathlib.Path(sys.argv[1]).resolve()
    if not (root / "Source/Lib/Codec/svt_malloc.h").is_file():
        raise SystemExit(f"not an SVT-AV1 source tree: {root}")

    enc_handle = root / "Source/Lib/Globals/enc_handle.c"
    pic_manager = root / "Source/Lib/Codec/pic_manager_process.c"
    malloc_h = root / "Source/Lib/Codec/svt_malloc.h"
    sys_resource = root / "Source/Lib/Codec/sys_resource_manager.c"
    pcs_c = root / "Source/Lib/Codec/pcs.c"
    md_c = root / "Source/Lib/Codec/md_process.c"
    codec_cmake = root / "Source/Lib/Codec/CMakeLists.txt"

    # 1. Accepted all-intra patch (same two changes as the validated candidate).
    replace_once(
        enc_handle,
        "    const uint8_t  dpb_frames =\n        REF_FRAMES;",
        "    const bool reduce_intra_dpb = scs->allintra && scs->static_config.pred_structure == ALL_INTRA &&\n"
        "                  lp == PARALLEL_LEVEL_2 && !scs->static_config.avif && !scs->static_config.recon_enabled;\n"
        "              const uint8_t dpb_frames = reduce_intra_dpb ? 0 : REF_FRAMES;",
        "accepted patch enc_handle",
    )
    before = (
        "        if (!scs->enable_dec_order &&\n"
        "            entry_ppcs->decode_order >\n"
        "                (context_ptr->consecutive_dec_order + scs->reference_picture_buffer_init_count - REF_FRAMES)) {\n"
        "            continue;\n"
        "        }"
    )
    after = "\n".join([
        "        const bool reduce_intra_dpb = scs->allintra && scs->static_config.pred_structure == ALL_INTRA &&",
        "            scs->lp == 2 && !scs->static_config.avif && !scs->static_config.recon_enabled &&",
        "            scs->reference_picture_buffer_init_count < REF_FRAMES;",
        "        const uint8_t reserved_refs = reduce_intra_dpb ? 0 : REF_FRAMES;",
        before.replace(" - REF_FRAMES", " - reserved_refs"),
    ])
    replace_once(pic_manager, before, after, "accepted patch pic_manager")

    # 2. Copy tracer into the encoder source tree and add it to the build.
    for name in ("alloc_trace.c", "alloc_trace.h"):
        shutil.copy2(HERE / name, root / "Source/Lib/Codec" / name)
    replace_once(
        codec_cmake,
        "        svt_malloc.c\n",
        "        svt_malloc.c\n        alloc_trace.c\n        alloc_trace.h\n",
        "cmake source list",
    )

    # 3. Route every EB_MALLOC/EB_CALLOC (and aligned family) macro through the tracer.
    replace_once(malloc_h, '#include "definitions.h"\n',
                 '#include "definitions.h"\n#include "alloc_trace.h"\n', "malloc include")
    replace_once(
        malloc_h,
        "        pointer = malloced_p;                            \\\n    } while (0)\n",
        "        pointer = malloced_p;                            \\\n"
        "        svt_trace_alloc(malloced_p, size, \"EB_MALLOC\", __FILE__, EB_LINE_NUM); \\\n"
        "    } while (0)\n",
        "EB_NO_THROW_MALLOC",
    )
    replace_once(
        malloc_h,
        "        pointer = svt_calloc(count, size);                    \\\n"
        "        EB_NO_THROW_ADD_MEM(pointer, count * size, EB_C_PTR); \\\n",
        "        pointer = svt_calloc(count, size);                    \\\n"
        "        svt_trace_alloc(pointer, (size_t)(count) * (size_t)(size), \"EB_CALLOC\", __FILE__, EB_LINE_NUM); \\\n"
        "        EB_NO_THROW_ADD_MEM(pointer, count * size, EB_C_PTR); \\\n",
        "EB_NO_THROW_CALLOC",
    )
    replace_once(
        malloc_h,
        "        EB_REMOVE_MEM_ENTRY(pointer, EB_N_PTR); \\\n        svt_free(pointer);                      \\\n",
        "        EB_REMOVE_MEM_ENTRY(pointer, EB_N_PTR); \\\n"
        "        svt_trace_free(pointer);                \\\n"
        "        svt_free(pointer);                      \\\n",
        "EB_FREE",
    )
    replace_once(
        malloc_h,
        "#define EB_ALLOC_ALIGNED_WITH(pointer, size, alloc_call)                                         \\\n",
        "#define EB_ALLOC_ALIGNED_WITH(pointer, size, alloc_call, trace_kind)                             \\\n",
        "EB_ALLOC_ALIGNED_WITH signature",
    )
    replace_once(
        malloc_h,
        "        set_actual_malloc_address((void*)(pointer), eb_raw_addr);                                \\\n"
        "        EB_ADD_MEM(pointer, size, EB_A_PTR);                                                     \\\n",
        "        set_actual_malloc_address((void*)(pointer), eb_raw_addr);                                \\\n"
        "        svt_trace_alloc((void*)(pointer), size, trace_kind, __FILE__, EB_LINE_NUM);              \\\n"
        "        EB_ADD_MEM(pointer, size, EB_A_PTR);                                                     \\\n",
        "EB_ALLOC_ALIGNED_WITH trace",
    )
    replace_once(
        malloc_h,
        "    EB_ALLOC_ALIGNED_WITH(pointer, size, svt_malloc(get_aligned_malloc_size(size, ALVALUE)))",
        "    EB_ALLOC_ALIGNED_WITH(pointer, size, svt_malloc(get_aligned_malloc_size(size, ALVALUE)), \"EB_MALLOC_ALIGNED\")",
        "EB_MALLOC_ALIGNED",
    )
    replace_once(
        malloc_h,
        "        EB_REMOVE_MEM_ENTRY(pointer, EB_A_PTR); \\\n        svt_aom_free((void*)(pointer));         \\\n",
        "        EB_REMOVE_MEM_ENTRY(pointer, EB_A_PTR); \\\n"
        "        svt_trace_free((void*)(pointer));       \\\n"
        "        svt_aom_free((void*)(pointer));         \\\n",
        "EB_FREE_ALIGNED",
    )
    replace_once(
        malloc_h,
        "        pa, sizeof(*(pa)) * (count), svt_calloc(1, get_aligned_malloc_size(sizeof(*(pa)) * (count), ALVALUE)))",
        "        pa, sizeof(*(pa)) * (count), svt_calloc(1, get_aligned_malloc_size(sizeof(*(pa)) * (count), ALVALUE)), \"EB_CALLOC_ALIGNED\")",
        "EB_CALLOC_ALIGNED",
    )
    replace_once(
        malloc_h,
        "            EB_ADD_MEM(p_ra, s_ra, EB_N_PTR);  \\\n        } else {                               \\\n",
        "            EB_ADD_MEM(p_ra, s_ra, EB_N_PTR);  \\\n"
        "            svt_trace_free(pa);                \\\n"
        "            svt_trace_alloc(p_ra, s_ra, \"EB_REALLOC\", __FILE__, EB_LINE_NUM); \\\n"
        "        } else {                               \\\n",
        "EB_REALLOC_ARRAY",
    )
    replace_once(
        malloc_h,
        "            EB_NO_THROW_ADD_MEM(p_ra, s_ra, EB_N_PTR);  \\\n        } else {                                        \\\n",
        "            EB_NO_THROW_ADD_MEM(p_ra, s_ra, EB_N_PTR);  \\\n"
        "            svt_trace_free((void*)pa_i);                \\\n"
        "            svt_trace_alloc(p_ra, s_ra, \"EB_REALLOC\", __FILE__, EB_LINE_NUM); \\\n"
        "        } else {                                        \\\n",
        "EB_REALLOC_ARRAY_NO_CHECK",
    )

    # 4. Pool object creation and handoff hooks.
    replace_once(sys_resource, '#include "svt_threads.h"\n',
                 '#include "alloc_trace.h"\n#include "svt_threads.h"\n', "sys_resource include")
    replace_once(
        sys_resource,
        "    wrapper->object_destroyer    = object_destroyer;\n"
        "    ret                          = object_creator(&wrapper->object_ptr, object_init_data_ptr);\n",
        "    wrapper->object_destroyer    = object_destroyer;\n"
        "    svt_trace_object_begin(wrapper, resource, (void*)object_creator);\n"
        "    ret                          = object_creator(&wrapper->object_ptr, object_init_data_ptr);\n"
        "    svt_trace_object_end(wrapper, wrapper->object_ptr);\n",
        "object wrapper trace",
    )
    replace_once(
        sys_resource,
        "        (*wrapper_dbl_ptr)->release_enable = true;\n        return EB_ErrorNone;",
        "        (*wrapper_dbl_ptr)->release_enable = true;\n"
        "        svt_trace_pool_event(\"take\", *wrapper_dbl_ptr, (*wrapper_dbl_ptr)->system_resource_ptr);\n"
        "        return EB_ErrorNone;",
        "pool take single-thread",
    )
    replace_once(
        sys_resource,
        "    (*wrapper_dbl_ptr)->release_enable = true;\n\n    // Release Mutex",
        "    (*wrapper_dbl_ptr)->release_enable = true;\n"
        "    svt_trace_pool_event(\"take\", *wrapper_dbl_ptr, (*wrapper_dbl_ptr)->system_resource_ptr);\n\n"
        "    // Release Mutex",
        "pool take threaded",
    )
    replace_once(
        sys_resource,
        "        svt_fifo_pop_front(full_fifo_ptr, wrapper_dbl_ptr);\n        return EB_ErrorNone;",
        "        svt_fifo_pop_front(full_fifo_ptr, wrapper_dbl_ptr);\n"
        "        svt_trace_pool_event(\"get\", *wrapper_dbl_ptr, (*wrapper_dbl_ptr)->system_resource_ptr);\n"
        "        return EB_ErrorNone;",
        "pool get single-thread",
    )
    replace_once(
        sys_resource,
        "    if (!full_fifo_ptr->quit_signal) {\n        svt_fifo_pop_front(full_fifo_ptr, wrapper_dbl_ptr);\n    } else {",
        "    if (!full_fifo_ptr->quit_signal) {\n        svt_fifo_pop_front(full_fifo_ptr, wrapper_dbl_ptr);\n"
        "        svt_trace_pool_event(\"get\", *wrapper_dbl_ptr, (*wrapper_dbl_ptr)->system_resource_ptr);\n    } else {",
        "pool get threaded",
    )
    replace_once(
        sys_resource,
        "EbErrorType svt_post_full_object(EbObjectWrapper* object_ptr) {\n    EbErrorType return_error = EB_ErrorNone;",
        "EbErrorType svt_post_full_object(EbObjectWrapper* object_ptr) {\n    EbErrorType return_error = EB_ErrorNone;\n"
        "    svt_trace_pool_event(\"post\", object_ptr, object_ptr->system_resource_ptr);",
        "pool post",
    )
    replace_once(
        sys_resource,
        "EbErrorType svt_release_object(EbObjectWrapper* object_ptr) {\n    EbErrorType return_error = EB_ErrorNone;",
        "EbErrorType svt_release_object(EbObjectWrapper* object_ptr) {\n    EbErrorType return_error = EB_ErrorNone;\n"
        "    svt_trace_pool_event(\"release\", object_ptr, object_ptr->system_resource_ptr);",
        "pool release",
    )

    # 5. Labels for the recon, coeff, and MD scratch lifecycles.
    replace_once(pcs_c, '#include "definitions.h"\n',
                 '#include "definitions.h"\n#include "alloc_trace.h"\n', "pcs include")
    replace_once(
        pcs_c,
        "static EbErrorType recon_coef_ctor(EncDecSet* object_ptr, EbPtr object_init_data_ptr) {\n"
        "    PictureControlSetInitData* init_data_ptr = (PictureControlSetInitData*)object_init_data_ptr;\n",
        "static EbErrorType recon_coef_ctor(EncDecSet* object_ptr, EbPtr object_init_data_ptr) {\n"
        "    PictureControlSetInitData* init_data_ptr = (PictureControlSetInitData*)object_init_data_ptr;\n"
        "    svt_trace_label_push(\"recon\");\n",
        "pcs recon label start",
    )
    replace_once(
        pcs_c,
        "    EbErrorType pool_err = svt_aom_pic_buf_desc_pool_ctor(\n"
        "        &object_ptr->quantized_coeff_pool, &coeff_init_data, object_ptr->init_b64_total_count);",
        "    svt_trace_label_push(\"coeff\");\n"
        "    EbErrorType pool_err = svt_aom_pic_buf_desc_pool_ctor(\n"
        "        &object_ptr->quantized_coeff_pool, &coeff_init_data, object_ptr->init_b64_total_count);\n"
        "    svt_trace_label_pop();",
        "pcs coeff label",
    )
    replace_once(
        pcs_c,
        "    for (sb_index = 0; sb_index < object_ptr->init_b64_total_count; ++sb_index) {\n"
        "        object_ptr->quantized_coeff[sb_index] = &object_ptr->quantized_coeff_pool.descs[sb_index];\n"
        "    }\n\n    return EB_ErrorNone;\n}",
        "    for (sb_index = 0; sb_index < object_ptr->init_b64_total_count; ++sb_index) {\n"
        "        object_ptr->quantized_coeff[sb_index] = &object_ptr->quantized_coeff_pool.descs[sb_index];\n"
        "    }\n\n    svt_trace_label_pop();\n    return EB_ErrorNone;\n}",
        "pcs recon label end",
    )

    replace_once(md_c, '#include "utility.h"\n',
                 '#include "utility.h"\n#include "alloc_trace.h"\n', "md include")
    replace_once(
        md_c,
        "    uint32_t  cand_index;\n\n    ctx->intrabc_last_dv.as_int = 0;",
        "    uint32_t   cand_index;\n    svt_trace_label_push(\"md_scratch\");\n\n    ctx->intrabc_last_dv.as_int = 0;",
        "md label start",
    )
    replace_once(
        md_c,
        "    if (bypass_encdec) {\n"
        "        EbErrorType c_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->coeff_tmp_pool, coeff_tmp_id, block_max_count_sb);\n"
        "        EbErrorType r_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->recon_tmp_pool, recon_tmp_id, block_max_count_sb);",
        "    if (bypass_encdec) {\n"
        "        svt_trace_label_push(\"coeff\");\n"
        "        EbErrorType c_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->coeff_tmp_pool, coeff_tmp_id, block_max_count_sb);\n"
        "        EbErrorType r_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->recon_tmp_pool, recon_tmp_id, block_max_count_sb);\n"
        "        svt_trace_label_pop();",
        "md bypass coeff label",
    )
    replace_once(
        md_c,
        "    // Per-transform-type recon/coeff buffers share one backing allocation each.\n    EbErrorType tx_err;",
        "    // Per-transform-type recon/coeff buffers share one backing allocation each.\n"
        "    svt_trace_label_push(\"coeff\");\n    EbErrorType tx_err;",
        "md tx coeff label start",
    )
    replace_once(
        md_c,
        "    EB_NEW(ctx->tx_coeffs, svt_picture_buffer_desc_ctor, (EbPtr)&thirty_two_width_picture_buffer_desc_init_data);\n"
        "    EB_NEW(ctx->scratch_prediction_ptr, svt_picture_buffer_desc_ctor, (EbPtr)&picture_buffer_desc_init_data);",
        "    EB_NEW(ctx->tx_coeffs, svt_picture_buffer_desc_ctor, (EbPtr)&thirty_two_width_picture_buffer_desc_init_data);\n"
        "    svt_trace_label_pop();\n"
        "    EB_NEW(ctx->scratch_prediction_ptr, svt_picture_buffer_desc_ctor, (EbPtr)&picture_buffer_desc_init_data);",
        "md tx coeff label end",
    )
    replace_once(
        md_c,
        "    EbErrorType cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_pred_pool, pred_id, ctx->max_nics_uv);\n"
        "    if (cand_err == EB_ErrorNone) {\n"
        "        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_rec_coeff_pool, rc_id, ctx->max_nics_uv);\n"
        "    }\n"
        "    if (cand_err == EB_ErrorNone) {\n"
        "        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_quant_pool, q_id, ctx->max_nics_uv);\n"
        "    }",
        "    svt_trace_label_push(\"coeff\");\n"
        "    EbErrorType cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_pred_pool, pred_id, ctx->max_nics_uv);\n"
        "    if (cand_err == EB_ErrorNone) {\n"
        "        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_rec_coeff_pool, rc_id, ctx->max_nics_uv);\n"
        "    }\n"
        "    if (cand_err == EB_ErrorNone) {\n"
        "        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_quant_pool, q_id, ctx->max_nics_uv);\n"
        "    }\n"
        "    svt_trace_label_pop();",
        "md cand coeff label",
    )
    replace_once(
        md_c,
        "    EB_CALLOC_ALIGNED_ARRAY(ctx->cand_dct_dct_coeff, (size_t)ctx->max_nics * MAX_TX_SQUARE);‹ˆˆİİ˜XÙWÛX™[Ü\Ú
˜ÛÙY™—ŠN×ˆ‚ˆˆP—ĞĞSĞ×ĞSQÓ‘QĞT”VJİO˜Ø[™ÙİÙİØÛÙY™‹
Ú^™Wİ
XİO›X^ÛšXÜÈ
ˆPVÕÔÔUPT‘JN×ˆ‚ˆˆİİ˜XÙWÛX™[ÜÜ

NÈ‹ˆ›YØ[™İÛÙY™ˆX™[‹ˆ
Bˆ™\XÙWÛÛ˜ÙJˆYØËˆˆYˆ
Y™™\—Ú[™^İO›X^ÛšXÜÊH×ˆ‚ˆˆİO˜Ø[™Ø™—Ü—Ø\œ˜^VØY™™\—Ú[™^KO™İÙİØÛÙY™ˆHİO˜Ø[™ÙİÙİØÛÙY™ˆ
×ˆ‚ˆˆ
Ú^™Wİ
XY™™\—Ú[™^
ˆPVÕÔÔUPT‘N×ˆ‚ˆˆWˆ‚ˆˆW—ˆ™]\›ˆP—Ñ\œ›Ü“›Û™N×ŸH‹ˆˆYˆ
Y™™\—Ú[™^İO›X^ÛšXÜÊH×ˆ‚ˆˆİO˜Ø[™Ø™—Ü—Ø\œ˜^VØY™™\—Ú[™^KO™İÙİØÛÙY™ˆHİO˜Ø[™ÙİÙİØÛÙY™ˆ
×ˆ‚ˆˆ
Ú^™Wİ
XY™™\—Ú[™^
ˆPVÕÔÔUPT‘N×ˆ‚ˆˆWˆ‚ˆˆW—ˆİİ˜XÙWÛX™[ÜÜ

N×ˆ™]\›ˆP—Ñ\œ›Ü“›Û™N×ŸH‹ˆ›YX™[[™‹ˆ
B‚ˆš[
ˆš[œİ[Y[YÜ›ÛİHŠB‚‚šYˆ×Û˜[YW×ÈOH—×ÛXZ[—×È‚ˆXZ[Š
B