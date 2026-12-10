// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// _twin: the heap twin's view of the collector, which an application's heap
// test reads.
//
// What a collection leaves, as the core's vm.c records it for the heap
// guard (gc_info after every collection, the largest free block in bytes),
// and the largest allocation asked for. The linker wraps gc_collect, gc_alloc
// and gc_realloc (mpconfigvariant.mk), so every collection and allocation is
// seen, whoever makes it.
#include <string.h>

#include "py/runtime.h"
#include "py/gc.h"

static mp_uint_t s_count, s_free, s_max_free, s_max_alloc;

void __real_gc_collect(void);
void *__real_gc_alloc(size_t n_bytes, unsigned int alloc_flags);
void *__real_gc_realloc(void *ptr, size_t n_bytes, bool allow_move);

void __wrap_gc_collect(void) {
    __real_gc_collect();
    gc_info_t info;
    gc_info(&info);
    s_count++;
    s_free = info.free;
    s_max_free = info.max_free * MICROPY_BYTES_PER_GC_BLOCK;
}

#if MICROPY_TWIN_TRACE
// The tracing build (unix_port.sh --trace): each allocation made while
// tracing is on is counted against the chain of bytecode frames that made
// it, innermost first, as (function's bytecode, offset in it). The VM keeps
// that chain without frame objects (twin_trace.patch), and the table is
// static, so tracing allocates nothing on the heap it measures.
#include "py/bc.h"
#include "py/objfun.h"

#define TRACE_DEPTH (16)
#define TRACE_SLOTS (4096)
#define TRACE_LIVE (8192)          // allocations a gc_free may yet name

typedef struct {
    const byte *code[TRACE_DEPTH];
    const mp_module_context_t *ctx[TRACE_DEPTH];
    uint32_t off[TRACE_DEPTH];
    uint32_t calls, bytes, small;   // small: 8-byte requests, a float's size
    uint32_t freed, freed_bytes;    // of them, freed explicitly (a call's frame, a realloc's old block)
} trace_slot_t;

static trace_slot_t s_trace[TRACE_SLOTS];
static bool s_tracing;
static mp_uint_t s_trace_lost;
// Where each traced allocation still held came from, so an explicit free
// (gc_free) is put to its slot: what is freed that way is never the
// collector's work. Keyed by pointer; a collision forgets the older, which
// then counts as left to the collector (the safe side).
static struct { void *ptr; uint32_t slot; uint32_t bytes; } s_live[TRACE_LIVE];

static uint32_t live_index(void *ptr) {
    return ((uint32_t)(uintptr_t)ptr / MICROPY_BYTES_PER_GC_BLOCK) % TRACE_LIVE;
}

static void trace_freed(void *ptr) {
    if (ptr == NULL) {
        return;
    }
    uint32_t i = live_index(ptr);
    if (s_live[i].ptr == ptr) {
        s_live[i].ptr = NULL;
        if (s_tracing) {
            s_trace[s_live[i].slot].freed++;
            s_trace[s_live[i].slot].freed_bytes += s_live[i].bytes;
        }
    }
}

// The slot of the current call chain, or -1 when the table is full.
static int trace(size_t n_bytes) {
    if (!s_tracing) {
        return -1;
    }
    trace_slot_t key;
    memset(&key, 0, sizeof(key));
    const mp_code_state_t *cs = MP_STATE_THREAD(current_code_state);
    uint32_t h = 2166136261u;
    for (int d = 0; cs != NULL && d < TRACE_DEPTH; d++, cs = cs->prev_state) {
        key.code[d] = cs->fun_bc->bytecode;
        key.ctx[d] = cs->fun_bc->context;
        key.off[d] = (uint32_t)(cs->ip - cs->fun_bc->bytecode);
        h = (h ^ (uint32_t)(uintptr_t)key.code[d]) * 16777619u;
        h = (h ^ key.off[d]) * 16777619u;
    }
    for (uint32_t i = 0; i < TRACE_SLOTS; i++) {
        uint32_t at = (h + i) % TRACE_SLOTS;
        trace_slot_t *s = &s_trace[at];
        if (s->calls == 0) {
            memcpy(s->code, key.code, sizeof(key.code));
            memcpy(s->ctx, key.ctx, sizeof(key.ctx));
            memcpy(s->off, key.off, sizeof(key.off));
        } else if (memcmp(s->code, key.code, sizeof(key.code)) || memcmp(s->off, key.off, sizeof(key.off))) {
            continue;
        }
        s->calls++;
        s->bytes += (n_bytes + MICROPY_BYTES_PER_GC_BLOCK - 1) / MICROPY_BYTES_PER_GC_BLOCK * MICROPY_BYTES_PER_GC_BLOCK;
        if (n_bytes == 2 * sizeof(mp_uint_t)) {
            s->small++;
        }
        return (int)at;
    }
    s_trace_lost++;
    return -1;
}

static void trace_held(void *ptr, int slot, size_t n_bytes) {
    if (ptr == NULL || slot < 0) {
        return;
    }
    uint32_t i = live_index(ptr);
    s_live[i].ptr = ptr;
    s_live[i].slot = (uint32_t)slot;
    s_live[i].bytes = (n_bytes + MICROPY_BYTES_PER_GC_BLOCK - 1) / MICROPY_BYTES_PER_GC_BLOCK * MICROPY_BYTES_PER_GC_BLOCK;
}

// (file, function, line) of one frame of a slot, decoded as vm.c does for a
// traceback.
static mp_obj_t trace_frame(const trace_slot_t *s, int d) {
    const byte *ip = s->code[d];
    MP_BC_PRELUDE_SIG_DECODE(ip);
    MP_BC_PRELUDE_SIZE_DECODE(ip);
    const byte *line_info_top = ip + n_info;
    const byte *bytecode_start = ip + n_info + n_cell;
    size_t bc = s->code[d] + s->off[d] - bytecode_start;
    qstr block_name = mp_decode_uint_value(ip);
    for (size_t i = 0; i < 1 + n_pos_args + n_kwonly_args; ++i) {
        ip = mp_decode_uint_skip(ip);
    }
    block_name = s->ctx[d]->constants.qstr_table[block_name];
    qstr source_file = s->ctx[d]->constants.qstr_table[0];
    mp_obj_t t[3] = {
        MP_OBJ_NEW_QSTR(source_file),
        MP_OBJ_NEW_QSTR(block_name),
        mp_obj_new_int_from_uint(mp_bytecode_get_source_line(ip, line_info_top, bc)),
    };
    return mp_obj_new_tuple(3, t);
}

// trace(on): start (clearing the table) or stop tracing.
static mp_obj_t twin_trace(mp_obj_t on) {
    s_tracing = false;
    if (mp_obj_is_true(on)) {
        memset(s_trace, 0, sizeof(s_trace));
        s_trace_lost = 0;
        s_tracing = true;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(twin_trace_obj, twin_trace);

// After trace(False), one slot at a time (the heap is the node's, too small
// for them all at once): trace_dump(-1) is the count of allocations no slot
// was left for; trace_dump(i) for i from 0 is slot i, (calls, bytes, small,
// ((file, function, line), ...)) innermost first, or None when unused, and
// IndexError past the last.
static mp_obj_t twin_trace_dump(mp_obj_t index) {
    s_tracing = false;
    mp_int_t i = mp_obj_get_int(index);
    if (i < 0) {
        return mp_obj_new_int_from_uint(s_trace_lost);
    }
    if (i >= TRACE_SLOTS) {
        mp_raise_type(&mp_type_IndexError);
    }
    const trace_slot_t *s = &s_trace[i];
    if (s->calls == 0) {
        return mp_const_none;
    }
    int depth = 0;
    while (depth < TRACE_DEPTH && s->code[depth] != NULL) {
        depth++;
    }
    mp_obj_t frames = mp_obj_new_tuple(depth, NULL);
    for (int d = 0; d < depth; d++) {
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(frames))->items[d] = trace_frame(s, d);
    }
    mp_obj_t t[6] = {
        mp_obj_new_int_from_uint(s->calls), mp_obj_new_int_from_uint(s->bytes),
        mp_obj_new_int_from_uint(s->small), frames,
        mp_obj_new_int_from_uint(s->freed), mp_obj_new_int_from_uint(s->freed_bytes),
    };
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(twin_trace_dump_obj, twin_trace_dump);
#else
#define trace(n_bytes) (-1)
#define trace_held(ptr, slot, n_bytes) ((void)(slot))
#define trace_freed(ptr)
#endif

void __real_gc_free(void *ptr);

void *__wrap_gc_alloc(size_t n_bytes, unsigned int alloc_flags) {
    if (n_bytes > s_max_alloc) {
        s_max_alloc = n_bytes;
    }
    int slot = trace(n_bytes);
    void *p = __real_gc_alloc(n_bytes, alloc_flags);
    trace_held(p, slot, n_bytes);
    return p;
}

// A realloc is counted as its old block freed and its new size allocated:
// the collector never sees the old block (gc_realloc releases it itself).
void *__wrap_gc_realloc(void *ptr, size_t n_bytes, bool allow_move) {
    if (n_bytes > s_max_alloc) {
        s_max_alloc = n_bytes;
    }
    trace_freed(ptr);
    int slot = trace(n_bytes);
    void *p = __real_gc_realloc(ptr, n_bytes, allow_move);
    trace_held(p, slot, n_bytes);
    return p;
}

void __wrap_gc_free(void *ptr) {
    trace_freed(ptr);
    __real_gc_free(ptr);
}

// (collections, free after the last, largest free block after the last)
static mp_obj_t twin_collections(void) {
    mp_obj_t t[3] = {
        mp_obj_new_int_from_uint(s_count),
        mp_obj_new_int_from_uint(s_free),
        mp_obj_new_int_from_uint(s_max_free),
    };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(twin_collections_obj, twin_collections);

// (free, largest free block) now, without collecting
static mp_obj_t twin_info(void) {
    gc_info_t info;
    gc_info(&info);
    mp_obj_t t[2] = {
        mp_obj_new_int_from_uint(info.free),
        mp_obj_new_int_from_uint(info.max_free * MICROPY_BYTES_PER_GC_BLOCK),
    };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(twin_info_obj, twin_info);

// The largest allocation asked for since the last call; then starts again.
static mp_obj_t twin_max_alloc(void) {
    mp_uint_t n = s_max_alloc;
    s_max_alloc = 0;
    return mp_obj_new_int_from_uint(n);
}
static MP_DEFINE_CONST_FUN_OBJ_0(twin_max_alloc_obj, twin_max_alloc);

static const mp_rom_map_elem_t twin_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__twin) },
    { MP_ROM_QSTR(MP_QSTR_collections), MP_ROM_PTR(&twin_collections_obj) },
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&twin_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_max_alloc), MP_ROM_PTR(&twin_max_alloc_obj) },
    #if MICROPY_TWIN_TRACE
    { MP_ROM_QSTR(MP_QSTR_trace), MP_ROM_PTR(&twin_trace_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace_dump), MP_ROM_PTR(&twin_trace_dump_obj) },
    #endif
};
static MP_DEFINE_CONST_DICT(twin_globals, twin_globals_table);

const mp_obj_module_t twin_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&twin_globals,
};
MP_REGISTER_MODULE(MP_QSTR__twin, twin_module);
