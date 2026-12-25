#!/usr/bin/env python3
"""Apply the early coefficient release behind an off-by-default runtime option.

The source transform applies the accepted patch, the coefficient pool lifecycle
helpers, and the madvise early release, then adds `--low-memory-release` (API
field `low_memory_release`, config key `low-memory-release`, default 0).
When the option is 0, release and ensure calls are disabled and behavior stays
the accepted path. Guard mode adds the PROT_NONE poisoned-backing checks.
"""
import argparse
from pathlib import Path

import apply_release_variant as arv
from apply_candidate import apply_accepted, apply_coefficient_candidate, replace_once


def add_runtime_option(root: Path) -> None:
    replace_once(
        root / "Source/API/EbSvtAv1Enc.h",
        "    bool avif;\n",
        "    bool avif;\n"
        "\n"
        "    /* @brief Release idle coefficient-buffer pages after entropy coding on all-intra lp2 encodes.\n"
        "     * This lowers 4K peak RSS by about 81 MiB and costs about 3.3-3.9% wall time.\n"
        "     * On ARM64 this is the only setting that passes the 260 MiB swap-off cap.\n"
        "     * Default is false. Output bytes are unchanged. */\n"
        "    bool low_memory_release;\n",
    )
    replace_once(
        root / "Source/Lib/Globals/enc_settings.c",
        "    config_ptr->avif                              = false;\n",
        "    config_ptr->avif                              = false;\n"
        "    config_ptr->low_memory_release                = false;\n",
    )
    replace_once(
        root / "Source/Lib/Globals/enc_settings.c",
        "        {\"avif\", &config_struct->avif},\n",
        "        {\"avif\", &config_struct->avif},\n"
        "        {\"low-memory-release\", &config_struct->low_memory_release},\n",
    )
    replace_once(
        root / "Source/Lib/Globals/enc_handle.c",
        "    scs->static_config.recon_enabled = config_struct->recon_enabled;\n",
        "    scs->static_config.recon_enabled = config_struct->recon_enabled;\n"
        "    scs->static_config.low_memory_release = config_struct->low_memory_release;\n",
    )
    replace_once(
        root / "Source/App/app_config.c",
        "#define AVIF_TOKEN \"--avif\"\n",
        "#define AVIF_TOKEN \"--avif\"\n"
        "#define LOW_MEMORY_RELEASE_TOKEN \"--low-memory-release\"\n",
    )
    replace_once(
        root / "Source/App/app_config.c",
        "    {AVIF_TOKEN, \"Enable still-picture coding, default is 0 [0-1]\"},\n",
        "    {AVIF_TOKEN, \"Enable still-picture coding, default is 0 [0-1]\"},\n"
        "    {LOW_MEMORY_RELEASE_TOKEN, \"Release coefficient pages after entropy coding to cut peak RSS, default is 0 [0-1]\"},\n",
    )
    replace_once(
        root / "Source/App/app_config.c",
        "    {AVIF_TOKEN, \"Avif\", set_cfg_generic_token},\n",
        "    {AVIF_TOKEN, \"Avif\", set_cfg_generic_token},\n"
        "    {LOW_MEMORY_RELEASE_TOKEN, \"LowMemoryRelease\", set_cfg_generic_token},\n",
    )
    replace_once(
        root / "Source/Lib/Codec/pcs.c",
        "    return scs->allintra && scs->static_config.pred_structure == ALL_INTRA && scs->lp == 2 &&\n"
        "        !scs->static_config.avif && !scs->static_config.recon_enabled;\n",
        "    return scs->allintra && scs->static_config.pred_structure == ALL_INTRA && scs->lp == 2 &&\n"
        "        !scs->static_config.avif && !scs->static_config.recon_enabled &&\n"
        "        scs->static_config.low_memory_release;\n",
    )
    docs = root / "Docs/Parameters.md"
    replace_once(
        docs,
        "| **Lossless**                     | --lossless                 | [0-1]          | 0           | Enable lossless coding |\n",
        "| **Lossless**                     | --lossless                 | [0-1]          | 0           | Enable lossless coding |\n"
        "| **LowMemoryRelease**             | --low-memory-release       | [0-1]          | 0           | Release coefficient-buffer pages after entropy coding on all-intra lp2 encodes. Saves about 81 MiB peak RSS at about 3.3-3.9% more wall time. Output bytes are unchanged. On ARM64 this is the only setting that passes the 260 MiB swap-off cap. |\n",
    )
    replace_once(
        docs,
        "#### **Super-Resolution**\n",
        "#### **LowMemoryRelease**\n\n"
        "`--low-memory-release 1` releases the coefficient-buffer pages at the end of entropy coding\n"
        "for 4K all-intra `--lp 2 --pred-struct 0` encodes (not `--avif`, `--recon` off).\n"
        "The pages return to the OS and are faulted back in on the next frame.\n\n"
        "- Peak memory: sampled peak RSS falls by 80.6-82.1 MiB on the 4K 120-frame fixture.\n"
        "- Wall cost: about +3.3% to +3.9% wall time versus the accepted build; user CPU is unchanged.\n"
        "- Cap test: with the option on, the 260 MiB swap-off cap passes 3/3 on x86-64 and 3/3 on ARM64.\n"
        "  The accepted build fails this cap on ARM64 (0/3) and does not pass reliably on x86-64.\n"
        "- Output: byte-identical IVF and decoded-frame MD5 to upstream with the option on or off.\n"
        "- Default is 0; the default path stays on the accepted build path.\n\n"
        "An example command line is:\n\n"
        "```bash\n"
        "SvtAv1EncApp -i in.y4m -b out.ivf --preset 9 --crf 30 --lp 2 --pred-struct 0 --keyint 1 --low-memory-release 1\n"
        "```\n\n"
        "#### **Super-Resolution**\n",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    parser.add_argument("--guard", action="store_true")
    args = parser.parse_args()
    root = args.encoder.resolve()
    apply_accepted(root)
    apply_coefficient_candidate(root)
    arv.patch_pool_struct(root, reuse=False)
    arv.patch_common(root, "madvise", args.guard)
    arv.patch_early_ec(root)
    add_runtime_option(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
