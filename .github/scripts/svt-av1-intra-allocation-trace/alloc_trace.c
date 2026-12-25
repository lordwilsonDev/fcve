/*
 * Diagnostic-only allocation tracer for the SVT-AV1 all-intra memory study.
 *
 * This file is copied into the encoder source tree by instrument.py and is
 * linked only in the traced CI build. It records EB_MALLOC/EB_CALLOC and
 * aligned family allocations and frees with CLOCK_MONOTONIC timestamps.
 */
#define _GNU_SOURCE
#include "alloc_trace.h"

#include <dlfcn.h>
#include <execinfo.h>
#include <link.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

static FILE* g_log;
static int g_enabled;
static uint64_t g_seq;
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static unsigned long g_base;

static __thread char g_stage[64];
static __thread int g_stage_ready;
static __thread void* g_owner;
static __thread void* g_resource;
static __thread char g_label[8][64];
static __thread int g_label_depth;

static int phdr_cb(struct dl_phdr_info* info, size_t size, void* data) {
    (void)size;
    if (info->dlpi_name == NULL || info->dlpi_name[0] == '\0') {
        *(unsigned long*)data = (unsigned long)info->dlpi_addr;
        return 1;
    }
    return 0;
}

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static const char* stage_name(void) {
    if (!g_stage_ready) {
        char name[64] = {0};
        if (pthread_getname_np(pthread_self(), name, sizeof(name)) != 0 || name[0] == '\0') {
            char path[64];
            snprintf(path, sizeof(path), "/proc/self/task/%ld/comm", (long)syscall(SYS_gettid));
            FILE* f = fopen(path, "r");
            if (f) {
                if (fgets(name, sizeof(name), f)) {
                    size_t n = strlen(name);
                    while (n && (name[n - 1] == '\n' || name[n - 1] == '\r'))
                        name[--n] = '\0';
                }
                fclose(f);
            }
        }
        if (name[0] == '\0')
            snprintf(name, sizeof(name), "tid-%ld", (long)syscall(SYS_gettid));
        strncpy(g_stage, name, sizeof(g_stage) - 1);
        g_stage[sizeof(g_stage) - 1] = '\0';
        g_stage_ready = 1;
    }
    return g_stage;
}

static const char* label_name(void) {
    if (g_label_depth > 0)
        return g_label[g_label_depth - 1];
    return "-";
}

static const char* base_name(const char* path) {
    if (!path)
        return "?";
    const char* slash = strrchr(path, '/');
    return slash ? slash + 1 : path;
}

static void format_stack(char* out, size_t out_size) {
    void* frames[16];
    int n = backtrace(frames, 16);
    size_t pos = 0;
    out[0] = '\0';
    for (int i = 0; i < n && pos + 24 < out_size; ++i) {
        int added = snprintf(out + pos, out_size - pos, "%s0x%lx", i ? "," : "", (unsigned long)frames[i]);
        if (added <= 0)
            break;
        pos += (size_t)added;
    }
}

static void emit(const char* fmt, ...) {
    if (!g_enabled)
        return;
    char body[4096];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(body, sizeof(body), fmt, ap);
    va_end(ap);
    uint64_t ts = now_ns();
    pthread_mutex_lock(&g_lock);
    uint64_t seq = ++g_seq;
    fprintf(g_log, "%llu\t%llu\t%s\n", (unsigned long long)seq, (unsigned long long)ts, body);
    pthread_mutex_unlock(&g_lock);
}

__attribute__((constructor)) static void svt_trace_start(void) {
    const char* path = getenv("SVT_TRACE_LOG");
    if (!path || !*path)
        return;
    g_base = 0;
    dl_iterate_phdr(phdr_cb, &g_base);
    g_log = fopen(path, "w");
    if (!g_log)
        return;
    setvbuf(g_log, NULL, _IOFBF, 1 << 20);
    g_enabled = 1;
    emit("META\t%d\t0x%lx\tCLOCK_MONOTONIC\t1", (int)getpid(), g_base);
}

__attribute__((destructor)) static void svt_trace_finish(void) {
    if (!g_enabled)
        return;
    emit("END\t%s", stage_name());
    pthread_mutex_lock(&g_lock);
    if (g_log) {
        fflush(g_log);
        fclose(g_log);
    }
    g_log = NULL;
    g_enabled = 0;
    pthread_mutex_unlock(&g_lock);
}

void svt_trace_alloc(void* ptr, size_t size, const char* kind, const char* file, int line) {
    if (!g_enabled)
        return;
    char stack[1024];
    format_stack(stack, sizeof(stack));
    emit("A\t%s\t%s\t0x%lx\t%zu\t0x%lx\t0x%lx\t%s\t%s:%d\t%s",
         stage_name(), kind, (unsigned long)ptr, size, (unsigned long)g_owner, (unsigned long)g_resource,
         label_name(), base_name(file), line, stack);
}

void svt_trace_free(void* ptr) {
    if (!g_enabled || !ptr)
        return;
    emit("F\t%s\t0x%lx", stage_name(), (unsigned long)ptr);
}

void svt_trace_object_begin(void* wrapper, void* resource, void* creator) {
    if (!g_enabled)
        return;
    g_owner = wrapper;
    g_resource = resource;
    char symbol[192] = "-";
    Dl_info info;
    if (creator && dladdr(creator, &info) && info.dli_sname)
        snprintf(symbol, sizeof(symbol), "%s", info.dli_sname);
    emit("OBJ_BEGIN\t%s\t0x%lx\t0x%lx\t0x%lx\t%s", stage_name(), (unsigned long)wrapper,
         (unsigned long)resource, (unsigned long)creator, symbol);
}

void svt_trace_object_end(void* wrapper, void* object_ptr) {
    if (!g_enabled)
        return;
    emit("OBJ_END\t%s\t0x%lx\t0x%lx", stage_name(), (unsigned long)wrapper, (unsigned long)object_ptr);
    g_owner = NULL;
    g_resource = NULL;
}

void svt_trace_pool_event(const char* event, void* wrapper, void* resource) {
    if (!g_enabled || !wrapper)
        return;
    char stack[1024];
    format_stack(stack, sizeof(stack));
    emit("P\t%s\t%s\t0x%lx\t0x%lx\t%s", stage_name(), event, (unsigned long)wrapper,
         (unsigned long)resource, stack);
}

void svt_trace_label_push(const char* label) {
    if (!label || g_label_depth >= 8)
        return;
    strncpy(g_label[g_label_depth], label, sizeof(g_label[0]) - 1);
    g_label[g_label_depth][sizeof(g_label[0]) - 1] = '\0';
    g_label_depth++;
}

void svt_trace_label_pop(void) {
    if (g_label_depth > 0)
        g_label_depth--;
}
