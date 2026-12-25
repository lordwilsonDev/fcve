#!/usr/bin/env python3
"""Instrument accepted/ordered encoder with lightweight PCS lifecycle trace events."""
import argparse
from pathlib import Path

from apply_candidate import replace_once


def patch_trace(root: Path) -> None:
    pcs_h = root / "Source/Lib/Codec/pcs.h"
    pcs_h.write_text(
        pcs_h.read_text()
        + "\nvoid svt_pcs_trace_event(const char* kind, unsigned frame, const void* ptr, const void* ptr2);\n"
    )
    pcs_c = root / "Source/Lib/Codec/pcs.c"
    replace_once(
        pcs_c,
        "#include <stdlib.h>\n",
        "#include <stdlib.h>\n#include <stdio.h>\n#include <time.h>\n",
    )
    pcs_c.write_text(
        pcs_c.read_text()
        + """

void svt_pcs_trace_event(const char* kind, unsigned frame, const void* ptr, const void* ptr2) {
    if (!getenv("SVT_PCS_TRACE")) {
        return;
    }
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    fprintf(stderr, "PCS_TRACE %s frame=%u ptr=%p ptr2=%p t=%ld.%09ld",
            kind, frame, ptr, ptr2, (long)ts.tv_sec, ts.tv_nsec);
    fputc(10, stderr);
}
"""
    )
    replace_once(
        pcs_c,
        """    if (pool_err != EB_ErrorNone) {
        return pool_err;
    }
    for (sb_index = 0; sb_index < object_ptr->init_b64_total_count; ++sb_index) {""",
        """    if (pool_err != EB_ErrorNone) {
        return pool_err;
    }
    svt_pcs_trace_event("COEFF_SET_ALLOC", 0, object_ptr, object_ptr->quantized_coeff_pool.backing);
    for (sb_index = 0; sb_index < object_ptr->init_b64_total_count; ++sb_index) {""",
    )
    replace_once(
        pcs_c,
        """    EB_DELETE(obj->recon_pic_16bit);
    EB_DELETE(obj->recon_pic);
    // quantized_coeff[] descriptors are borrowed from the pool; free the pool backing +""",
        """    svt_pcs_trace_event("COEFF_SET_FREE", 0, obj, obj->quantized_coeff_pool.backing);
    EB_DELETE(obj->recon_pic_16bit);
    EB_DELETE(obj->recon_pic);
    // quantized_coeff[] descriptors are borrowed from the pool; free the pool backing +""",
    )
    replace_once(
        root / "Source/Lib/Codec/resource_coordination_process.c",
        """        svt_get_empty_object(context_ptr->picture_control_set_fifo_ptr, &pcs_wrapper);

        // Parent PCS is released by the Rate Control after passing through""",
        """        svt_get_empty_object(context_ptr->picture_control_set_fifo_ptr, &pcs_wrapper);
        svt_pcs_trace_event("PARENT_PCS_GET", 0, pcs_wrapper, NULL);

        // Parent PCS is released by the Rate Control after passing through""",
    )
    replace_once(
        root / "Source/Lib/Codec/rc_process.c",
        """    svt_release_object(ppcs->scs_wrapper);
    svt_release_object(rc_tasks->pcs_wrapper);
}""",
        """    svt_release_object(ppcs->scs_wrapper);
    svt_pcs_trace_event("PARENT_PCS_PUT", 0, rc_tasks->pcs_wrapper, NULL);
    svt_release_object(rc_tasks->pcs_wrapper);
}""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_manager_process.c",
        """        EbObjectWrapper* enc_dec_wrapper;
        svt_get_empty_object(context_ptr->recon_coef_fifo_ptr, &enc_dec_wrapper);
        // Child PCS is released by Packetization
        svt_object_inc_live_count(enc_dec_wrapper, 1);
        EncDecSet* enc_dec_ptr = (EncDecSet*)enc_dec_wrapper->object_ptr;""",
        """        EbObjectWrapper* enc_dec_wrapper;
        svt_get_empty_object(context_ptr->recon_coef_fifo_ptr, &enc_dec_wrapper);
        svt_pcs_trace_event("ENC_DEC_GET", entry_ppcs->picture_number, enc_dec_wrapper, NULL);
        // Child PCS is released by Packetization
        svt_object_inc_live_count(enc_dec_wrapper, 1);
        EncDecSet* enc_dec_ptr = (EncDecSet*)enc_dec_wrapper->object_ptr;""",
    )
    replace_once(
        root / "Source/Lib/Codec/pic_manager_process.c",
        """        EbObjectWrapper* child_pcs_wrapper;
        svt_get_empty_object(context_ptr->picture_control_set_fifo_ptr, &child_pcs_wrapper);

        // Child PCS is released by Packetization
        svt_object_inc_live_count(child_pcs_wrapper, 1);""",
        """        EbObjectWrapper* child_pcs_wrapper;
        svt_get_empty_object(context_ptr->picture_control_set_fifo_ptr, &child_pcs_wrapper);
        svt_pcs_trace_event("CHILD_PCS_GET", entry_ppcs->picture_number, child_pcs_wrapper, NULL);

        // Child PCS is released by Packetization
        svt_object_inc_live_count(child_pcs_wrapper, 1);""",
    )
    replace_once(
        root / "Source/Lib/Codec/packetization_process.c",
        """    svt_release_object(pcs->ppcs->enc_dec_ptr->enc_dec_wrapper); // Child
    // Release the Parent PCS then the Child PCS
    assert(entropy_coding_results_ptr->pcs_wrapper->live_count == 1);
    svt_release_object(entropy_coding_results_ptr->pcs_wrapper); // Child""",
        """    svt_pcs_trace_event("ENC_DEC_PUT", pcs->picture_number, pcs->ppcs->enc_dec_ptr->enc_dec_wrapper, NULL);
    svt_release_object(pcs->ppcs->enc_dec_ptr->enc_dec_wrapper); // Child
    // Release the Parent PCS then the Child PCS
    assert(entropy_coding_results_ptr->pcs_wrapper->live_count == 1);
    svt_pcs_trace_event("CHILD_PCS_PUT", pcs->picture_number, entropy_coding_results_ptr->pcs_wrapper, NULL);
    svt_release_object(entropy_coding_results_ptr->pcs_wrapper); // Child""",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    args = parser.parse_args()
    patch_trace(args.encoder.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
