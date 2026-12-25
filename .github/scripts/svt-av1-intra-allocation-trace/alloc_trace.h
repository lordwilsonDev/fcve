#ifndef SVT_ALLOC_TRACE_H
#define SVT_ALLOC_TRACE_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

void svt_trace_alloc(void* ptr, size_t size, const char* kind, const char* file, int line);
void svt_trace_free(void* ptr);
void svt_trace_object_begin(void* wrapper, void* resource, void* creator);
void svt_trace_object_end(void* wrapper, void* object_ptr);
void svt_trace_pool_event(const char* event, void* wrapper, void* resource);
void svt_trace_label_push(const char* label);
void svt_trace_label_pop(void);

#ifdef __cplusplus
}
#endif

#endif
