#!/usr/bin/env python3
"""Add diagnostic allocation/lifetime logging to a disposable SVT-AV1 checkout.

This changes only the disposable CI checkout. It must not be committed back to
the encoder. Diagnostic only: no encoder behaviour is changed.
"""
from pathlib import Path
import re
import sys


def replace_once(path: Path, before: str, after: str) -> None:
    text = path.read_text()
    count = text.count(before)
    if count != 1:
        raise SystemExit(f"{path}: expected 1 match, found {count}: {before[:120]!r}")
    path.write_text(text.replace(before, after, 1))


def instrument_malloc_header(root: Path) -> None:
    path = root / "Source/Lib/Codec/svt_malloc.h"
    replace_once(
        path,
        '#include "definitions.h"\n',
        '''#include "definitions.h"

long long fcve_now_us(void);
void fcve_track_alloc(void* p, size_t size, const char* file, int line);
void fcve_track_free(void* p);
extern const char* fcve_alloc_tag;
''',
    )
    # Direct aligned allocations through svt_aom_memalign.
    replace_once(
        path,
        """        set_actual_malloc_address(x, addr);
    }
    return x;""",
        """        set_actual_malloc_address(x, addr);
        fcve_track_alloc(x, size, __FILE__, __LINE__);
    }
    return x;""",
    )
    # EB_MALLOC_ALIGNED / EB_CALLOC_ALIGNED_ARRAY on non-Windows.
    replace_once(
        path,
        """        set_actual_malloc_address((void*)(pointer), eb_raw_addr);                                \\
        EB_ADD_MEM(pointer, size, EB_A_PTR);                                                     \\""",
        """        set_actual_malloc_address((void*)(pointer), eb_raw_addr);                                \\
        fcve_track_alloc((void*)(pointer), (size), __FILE__, __LINE__);                          \\
        EB_ADD_MEM(pointer, size, EB_A_PTR);                                                     \\""",
    )
    # EB_MALLOC / EB_MALLOC_ARRAY / EB_MALLOC_OBJECT.
    replace_once(
        path,
        """        void* malloced_p = svt_malloc(size);             \\
        EB_NO_THROW_ADD_MEM(malloced_p, size, EB_N_PTR); \\""",
        """        void* malloced_p = svt_malloc(size);             \\
        fcve_track_alloc(malloced_p, size, __FILE__, __LINE__); \\
        EB_NO_THROW_ADD_MEM(malloced_p, size, EB_N_PTR); \\""",
    )
    # EB_CALLOC / EB_CALLOC_ARRAY / EB_ALLOC_PTR_ARRAY.
    replace_once(
        path,
        """        pointer = svt_calloc(count, size);                    \\
        EB_NO_THROW_ADD_MEM(pointer, count * size, EB_C_PTR); \\""",
        """        pointer = svt_calloc(count, size);                    \\
        fcve_track_alloc(pointer, (size_t)(count) * (size), __FILE__, __LINE__); \\
        EB_NO_THROW_ADD_MEM(pointer, count * size, EB_C_PTR); \\""",
    )
    # EB_FREE_ALIGNED frees through svt_aom_free, so log the free there.
    replace_once(
        path,
        """static inline void svt_aom_free(void* memblk) {
    if (memblk) {
        void* addr = get_actual_malloc_address(memblk);
        svt_free(addr);
    }
}""",
        """static inline void svt_aom_free(void* memblk) {
    if (memblk) {
        fcve_track_free(memblk);
        void* addr = get_actual_malloc_address(memblk);
        svt_free(addr);
    }
}""",
    )
    # Plain EB_FREE.
    replace_once(
        path,
        """        EB_REMOVE_MEM_ENTRY(pointer, EB_N_PTR); \\
        svt_free(pointer);                      \\""",
        """        EB_REMOVE_MEM_ENTRY(pointer, EB_N_PTR); \\
        fcve_track_free(pointer);               \\
        svt_free(pointer);                      \\""",
    )


def instrument_enc_handle(root: Path) -> None:
    path = root / "Source/Lib/Globals/enc_handle.c"
    text = path.read_text()
    marker = "static void enc_switch_to_real_time() {"
    if text.count(marker) != 1:
        raise SystemExit("enc_switch_to_real_time marker not found once")
    implementation = r'''#include <sys/time.h>
long long fcve_now_us(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return (long long)tv.tv_sec * 1000000LL + (long long)tv.tv_usec;
}
const char* fcve_alloc_tag = "init";
void fcve_track_alloc(void* p, size_t size, const char* file, int line) {
    if (!p)
        return;
    fprintf(stderr, "FCVE_ALLOC t_us=%lld ptr=%p size=%zu tag=%s site=%s:%d\n",
            fcve_now_us(), p, size, fcve_alloc_tag ? fcve_alloc_tag : "runtime", file, line);
}
void fcve_track_free(void* p) {
    if (!p)
        return;
    fprintf(stderr, "FCVE_FREE t_us=%lld ptr=%p\n", fcve_now_us(), p);
}
'''
    text = text.replace(marker, implementation + "\n" + marker, 1)

    pool_marker = "    //#====================== Inter process Fifos ======================"
    if text.count(pool_marker) != 1:
        raise SystemExit("pool marker not found once")
    pools = '''    fprintf(stderr,
            "FCVE_POOLS intra=%u lp=%u dpb=%u input=%u y8b=%u pa=%u tpl=%u ref=%u recon_out=%u pcs=%u child=%u encdec=%u\\n",
            (unsigned)scs->allintra, (unsigned)lp, (unsigned)dpb_frames,
            (unsigned)scs->input_buffer_fifo_init_count,
            (unsigned)MAX(scs->input_buffer_fifo_init_count, scs->pa_reference_picture_buffer_init_count),
            (unsigned)scs->pa_reference_picture_buffer_init_count,
            (unsigned)scs->tpl_reference_picture_buffer_init_count,
            (unsigned)scs->reference_picture_buffer_init_count,
            (unsigned)scs->output_recon_buffer_fifo_init_count,
            (unsigned)scs->picture_control_set_pool_init_count,
            (unsigned)scs->picture_control_set_pool_init_count_child,
            (unsigned)scs->enc_dec_pool_init_count);
'''
    text = text.replace(pool_marker, pools + pool_marker, 1)

    # Tag every SystemResource pool creation. The constructor runs on the main
    # thread during init, so its allocations inherit this tag.
    pattern = re.compile(
        r"(?P<indent>^[ \t]*)EB_NEW\(enc_handle_ptr->(?P<name>\w+_ptr),\s*\n\s*svt_system_resource_ctor,", re.M
    )

    def tag_resource(match: re.Match) -> str:
        return f'{match.group("indent")}fcve_alloc_tag = "{match.group("name")}";\n' + match.group(0)

    text, count = pattern.subn(tag_resource, text)
    if count < 25:
        raise SystemExit(f"expected many resource pools, tagged {count}")

    thread_marker = """    /************************************
    * Thread Handles
    ************************************/
#if CONFIG_SINGLE_THREAD_KERNEL"""
    if text.count(thread_marker) != 1:
        raise SystemExit("thread marker not found once")
    text = text.replace(
        thread_marker,
        """    /************************************
    * Thread Handles
    ************************************/
    fcve_alloc_tag = "runtime";
#if CONFIG_SINGLE_THREAD_KERNEL""",
        1,
    )
    path.write_text(text)


def instrument_pcs(root: Path) -> None:
    path = root / "Source/Lib/Codec/pcs.c"
    replace_once(
        path,
        "#include <stdlib.h>\n",
        '#include <stdlib.h>\nextern const char* fcve_alloc_tag;\n',
    )
    # EncDecSet (recon surface + quantized coeff pool backing).
    replace_once(
        path,
        """static EbErrorType recon_coef_ctor(EncDecSet* object_ptr, EbPtr object_init_data_ptr) {
    PictureControlSetInitData* init_data_ptr = (PictureControlSetInitData*)object_init_data_ptr;""",
        """static EbErrorType recon_coef_ctor(EncDecSet* object_ptr, EbPtr object_init_data_ptr) {
    PictureControlSetInitData* init_data_ptr = (PictureControlSetInitData*)object_init_data_ptr;
    const char* fcve_prev_tag = fcve_alloc_tag;
    fcve_alloc_tag = "enc_dec_recon_pic";""",
    )
    replace_once(
        path,
        """    // One backing allocation for all per-SB coeff descriptors (was one alloc per SB).
    EbErrorType pool_err = svt_aom_pic_buf_desc_pool_ctor(""",
        """    // One backing allocation for all per-SB coeff descriptors (was one alloc per SB).
    fcve_alloc_tag = "enc_dec_coeff_pool";
    EbErrorType pool_err = svt_aom_pic_buf_desc_pool_ctor(""",
    )
    replace_once(
        path,
        """    for (sb_index = 0; sb_index < object_ptr->init_b64_total_count; ++sb_index) {
        object_ptr->quantized_coeff[sb_index] = &object_ptr->quantized_coeff_pool.descs[sb_index];
    }

    return EB_ErrorNone;
}""",
        """    for (sb_index = 0; sb_index < object_ptr->init_b64_total_count; ++sb_index) {
        object_ptr->quantized_coeff[sb_index] = &object_ptr->quantized_coeff_pool.descs[sb_index];
    }
    fcve_alloc_tag = fcve_prev_tag;

    return EB_ErrorNone;
}""",
    )
    # PictureControlSet members.
    replace_once(
        path,
        """static EbErrorType picture_control_set_ctor(PictureControlSet* object_ptr, EbPtr object_init_data_ptr) {
    PictureControlSetInitData* init_data_ptr = (PictureControlSetInitData*)object_init_data_ptr;""",
        """static EbErrorType picture_control_set_ctor(PictureControlSet* object_ptr, EbPtr object_init_data_ptr) {
    PictureControlSetInitData* init_data_ptr = (PictureControlSetInitData*)object_init_data_ptr;
    const char* fcve_prev_tag = fcve_alloc_tag;
    fcve_alloc_tag = "pcs_member";""",
    )
    replace_once(
        path,
        """    // Packetization process Bitstream
    EB_NEW(object_ptr->bitstream_ptr, svt_aom_bitstream_ctor, output_buffer_size);""",
        """    // Packetization process Bitstream
    fcve_alloc_tag = "pcs_bitstream";
    EB_NEW(object_ptr->bitstream_ptr, svt_aom_bitstream_ctor, output_buffer_size);
    fcve_alloc_tag = "pcs_member";""",
    )
    replace_once(
        path,
        """        EB_CALLOC_ALIGNED_ARRAY(object_ptr->tpl_mvs, mem_size);
    }

    return EB_ErrorNone;
}""",
        """        EB_CALLOC_ALIGNED_ARRAY(object_ptr->tpl_mvs, mem_size);
    }
    fcve_alloc_tag = fcve_prev_tag;

    return EB_ErrorNone;
}""",
    )


def instrument_md(root: Path) -> None:
    path = root / "Source/Lib/Codec/md_process.c"
    replace_once(
        path,
        "#include <stdlib.h>\n",
        '#include <stdlib.h>\nextern const char* fcve_alloc_tag;\n',
    )
    replace_once(
        path,
        """    uint32_t   buffer_index;
    uint32_t   cand_index;
""",
        """    uint32_t   buffer_index;
    uint32_t   cand_index;
    const char* fcve_prev_tag = fcve_alloc_tag;
    fcve_alloc_tag = "md_scratch";
""",
    )
    # Per-block scratch pools (bypass encdec path).
    replace_once(
        path,
        """    if (bypass_encdec) {
        EbErrorType c_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->coeff_tmp_pool, coeff_tmp_id, block_max_count_sb);
        EbErrorType r_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->recon_tmp_pool, recon_tmp_id, block_max_count_sb);""",
        """    if (bypass_encdec) {
        EbErrorType c_err;
        EbErrorType r_err;
        fcve_alloc_tag = "md_coeff_tmp";
        c_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->coeff_tmp_pool, coeff_tmp_id, block_max_count_sb);
        fcve_alloc_tag = "md_recon_tmp";
        r_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->recon_tmp_pool, recon_tmp_id, block_max_count_sb);
        fcve_alloc_tag = "md_scratch";""",
    )
    # Transform-type pools.
    replace_once(
        path,
        """    EbErrorType tx_err;
    if ((tx_err = svt_aom_pic_buf_desc_pool_ctor(
             &ctx->tx_recon_coeff_pool, &thirty_two_width_picture_buffer_desc_init_data, TX_TYPES)) != EB_ErrorNone) {
        return tx_err;
    }
    if ((tx_err = svt_aom_pic_buf_desc_pool_ctor(&ctx->tx_recon_pool, &picture_buffer_desc_init_data, TX_TYPES)) !=
        EB_ErrorNone) {
        return tx_err;
    }
    if ((tx_err = svt_aom_pic_buf_desc_pool_ctor(
             &ctx->tx_quant_coeff_pool, &thirty_two_width_picture_buffer_desc_init_data, TX_TYPES)) != EB_ErrorNone) {
        return tx_err;
    }
    for (uint32_t txt_itr = 0; txt_itr < TX_TYPES; ++txt_itr) {""",
        """    EbErrorType tx_err;
    fcve_alloc_tag = "md_tx_recon_coeff";
    if ((tx_err = svt_aom_pic_buf_desc_pool_ctor(
             &ctx->tx_recon_coeff_pool, &thirty_two_width_picture_buffer_desc_init_data, TX_TYPES)) != EB_ErrorNone) {
        return tx_err;
    }
    fcve_alloc_tag = "md_tx_recon";
    if ((tx_err = svt_aom_pic_buf_desc_pool_ctor(&ctx->tx_recon_pool, &picture_buffer_desc_init_data, TX_TYPES)) !=
        EB_ErrorNone) {
        return tx_err;
    }
    fcve_alloc_tag = "md_tx_quant_coeff";
    if ((tx_err = svt_aom_pic_buf_desc_pool_ctor(
             &ctx->tx_quant_coeff_pool, &thirty_two_width_picture_buffer_desc_init_data, TX_TYPES)) != EB_ErrorNone) {
        return tx_err;
    }
    fcve_alloc_tag = "md_scratch";
    for (uint32_t txt_itr = 0; txt_itr < TX_TYPES; ++txt_itr) {""",
    )
    # Candidate pools.
    replace_once(
        path,
        """    EbErrorType cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_pred_pool, pred_id, ctx->max_nics_uv);
    if (cand_err == EB_ErrorNone) {
        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_rec_coeff_pool, rc_id, ctx->max_nics_uv);
    }
    if (cand_err == EB_ErrorNone) {
        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_quant_pool, q_id, ctx->max_nics_uv);
    }""",
        """    EbErrorType cand_err;
    fcve_alloc_tag = "md_cand_pred";
    cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_pred_pool, pred_id, ctx->max_nics_uv);
    if (cand_err == EB_ErrorNone) {
        fcve_alloc_tag = "md_cand_rec_coeff";
        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_rec_coeff_pool, rc_id, ctx->max_nics_uv);
    }
    if (cand_err == EB_ErrorNone) {
        fcve_alloc_tag = "md_cand_quant";
        cand_err = svt_aom_pic_buf_desc_pool_ctor_var(&ctx->cand_quant_pool, q_id, ctx->max_nics_uv);
    }
    fcve_alloc_tag = "md_scratch";""",
    )
    replace_once(
        path,
        """        if (buffer_index < ctx->max_nics) {
            ctx->cand_bf_ptr_array[buffer_index]->dct_dct_coeff = ctx->cand_dct_dct_coeff +
                (size_t)buffer_index * MAX_TX_SQUARE;
        }
    }

    return EB_ErrorNone;
}""",
        """        if (buffer_index < ctx->max_nics) {
            ctx->cand_bf_ptr_array[buffer_index]->dct_dct_coeff = ctx->cand_dct_dct_coeff +
                (size_t)buffer_index * MAX_TX_SQUARE;
        }
    }
    fcve_alloc_tag = fcve_prev_tag;

    return EB_ErrorNone;
}""",
    )


def instrument_resource_manager(root: Path) -> None:
    path = root / "Source/Lib/Codec/sys_resource_manager.c"
    replace_once(
        path,
        "#include <stdlib.h>\n",
        '#include <stdlib.h>\n#include <stdio.h>\nextern const char* fcve_alloc_tag;\nextern long long fcve_now_us(void);\n',
    )
    replace_once(
        path,
        """    uint32_t    wrapper_index;
    EbErrorType return_error = EB_ErrorNone;
    resource_ptr->dctor      = svt_system_resource_dctor;

    resource_ptr->object_total_count = object_total_count;

    // Allocate array for wrapper pointers""",
        """    uint32_t    wrapper_index;
    EbErrorType return_error = EB_ErrorNone;
    const char* fcve_prev_tag = fcve_alloc_tag;
    const char* fcve_resource_tag = fcve_alloc_tag ? fcve_alloc_tag : "unknown_pool";
    resource_ptr->dctor      = svt_system_resource_dctor;

    resource_ptr->object_total_count = object_total_count;

    fprintf(stderr, "FCVE_RESOURCE t_us=%lld ptr=%p count=%u tag=%s\\n",
            fcve_now_us(), (void*)resource_ptr, object_total_count, fcve_resource_tag);

    // Allocate array for wrapper pointers""",
    )
    replace_once(
        path,
        """    // Initialize the Full Queue
    if (consumer_process_total_count) {""",
        """    fcve_alloc_tag = fcve_resource_tag;
    // Initialize the Full Queue
    if (consumer_process_total_count) {""",
    )
    replace_once(
        path,
        """    } else {
        resource_ptr->full_queue = NULL;
    }

    return return_error;
}""",
        """    } else {
        resource_ptr->full_queue = NULL;
    }
    fcve_alloc_tag = fcve_prev_tag;

    return return_error;
}""",
    )
    # TAKE: normal path, after pop from empty fifo.
    replace_once(
        path,
        "    svt_fifo_pop_front(empty_fifo_ptr, wrapper_dbl_ptr);",
        """    svt_fifo_pop_front(empty_fifo_ptr, wrapper_dbl_ptr);
    fprintf(stderr, "FCVE_TAKE t_us=%lld resource=%p obj=%p\\n", fcve_now_us(),
            (void*)(*wrapper_dbl_ptr)->system_resource_ptr, (void*)*wrapper_dbl_ptr);""",
    )
    # RETURN: normal release paths push back onto empty queue.
    needle = "        svt_muxing_queue_object_push_front(object_ptr->system_resource_ptr->empty_queue, object_ptr);"
    text = path.read_text()
    count = text.count(needle)
    if count < 1:
        raise SystemExit("return push marker missing")
    replacement = """        fprintf(stderr, "FCVE_RETURN t_us=%lld resource=%p obj=%p\\n", fcve_now_us(),
                (void*)object_ptr->system_resource_ptr, (void*)object_ptr);
""" + needle
    path.write_text(text.replace(needle, replacement))


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: instrument_live_at_peak.py <encoder-source-root>")
    root = Path(sys.argv[1])
    instrument_malloc_header(root)
    instrument_enc_handle(root)
    instrument_pcs(root)
    instrument_md(root)
    instrument_resource_manager(root)
    print("instrumentation applied")


if __name__ == "__main__":
    main()
