#!/usr/bin/env python3
"""Apply the early coefficient release with one of three backing-release methods.

Methods (same release point: end of EC):
  free     single free()/munmap call at the early return point (control)
  madvise  madvise(MADV_DONTNEED) the existing backing; keep mapping and descriptors
  reuse    keep the pages in a small process reuse pool; next frame takes them back

Guard mode poisons the released pages with PROT_NONE. Negative control
SVT_COEFF_GUARD_NEGATIVE=1 forces one stale read after release and must fault.
"""
import argparse
from pathlib import Path

from apply_candidate import apply_accepted, apply_coefficient_candidate, replace_once


def patch_pool_struct(root: Path, reuse: bool) -> None:
    # The coefficient candidate has already expanded the struct; add lifecycle fields.
    replace_once(
        root / "Source/Lib/Codec/pic_buffer_desc.h",
        """    EbPictureBufferDescInitData init_data; // fixed-layout pools can rebuild `backing`
    bool                        is_var; // descriptors use per-slot init data
} SvtPicBufDescPool;""",
        """    EbPictureBufferDescInitData init_data; // fixed-layout pools can rebuild `backing`
    bool                        is_var; // descriptors use per-slot init data
    size_t                      backing_sz;
    bool                        backing_guarded;
    bool                        backing_released;
} SvtPicBufDescPool;""",
    )
    if reuse:
        replace_once(
            root / "Source/Lib/Codec/pic_buffer_desc.h",
            "void        svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool);",
            """void        svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool);
void*       svt_aom_reuse_take(size_t alloc_size, int kind);
void        svt_aom_reuse_put(void* raw, size_t alloc_size, int kind);
void        svt_aom_reuse_clear(void);""",
        )


def patch_common(root: Path, mode: str, guard: bool) -> None:
    src = root / "Source/Lib/Codec/pic_buffer_desc.c"
    replace_once(
        src,
        '#include <stdlib.h>\n#include <string.h>\n\n#include "pic_buffer_desc.h"',
        '#include <stdlib.h>\n#include <string.h>\n#include <sys/mman.h>\n#include <unistd.h>\n\n#include "pic_buffer_desc.h"',
    )
    replace_once(
        src,
        """    pool->count   = count;
    pool->backing = NULL;
    pool->descs   = NULL;
    pool->is_var  = (stride != 0);
    memset(&pool->init_data, 0, sizeof(pool->init_data));""",
        """    pool->count            = count;
    pool->backing          = NULL;
    pool->descs            = NULL;
    pool->is_var           = (stride != 0);
    pool->backing_sz       = 0;
    pool->backing_guarded  = false;
    pool->backing_released = false;
    memset(&pool->init_data, 0, sizeof(pool->init_data));""",
    )

    if mode == "reuse":
        reuse_code = """#define SVT_PIC_BUF_REUSE_SLOTS 4
typedef struct {
    void*  raw;
    size_t alloc_size;
    int    kind; // 0 plain malloc, 1 aligned malloc, 2 guard mmap
} SvtPicBufReuseSlot;

static SvtPicBufReuseSlot g_reuse_slots[SVT_PIC_BUF_REUSE_SLOTS];
static volatile int       g_reuse_lock = 0;

static void reuse_lock(void) {
    while (__atomic_test_and_set(&g_reuse_lock, __ATOMIC_ACQUIRE)) {
    }
}

static void reuse_unlock(void) {
    __atomic_clear(&g_reuse_lock, __ATOMIC_RELEASE);
}

void* svt_aom_reuse_take(size_t alloc_size, int kind) {
    void* raw = NULL;
    reuse_lock();
    for (int i = 0; i < SVT_PIC_BUF_REUSE_SLOTS; ++i) {
        if (g_reuse_slots[i].raw && g_reuse_slots[i].kind == kind &&
            g_reuse_slots[i].alloc_size == alloc_size) {
            raw = g_reuse_slots[i].raw;
            g_reuse_slots[i].raw = NULL;
            break;
        }
    }
    reuse_unlock();
    if (!raw) {
        return NULL;
    }
    if (kind == 1) {
        uint8_t* aligned = (uint8_t*)align_addr((uint8_t*)raw + ADDRESS_STORAGE_SIZE, ALVALUE);
        set_actual_malloc_address(aligned, raw);
        return aligned;
    }
    return raw;
}

void svt_aom_reuse_put(void* raw, size_t alloc_size, int kind) {
    if (!raw) {
        return;
    }
    bool keep = false;
    reuse_lock();
    // Keep one slot per (kind, size). If that slot is full, free the incoming copy.
    bool already_full = false;
    for (int i = 0; i < SVT_PIC_BUF_REUSE_SLOTS; ++i) {
        if (g_reuse_slots[i].raw && g_reuse_slots[i].kind == kind &&
            g_reuse_slots[i].alloc_size == alloc_size) {
            already_full = true;
            break;
        }
    }
    if (!already_full) {
        for (int i = 0; i < SVT_PIC_BUF_REUSE_SLOTS; ++i) {
            if (!g_reuse_slots[i].raw) {
                g_reuse_slots[i].raw        = raw;
                g_reuse_slots[i].alloc_size = alloc_size;
                g_reuse_slots[i].kind       = kind;
                keep                        = true;
                break;
            }
        }
    }
    reuse_unlock();
    if (!keep) {
        if (kind == 2) {
            munmap(raw, alloc_size);
        } else {
            svt_free(raw);
        }
    }
}

void svt_aom_reuse_clear(void) {
    reuse_lock();
    for (int i = 0; i < SVT_PIC_BUF_REUSE_SLOTS; ++i) {
        if (g_reuse_slots[i].raw) {
            if (g_reuse_slots[i].kind == 2) {
                munmap(g_reuse_slots[i].raw, g_reuse_slots[i].alloc_size);
            } else {
                svt_free(g_reuse_slots[i].raw);
            }
            g_reuse_slots[i].raw = NULL;
        }
    }
    reuse_unlock();
}

"""
        replace_once(
            src,
            "// ---- Picture-buffer pool ----\n",
            "// ---- Picture-buffer pool ----\n" + reuse_code,
        )

    # Allocation: replace the single backing allocation with mode-specific code.
    if mode == "free" and not guard:
        alloc_new = """    if (total == 0) {
        return EB_ErrorNone;
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);
    pool->backing_sz = (size_t)total;
    pool->backing_released = false;

    uint64_t offset = 0;"""
    elif (mode == "free" and guard) or (mode == "madvise" and guard):
        alloc_new = """    if (total == 0) {
        return EB_ErrorNone;
    }
    const size_t guard_sz = (size_t)((total + 4095) & ~(uint64_t)4095);
    void* const  guard_map = mmap(NULL, guard_sz, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (guard_map == MAP_FAILED) {
        return EB_ErrorInsufficientResources;
    }
    pool->backing          = (uint8_t*)guard_map;
    pool->backing_sz       = guard_sz;
    pool->backing_guarded  = true;
    pool->backing_released = false;

    uint64_t offset = 0;"""
    elif mode == "madvise":
        alloc_new = """    if (total == 0) {
        return EB_ErrorNone;
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);
    pool->backing_sz       = (size_t)total;
    pool->backing_guarded  = false;
    pool->backing_released = false;

    uint64_t offset = 0;"""
    elif mode == "reuse" and not guard:
        alloc_new = """    if (total == 0) {
        return EB_ErrorNone;
    }
    const size_t alloc_sz = get_aligned_malloc_size((size_t)total, ALVALUE);
    pool->backing = (uint8_t*)svt_aom_reuse_take(alloc_sz, 1);
    if (!pool->backing) {
        EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);
    }
    pool->backing_sz       = (size_t)total;
    pool->backing_guarded  = false;
    pool->backing_released = false;

    uint64_t offset = 0;"""
    else:  # reuse + guard
        alloc_new = """    if (total == 0) {
        return EB_ErrorNone;
    }
    const size_t guard_sz = (size_t)((total + 4095) & ~(uint64_t)4095);
    pool->backing = (uint8_t*)svt_aom_reuse_take(guard_sz, 2);
    if (pool->backing) {
        if (mprotect(pool->backing, guard_sz, PROT_READ | PROT_WRITE) != 0) {
            abort();
        }
    } else {
        void* const guard_map = mmap(NULL, guard_sz, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (guard_map == MAP_FAILED) {
            return EB_ErrorInsufficientResources;
        }
        pool->backing = (uint8_t*)guard_map;
    }
    pool->backing_sz       = guard_sz;
    pool->backing_guarded  = true;
    pool->backing_released = false;

    uint64_t offset = 0;"""
    replace_once(
        src,
        """    if (total == 0) {
        return EB_ErrorNone;
    }
    EB_MALLOC_ALIGNED_ARRAY(pool->backing, total);

    uint64_t offset = 0;""",
        alloc_new,
    )

    # Dctor with optional reuse-cache cleanup.
    clear_line = "    svt_aom_reuse_clear();\n" if mode == "reuse" else ""
    replace_once(
        src,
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
        f"""void svt_aom_pic_buf_desc_pool_dctor(SvtPicBufDescPool* pool) {{
    if (!pool) {{
        return;
    }}
    if (pool->backing) {{
        if (pool->backing_guarded) {{
            munmap(pool->backing, pool->backing_sz);
        }} else {{
            EB_FREE_ALIGNED_ARRAY(pool->backing);
        }}
    }}
    pool->backing          = NULL;
    pool->backing_sz       = 0;
    pool->backing_guarded  = false;
    pool->backing_released = false;
{clear_line}    EB_FREE_ARRAY(pool->descs);
    pool->count  = 0;
    pool->is_var = false;
    memset(&pool->init_data, 0, sizeof(pool->init_data));
}}""",
    )

    base_ensure = """EbErrorType svt_aom_pic_buf_desc_pool_ensure_backing(SvtPicBufDescPool* pool) {
    if (!pool || pool->count == 0 || pool->backing) {
        return EB_ErrorNone;
    }
    if (pool->is_var) {
        return EB_ErrorInsufficientResources;
    }
    return svt_pic_buf_desc_pool_alloc_backing(pool);
}"""
    if mode == "madvise":
        ensure_new = """EbErrorType svt_aom_pic_buf_desc_pool_ensure_backing(SvtPicBufDescPool* pool) {
    if (!pool || pool->count == 0) {
        return EB_ErrorNone;
    }
    if (pool->backing && pool->backing_released) {
        if (pool->backing_guarded) {
            if (mprotect(pool->backing, pool->backing_sz, PROT_READ | PROT_WRITE) != 0) {
                abort();
            }
        }
        pool->backing_released = false;
        return EB_ErrorNone;
    }
    if (pool->backing) {
        return EB_ErrorNone;
    }
    if (pool->is_var) {
        return EB_ErrorInsufficientResources;
    }
    return svt_pic_buf_desc_pool_alloc_backing(pool);
}"""
    else:
        ensure_new = base_ensure
    replace_once(src, base_ensure, ensure_new)

    base_release = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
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
}"""
    desc_clear = """    for (uint32_t i = 0; i < pool->count; ++i) {
        EbPictureBufferDesc* desc = &pool->descs[i];
        desc->buffer_alloc     = NULL;
        desc->buffer_alloc_raw = NULL;
        desc->y_buffer         = NULL;
        desc->u_buffer         = NULL;
        desc->v_buffer         = NULL;
        desc->y_buffer_bit_inc = NULL;
        desc->u_buffer_bit_inc = NULL;
        desc->v_buffer_bit_inc = NULL;
    }"""
    if mode == "madvise":
        if guard:
            release_new = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing || pool->backing_released) {
        return;
    }
    (void)madvise(pool->backing, pool->backing_sz, MADV_DONTNEED);
    if (mprotect(pool->backing, pool->backing_sz, PROT_NONE) != 0) {
        fprintf(stderr, "coefficient guard: mprotect failed\\n");
        abort();
    }
    pool->backing_released = true;
    if (getenv("SVT_COEFF_GUARD_NEGATIVE")) {
        volatile uint8_t guard_probe = ((volatile uint8_t*)pool->backing)[0];
        (void)guard_probe;
    }
}"""
        else:
            release_new = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing || pool->backing_released) {
        return;
    }
    void* const raw = get_actual_malloc_address(pool->backing);
    const uintptr_t lo = ((uintptr_t)raw + 4095) & ~(uintptr_t)4095;
    const uintptr_t hi = ((uintptr_t)raw + get_aligned_malloc_size(pool->backing_sz, ALVALUE)) & ~(uintptr_t)4095;
    if (hi > lo) {
        (void)madvise((void*)lo, (size_t)(hi - lo), MADV_DONTNEED);
    }
    pool->backing_released = true;
}"""
    elif mode == "reuse":
        if guard:
            release_new = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing) {
        return;
    }
    uint8_t* const released = pool->backing;
    const size_t   guard_sz = pool->backing_sz;
    (void)madvise(released, guard_sz, MADV_DONTNEED);
    if (mprotect(released, guard_sz, PROT_NONE) != 0) {
        fprintf(stderr, "coefficient guard: mprotect failed\\n");
        abort();
    }
    pool->backing     = NULL;
    pool->backing_sz  = 0;
    svt_aom_reuse_put(released, guard_sz, 2);
    if (getenv("SVT_COEFF_GUARD_NEGATIVE")) {
        volatile uint8_t guard_probe = ((volatile uint8_t*)released)[0];
        (void)guard_probe;
    }
""" + desc_clear + "\n}"
        else:
            release_new = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing) {
        return;
    }
    uint8_t* const released = pool->backing;
    const size_t   total    = pool->backing_sz;
    void* const    raw      = get_actual_malloc_address(released);
    const size_t   alloc_sz = get_aligned_malloc_size(total, ALVALUE);
    pool->backing    = NULL;
    pool->backing_sz = 0;
    svt_aom_reuse_put(raw, alloc_sz, 1);
""" + desc_clear + "\n}"
    else:  # free
        if guard:
            release_new = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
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
    pool->backing          = NULL;
    pool->backing_sz       = 0;
    pool->backing_guarded  = false;
    pool->backing_released = false;
    if (getenv("SVT_COEFF_GUARD_NEGATIVE")) {
        volatile uint8_t guard_probe = ((volatile uint8_t*)guarded_backing)[0];
        (void)guard_probe;
    }
""" + desc_clear + "\n}"
        else:
            release_new = """void svt_aom_pic_buf_desc_pool_release_backing(SvtPicBufDescPool* pool) {
    if (!pool || !pool->backing) {
        return;
    }
    EB_FREE_ALIGNED_ARRAY(pool->backing);
    pool->backing_sz       = 0;
    pool->backing_released = false;
""" + desc_clear + "\n}"
    replace_once(src, base_release, release_new)


def patch_early_ec(root: Path) -> None:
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("encoder", type=Path)
    parser.add_argument("--method", choices=("free", "madvise", "reuse"), required=True)
    parser.add_argument("--guard", action="store_true")
    args = parser.parse_args()
    root = args.encoder.resolve()
    apply_accepted(root)
    apply_coefficient_candidate(root)
    patch_pool_struct(root, reuse=args.method == "reuse")
    patch_common(root, args.method, args.guard)
    patch_early_ec(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
