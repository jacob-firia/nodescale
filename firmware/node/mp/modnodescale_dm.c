// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.dm: the data model, from Python (TheoryOfOps.md 5.3 to 5.5, 5.10).
//
// A set is named by its generated module (nodescale_features.<set>): register()
// reads its SCHEMA, the rest its KEY. Property values are converted between
// Python and C outside the data model's lock, so an exception never leaves it
// held; the lock is taken only to copy a value in or out (5.2 rule 2). Only
// the VM task registers sets, so between its own calls the set table and the
// descriptors cannot move under it.
//
// The contract the gateway relies on (5.5): an application writes only in sets
// it owns, and never the gateway's persisted configuration (RW_NV). It may
// reset an RW command property (one not persisted) it has acted on: the
// gateway sends such a write once and expects the node to reset it.

#include <string.h>

#include "py/objint.h"
#include "py/objstr.h"
#include "py/runtime.h"

#include "app_log.h"
#include "data_model.h"
#include "dm_core.h"
#include "nodescale_int.h"
#include "nv_mgr.h"
#include "modnodescale.h"
#include "log_ring.h"

// on_written callbacks, by the set's slot (data_model_index()): a (module,
// callback) tuple, or NULL. Cleared at every soft restart (modnodescale_dm_deinit()),
// since the heap they point into is not the next VM's. Its size is a literal:
// the root pointers are declared where features.h is not seen.
#define WRITTEN_SLOTS 32
MP_REGISTER_ROOT_POINTER(mp_obj_t nodescale_dm_written[32]);
_Static_assert(DM_MAX_SETS <= WRITTEN_SLOTS, "a slot for every set");

// validate callbacks, by guard (data_model_guard_add()): a (module, callback)
// tuple, or NULL. Cleared at every soft restart, which disarms the guards.
MP_REGISTER_ROOT_POINTER(mp_obj_t nodescale_dm_validate[4]);
_Static_assert(DM_MAX_GUARDS == 4, "a slot for every guard");

static int s_batch_depth;   // dm.batch() holds of the lock

static const char *set_name(mp_obj_t mod)
{
  return mp_obj_str_get_str(mp_load_attr(mod, MP_QSTR_NAME));
}

// The present set a module names, or a ValueError.
static const feature_set_t *set_of(mp_obj_t mod)
{
  const feature_set_t *fs = data_model_find(mp_obj_get_int(mp_load_attr(mod, MP_QSTR_KEY)));
  if (fs == NULL) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s is not registered"), set_name(mod));
  }
  return fs;
}

static const prop_descriptor_t *prop_of(const feature_set_t *fs, mp_obj_t key)
{
  const prop_descriptor_t *p = data_model_find_prop(fs, mp_obj_get_int(key));
  if (p == NULL) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s has no property %d"), fs->name,
                      (int)mp_obj_get_int(key));
  }
  return p;
}

// A descriptor's array capacity is 0 for a scalar.
static bool is_array(const prop_descriptor_t *p)
{
  return p->array_count != 0;
}

// One element's bytes: the whole value over its capacity.
static size_t elem_size(const prop_descriptor_t *p)
{
  return data_model_value_size(p) / (is_array(p) ? p->array_count : 1);
}

// ------------------------------------------------------------- conversion

// An integer, range-checked for its C type: OverflowError past 64 bits,
// ValueError outside [lo, hi]. A uint64 is read unsigned, as its 64 bits.
static int64_t int_value(mp_obj_t o, int64_t lo, int64_t hi, bool uint64)
{
  if (!mp_obj_is_int(o)) {
    mp_raise_TypeError(MP_ERROR_TEXT("an integer is needed"));
  }
  int64_t v = 0;
  mp_obj_int_to_bytes(o, sizeof v, (byte *)&v, false, !uint64, true);
  if (!uint64 && (v < lo || v > hi)) {
    mp_raise_ValueError(MP_ERROR_TEXT("value out of range for the property"));
  }
  return v;
}

// One element of type @p t from @p o into @p dst.
static void elem_to_c(prop_type_t t, mp_obj_t o, uint8_t *dst)
{
  switch (t) {
    case PROP_TYPE_BOOL:   *(bool *)dst = mp_obj_is_true(o); break;
    case PROP_TYPE_UINT8:
    case PROP_TYPE_UINT8_ARRAY:
    case PROP_TYPE_BYTE_STRING: *dst = (uint8_t)int_value(o, 0, UINT8_MAX, false); break;
    case PROP_TYPE_UINT16: *(uint16_t *)dst = (uint16_t)int_value(o, 0, UINT16_MAX, false); break;
    case PROP_TYPE_UINT32: *(uint32_t *)dst = (uint32_t)int_value(o, 0, UINT32_MAX, false); break;
    case PROP_TYPE_INT32:  *(int32_t *)dst = (int32_t)int_value(o, INT32_MIN, INT32_MAX, false); break;
    case PROP_TYPE_UINT64:
    case PROP_TYPE_UINT64_ARRAY: { int64_t v = int_value(o, 0, 0, true); memcpy(dst, &v, 8); break; }
    case PROP_TYPE_INT64:  { int64_t v = int_value(o, INT64_MIN, INT64_MAX, false); memcpy(dst, &v, 8); break; }
    case PROP_TYPE_FLOAT:
    case PROP_TYPE_FLOAT_ARRAY: *(float *)dst = (float)mp_obj_get_float(o); break;
    default: break;
  }
}

static mp_obj_t elem_to_py(prop_type_t t, const uint8_t *src)
{
  switch (t) {
    case PROP_TYPE_BOOL:   return mp_obj_new_bool(*(const bool *)src);
    case PROP_TYPE_UINT8:
    case PROP_TYPE_UINT8_ARRAY: return MP_OBJ_NEW_SMALL_INT(*src);
    case PROP_TYPE_UINT16: return MP_OBJ_NEW_SMALL_INT(*(const uint16_t *)src);
    case PROP_TYPE_UINT32: return mp_obj_new_int_from_uint(*(const uint32_t *)src);
    case PROP_TYPE_INT32:  return mp_obj_new_int(*(const int32_t *)src);
    case PROP_TYPE_UINT64:
    case PROP_TYPE_UINT64_ARRAY: { uint64_t v; memcpy(&v, src, 8); return nodescale_uint64(v); }
    case PROP_TYPE_INT64:  { int64_t v; memcpy(&v, src, 8); return nodescale_int64(v); }
    default:               return mp_obj_new_float(*(const float *)src);
  }
}

// --------------------------------------------------------------- natives

// register(set_module, take_over=False) -> "new" | "same" | "updated" | "taken"
static mp_obj_t dm_register(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  enum { ARG_set, ARG_take_over };
  static const mp_arg_t allowed[] = {
    { MP_QSTR_set, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
    { MP_QSTR_take_over, MP_ARG_KW_ONLY | MP_ARG_BOOL, { .u_bool = false } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
  mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, args);
  mp_obj_t mod = args[ARG_set].u_obj;
  mp_obj_t schema = mp_load_attr(mod, MP_QSTR_SCHEMA);
  if (schema == mp_const_none) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("the core owns %s"), set_name(mod));
  }
  mp_buffer_info_t blob;
  mp_get_buffer_raise(schema, &blob, MP_BUFFER_READ);

  const feature_set_t *fs = NULL;
  dm_reg_result_t result = DM_REG_SAME;
  const char *why = NULL;
  (void)data_model_lock(UINT32_MAX);
  int rc = data_model_register(blob.buf, blob.len, args[ARG_take_over].u_bool, &fs, &result, &why);
  if (rc == 0 && (result == DM_REG_NEW || result == DM_REG_UPDATED)) {
    (void)nv_restore_set(fs);
  }
  data_model_unlock();
  if (rc != 0) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s: %s"), set_name(mod), why);
  }
  static const char *const names[] = {
    [DM_REG_NEW] = "new", [DM_REG_SAME] = "same", [DM_REG_UPDATED] = "updated", [DM_REG_TAKEN] = "taken",
  };
  if (result != DM_REG_SAME) {
    app_log_level(APP_LOG_LEVEL_INFO, "dm: %s registered (%s)\n", fs->name, names[result]);
  }
  return mp_obj_new_str(names[result], strlen(names[result]));
}
static MP_DEFINE_CONST_FUN_OBJ_KW(dm_register_obj, 1, dm_register);

// get(set_module, prop_key): a scalar, a list for an array, bytes for a byte
// string, str for text.
static mp_obj_t dm_get(mp_obj_t mod, mp_obj_t key)
{
  const feature_set_t *fs = set_of(mod);
  const prop_descriptor_t *p = prop_of(fs, key);
  size_t es = elem_size(p);
  size_t cap = is_array(p) ? p->array_count : 1;
  uint8_t small[8];
  uint8_t *buf = cap * es <= sizeof small ? small : m_new(uint8_t, cap * es);

  (void)data_model_lock(UINT32_MAX);
  uint32_t n = is_array(p) ? data_model_array_len(fs, p) : 1;
  memcpy(buf, data_model_value(fs, p), n * es);
  data_model_unlock();

  if (p->type == PROP_TYPE_BYTE_STRING) {
    return mp_obj_new_bytes(buf, n);
  }
  if (p->type == PROP_TYPE_TEXT) {
    const uint8_t *end = memchr(buf, '\0', n);
    return mp_obj_new_str((const char *)buf, end ? (size_t)(end - buf) : n);
  }
  if (!is_array(p)) {
    return elem_to_py(p->type, buf);
  }
  mp_obj_t list = mp_obj_new_list(n, NULL);
  for (uint32_t i = 0; i < n; i++) {
    mp_obj_list_store(list, MP_OBJ_NEW_SMALL_INT(i), elem_to_py(p->type, buf + i * es));
  }
  return list;
}
static MP_DEFINE_CONST_FUN_OBJ_2(dm_get_obj, dm_get);

// set(set_module, prop_key, value): a property of a set the application owns,
// READ, or RW without NV (a command it resets once done); never RW_NV, the gateway's configuration (API 13). An array
// takes a sequence and its length becomes the array's; a byte string takes
// bytes, text a str.
static mp_obj_t dm_set(mp_obj_t mod, mp_obj_t key, mp_obj_t value)
{
  const feature_set_t *fs = set_of(mod);
  const prop_descriptor_t *p = prop_of(fs, key);
  if (!data_model_app_owns(fs)) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("the core owns %s"), fs->name);
  }
  if ((p->access & PROP_ACCESS_WRITE) && (p->access & PROP_ACCESS_NV)) {
    mp_raise_msg_varg(&mp_type_ValueError,
                      MP_ERROR_TEXT("%s.%s is the gateway's to write"), fs->name, p->cbor_name);
  }
  size_t es = elem_size(p);
  size_t n = 1;
  uint8_t small[8];
  uint8_t *buf = small;
  if (p->type == PROP_TYPE_BYTE_STRING) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(value, &b, MP_BUFFER_READ);
    n = b.len;
    if (n > p->array_count) {
      mp_raise_ValueError(MP_ERROR_TEXT("longer than the property"));
    }
    buf = m_new(uint8_t, n ? n : 1);
    memcpy(buf, b.buf, n);
  } else if (p->type == PROP_TYPE_TEXT) {
    size_t len;
    const char *str = mp_obj_str_get_data(value, &len);
    if (len >= p->array_count || memchr(str, '\0', len) != NULL) {
      mp_raise_ValueError(MP_ERROR_TEXT("longer than the property"));
    }
    n = p->array_count;
    buf = m_new0(uint8_t, n);
    memcpy(buf, str, len);
  } else if (is_array(p)) {
    size_t len;
    mp_obj_t *items;
    mp_obj_get_array(value, &len, &items);
    if (len > p->array_count) {
      mp_raise_ValueError(MP_ERROR_TEXT("longer than the property"));
    }
    n = len;
    buf = m_new(uint8_t, n ? n * es : 1);
    for (size_t i = 0; i < n; i++) {
      elem_to_c(p->type, items[i], buf + i * es);
    }
  } else {
    elem_to_c(p->type, value, buf);
  }

  (void)data_model_lock(UINT32_MAX);
  memcpy(data_model_value(fs, p), buf, n * es);
  if (is_array(p) && p->type != PROP_TYPE_TEXT) {
    data_model_set_array_len(fs, p, (uint32_t)n);
  }
  data_model_unlock();
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(dm_set_obj, dm_set);

// alarm_set(set_module, alarm_id, active)
static mp_obj_t dm_alarm_set(mp_obj_t mod, mp_obj_t id_in, mp_obj_t active_in)
{
  const feature_set_t *fs = set_of(mod);
  if (!data_model_app_owns(fs)) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("the core owns %s"), fs->name);
  }
  mp_int_t id = mp_obj_get_int(id_in);
  bool active = mp_obj_is_true(active_in);
  (void)data_model_lock(UINT32_MAX);
  bool ok = id >= 0 && data_model_alarm_set(fs, (unsigned)id, active);
  data_model_unlock();
  if (!ok) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s has no alarm %d"), fs->name, (int)id);
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(dm_alarm_set_obj, dm_alarm_set);

// on_written(set_module, callback): callback(set_module) runs in the VM after
// the gateway writes any property of the set; None removes it. The gateway
// re-sends a desired value every poll until the node reports it, so the
// callback must be idempotent (5.5).
static mp_obj_t dm_on_written(mp_obj_t mod, mp_obj_t cb)
{
  const feature_set_t *fs = set_of(mod);
  size_t slot = data_model_index(fs);
  if (cb == mp_const_none) {
    MP_STATE_PORT(nodescale_dm_written)[slot] = MP_OBJ_NULL;
  } else if (!mp_obj_is_callable(cb)) {
    mp_raise_TypeError(MP_ERROR_TEXT("callback must be callable"));
  } else {
    mp_obj_t pair[2] = { mod, cb };
    MP_STATE_PORT(nodescale_dm_written)[slot] = mp_obj_new_tuple(2, pair);
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(dm_on_written_obj, dm_on_written);

static uint32_t s_callback_errors;

// Scheduled by modnodescale_dm_written(): each written set's callback. An
// exception in one is reported and counted, and the rest still run (5.8).
static mp_obj_t dm_dispatch(mp_obj_t mask_in)
{
  uint32_t mask = (uint32_t)mp_obj_get_int_truncated(mask_in);
  for (size_t slot = 0; slot < DM_MAX_SETS; slot++) {
    mp_obj_t entry = MP_STATE_PORT(nodescale_dm_written)[slot];
    if (!(mask & (1UL << slot)) || entry == MP_OBJ_NULL) {
      continue;
    }
    mp_obj_t *pair;
    mp_obj_get_array_fixed_n(entry, 2, &pair);
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
      mp_call_function_1(pair[1], pair[0]);
      nlr_pop();
    } else {
      s_callback_errors++;
      core_log(APP_LOG_LEVEL_ERROR,
                    "py: on_written(%s) raised (%lu callback errors since boot); the application keeps running\n",
                    set_name(pair[0]), (unsigned long)s_callback_errors);
      mp_obj_print_exception(&mp_plat_print, MP_OBJ_FROM_PTR(nlr.ret_val));
    }
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dm_dispatch_obj, dm_dispatch);

bool modnodescale_dm_written(uint32_t mask)
{
  return mp_sched_schedule(MP_OBJ_FROM_PTR(&dm_dispatch_obj), mp_obj_new_int_from_uint(mask));
}

// ------------------------------------------------------------- validate

// The props mask of a group: a sequence of keys, or None for every RW_NV
// scalar of the set. The core checks the rest (data_model_guard_add()).
static uint64_t group_of(const feature_set_t *fs, mp_obj_t props)
{
  uint64_t mask = 0;
  if (props == mp_const_none) {
    for (size_t i = 0; i < fs->prop_count; i++) {
      if (PROP_IS_WRITABLE(fs->props[i].access) && (fs->props[i].access & PROP_ACCESS_NV)
          && !is_array(&fs->props[i])) {
        mask |= 1ULL << i;
      }
    }
    return mask;
  }
  size_t n;
  mp_obj_t *keys;
  mp_obj_get_array(props, &n, &keys);
  for (size_t k = 0; k < n; k++) {
    mask |= 1ULL << (prop_of(fs, keys[k]) - fs->props);
  }
  return mask;
}

// validate(set_module, callback, props=None): callback(candidate, current)
// approves a gateway write to the group before it applies (5.5).
static mp_obj_t dm_validate(size_t n_args, const mp_obj_t *args)
{
  mp_obj_t mod = args[0];
  mp_obj_t cb = args[1];
  const feature_set_t *fs = set_of(mod);
  if (cb != mp_const_none && !mp_obj_is_callable(cb)) {
    mp_raise_TypeError(MP_ERROR_TEXT("callback must be callable"));
  }
  uint64_t props = group_of(fs, n_args > 2 ? args[2] : mp_const_none);
  const char *why = NULL;
  (void)data_model_lock(UINT32_MAX);
  int g = data_model_guard_add(fs, props, &why);
  if (g >= 0 && cb == mp_const_none) {
    data_model_guard_remove(g);
  }
  data_model_unlock();
  if (g < 0) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s: %s"), fs->name, why);
  }
  if (cb == mp_const_none) {
    MP_STATE_PORT(nodescale_dm_validate)[g] = MP_OBJ_NULL;
  } else {
    mp_obj_t pair[2] = { mod, cb };
    MP_STATE_PORT(nodescale_dm_validate)[g] = mp_obj_new_tuple(2, pair);
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(dm_validate_obj, 2, 3, dm_validate);

// The group's values as a dict by key: the pending candidate's, or the live.
static mp_obj_t group_dict(const feature_set_t *fs, uint64_t props, const uint8_t cells[][8])
{
  mp_obj_t d = mp_obj_new_dict(0);
  size_t m = 0;
  for (size_t i = 0; i < fs->prop_count; i++) {
    if ((props >> i) & 1u) {
      mp_obj_dict_store(d, MP_OBJ_NEW_SMALL_INT(fs->props[i].cbor_key),
                        elem_to_py(fs->props[i].type, cells[m++]));
    }
  }
  return d;
}

// What a callback answered, as a verdict.
static uint8_t verdict_of(mp_obj_t ret)
{
  if (ret == mp_const_none) {
    return 0;
  }
  if (mp_obj_is_small_int(ret)) {
    mp_int_t code = MP_OBJ_SMALL_INT_VALUE(ret);
    if (code >= 1 && code <= DM_REFUSED_APP_MAX) {
      return (uint8_t)code;
    }
  }
  return DM_REFUSED_ERROR;
}

// Scheduled by modnodescale_dm_validate(): ask each guard's callback about its
// pending candidate. Values are copied under the lock, converted outside it.
static mp_obj_t dm_validate_dispatch(mp_obj_t mask_in)
{
  uint32_t mask = (uint32_t)mp_obj_get_int_truncated(mask_in);
  for (int g = 0; g < DM_MAX_GUARDS; g++) {
    mp_obj_t entry = MP_STATE_PORT(nodescale_dm_validate)[g];
    if (!(mask & (1UL << g))) {
      continue;
    }
    const feature_set_t *fs;
    uint64_t props;
    uint32_t gen;
    uint8_t cand[DM_GUARD_MAX_PROPS][8];
    uint8_t cur[DM_GUARD_MAX_PROPS][8];
    (void)data_model_lock(UINT32_MAX);
    bool pending = data_model_guard_pending(g, &fs, &props, &gen);
    size_t m = 0;
    for (size_t i = 0; pending && i < fs->prop_count; i++) {
      if ((props >> i) & 1u) {
        memset(cur[m], 0, 8);
        memcpy(cand[m], data_model_guard_value(g, i), 8);
        memcpy(cur[m], data_model_value(fs, &fs->props[i]), data_model_value_size(&fs->props[i]));
        m++;
      }
    }
    data_model_unlock();
    if (!pending) {
      continue;   // answered meanwhile (busy), or replaced and asked again
    }
    uint8_t code = DM_REFUSED_NO_APP;
    if (entry != MP_OBJ_NULL) {
      mp_obj_t *pair;
      mp_obj_get_array_fixed_n(entry, 2, &pair);
      nlr_buf_t nlr;
      if (nlr_push(&nlr) == 0) {
        code = verdict_of(mp_call_function_2(pair[1], group_dict(fs, props, cand), group_dict(fs, props, cur)));
        nlr_pop();
      } else {
        code = DM_REFUSED_ERROR;
        s_callback_errors++;
        // The module's name: the callback may have re-registered the set,
        // moving fs's in the pool.
        core_log(APP_LOG_LEVEL_ERROR,
                 "py: validate(%s) raised (%lu callback errors since boot); refused\n",
                 set_name(pair[0]), (unsigned long)s_callback_errors);
        mp_obj_print_exception(&mp_plat_print, MP_OBJ_FROM_PTR(nlr.ret_val));
      }
    }
    dm_core_guard_verdict(g, gen, code);
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dm_validate_dispatch_obj, dm_validate_dispatch);

bool modnodescale_dm_validate(uint32_t mask)
{
  return mp_sched_schedule(MP_OBJ_FROM_PTR(&dm_validate_dispatch_obj), mp_obj_new_int_from_uint(mask));
}

// batch(): `with dm.batch():` holds the lock across several calls, so a poll
// never sees a set half-updated. Keep it short: a gateway poll that arrives
// meanwhile answers busy and is retried.
static mp_obj_t batch_enter(mp_obj_t self)
{
  (void)data_model_lock(UINT32_MAX);
  s_batch_depth++;
  return self;
}
static MP_DEFINE_CONST_FUN_OBJ_1(batch_enter_obj, batch_enter);

static mp_obj_t batch_exit(size_t n_args, const mp_obj_t *args)
{
  (void)n_args;
  (void)args;
  if (s_batch_depth > 0) {
    s_batch_depth--;
    data_model_unlock();
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(batch_exit_obj, 4, 4, batch_exit);

static const mp_rom_map_elem_t batch_locals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&batch_enter_obj) },
  { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&batch_exit_obj) },
};
static MP_DEFINE_CONST_DICT(batch_locals, batch_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(dm_batch_type, MP_QSTR_batch, MP_TYPE_FLAG_NONE,
                                locals_dict, &batch_locals);
static const mp_obj_base_t s_batch = { &dm_batch_type };

static mp_obj_t dm_batch(void)
{
  return MP_OBJ_FROM_PTR(&s_batch);
}
static MP_DEFINE_CONST_FUN_OBJ_0(dm_batch_obj, dm_batch);

bool modnodescale_dm_batch_held(void)
{
  return s_batch_depth > 0;
}

void modnodescale_dm_deinit(void)
{
  // A soft restart unwinds past `with` blocks without running __exit__.
  while (s_batch_depth > 0) {
    s_batch_depth--;
    data_model_unlock();
  }
  for (size_t slot = 0; slot < DM_MAX_SETS; slot++) {
    MP_STATE_PORT(nodescale_dm_written)[slot] = MP_OBJ_NULL;
  }
  // The guards stay, as their sets do: refused no-app until validated again.
  for (size_t g = 0; g < DM_MAX_GUARDS; g++) {
    MP_STATE_PORT(nodescale_dm_validate)[g] = MP_OBJ_NULL;
  }
  (void)data_model_lock(UINT32_MAX);
  data_model_guards_disarm();
  data_model_unlock();
}

static const mp_rom_map_elem_t dm_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_nodescale_dot_dm) },
  { MP_ROM_QSTR(MP_QSTR_register), MP_ROM_PTR(&dm_register_obj) },
  { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&dm_get_obj) },
  { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&dm_set_obj) },
  { MP_ROM_QSTR(MP_QSTR_batch), MP_ROM_PTR(&dm_batch_obj) },
  { MP_ROM_QSTR(MP_QSTR_on_written), MP_ROM_PTR(&dm_on_written_obj) },
  { MP_ROM_QSTR(MP_QSTR_alarm_set), MP_ROM_PTR(&dm_alarm_set_obj) },
  { MP_ROM_QSTR(MP_QSTR_validate), MP_ROM_PTR(&dm_validate_obj) },
  { MP_ROM_QSTR(MP_QSTR_REFUSED_ERROR), MP_ROM_INT(DM_REFUSED_ERROR) },
  { MP_ROM_QSTR(MP_QSTR_REFUSED_BUSY), MP_ROM_INT(DM_REFUSED_BUSY) },
  { MP_ROM_QSTR(MP_QSTR_REFUSED_NO_APP), MP_ROM_INT(DM_REFUSED_NO_APP) },
};
static MP_DEFINE_CONST_DICT(dm_globals, dm_globals_table);

const mp_obj_module_t nodescale_dm_module = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&dm_globals,
};
