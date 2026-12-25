#!/usr/bin/env python3
"""Ordering experiment: use one parent PCS, one child PCS and one EncDecSet for
all-intra lp2 so only one coefficient backing exists. No early release is added;
the single backing is reused across frames, so its pages stay resident.
"""
import argparse
from pathlib import Path

from apply_candidate import apply_accepted, replace_once


def apply_order_one_pcs(root: Path) -> None:
    replace_once(
        root / "Source/Lib/Globals/enc_handle.c",
        """    if (scs->static_config.avif) {
        scs->input_buffer_fifo_init_count              = 4;""",
        """    const bool single_intra_pcs = scs->allintra && scs->static_config.pred_structure == ALL_INTRA &&
        lp == PARALLEL_LEVEL_2 && !scs->static_config.avif && !scs->static_config.recon_enabled;
    if (single_intra_pcs) {
        scs->picture_control_set_pool_init_count       = 1;
        scs->picture_control_set_pool_init_count_child = 1;
        scs->enc_dec_pool_init_count                   = 1;
    }
    if (scs->static_config.avif) {
        scs->input_buffer_fifo_init_count              = 4;""",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    args = parser.parse_args()
    root = args.encoder.resolve()
    apply_accepted(root)
    apply_order_one_pcs(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
