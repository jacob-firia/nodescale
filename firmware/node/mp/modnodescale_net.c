// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.net: the node's network, read-only (TheoryOfOps.md 5.6, 5.10).
//
// The network is the core's, chosen in NV and kept whatever Python does; the
// application reads it and is told when it changes. net_core publishes the
// link and the registration (net_core.h), and node_proto_contact() is safe
// from any task, so nothing here calls into AppMain.
// on_change(callback) gets callback(state, rejoined) for a change of the link
// or the registration, or a rejoin; changes that arrive before the VM gets to
// them are merged into one call, made with the state as it is then.

#include <string.h>

#include "py/runtime.h"
#include "py/smallint.h"

#include "app_log.h"
#include "nodescale_int.h"
#include "modnodescale.h"
#include "net_core.h"
#include "node_proto.h"
#include "log_ring.h"

// The application's on_change callback, or NULL. mp_init() does not clear a
// port's root pointers: modnodescale_net_deinit() does, at every VM restart, or the
// next application's change would call into the old heap.
MP_REGISTER_ROOT_POINTER(mp_obj_t nodescale_net_on_change);

static uint32_t s_callback_errors;

static mp_obj_t str_obj(const char *s)
{
  return mp_obj_new_str(s, strlen(s));   // an interned name comes back without allocating
}

// state(): "down", "joining", "routing" or "up"; "down" with no network.
static mp_obj_t net_state(void)
{
  return str_obj(net_core_link_name());
}
static MP_DEFINE_CONST_FUN_OBJ_0(net_state_obj, net_state);

// kind(): "wisun", "thread" or "none", as app.json's "networks" names it.
static mp_obj_t net_kind(void)
{
  return str_obj(net_core_name());
}
static MP_DEFINE_CONST_FUN_OBJ_0(net_kind_obj, net_kind);

// registered(): the gateway has our registration and is polling us.
static mp_obj_t net_registered(void)
{
  return mp_obj_new_bool(net_core_registered());
}
static MP_DEFINE_CONST_FUN_OBJ_0(net_registered_obj, net_registered);

// An age in ms as a small int, held at MP_SMALL_INT_MAX (12.4 days), so a read
// never makes a long int.
static mp_obj_t age_obj(uint32_t ms)
{
  return MP_OBJ_NEW_SMALL_INT(ms > MP_SMALL_INT_MAX ? MP_SMALL_INT_MAX : (mp_int_t)ms);
}

// out, a list of 2, filled with a and b and returned: a reader every tick
// allocates nothing (API 16). A list only: a tuple is immutable, and may be a
// constant shared, or frozen in flash. With no out (n_args 0), a new tuple,
// as API 13 to 15 returned.
static mp_obj_t pair(size_t n_args, const mp_obj_t *args, mp_obj_t a, mp_obj_t b)
{
  if (n_args == 0) {
    mp_obj_t t[2] = {a, b};
    return mp_obj_new_tuple(2, t);
  }
  if (!mp_obj_is_type(args[0], &mp_type_list)) {
    mp_raise_TypeError(MP_ERROR_TEXT("out must be a list"));
  }
  mp_obj_t *items;
  mp_obj_get_array_fixed_n(args[0], 2, &items);
  items[0] = a;
  items[1] = b;
  return args[0];
}

// gateway_status([out]): (word, age_ms), the last advertisement's status word
// and the time since it arrived; None, out untouched, until one has. The core
// does not interpret the word: its bits are the application's and the
// gateway's (API 13). API 16: out, a list of 2, filled and returned instead
// of a new tuple.
static mp_obj_t net_gateway_status(size_t n_args, const mp_obj_t *args)
{
  node_proto_contact_t c;
  node_proto_contact(&c);
  if (!c.heard) {
    return mp_const_none;
  }
  return pair(n_args, args, nodescale_uint64(c.status_word), age_obj(c.adv_age_ms));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(net_gateway_status_obj, 0, 1, net_gateway_status);

// contact([out]): (advertisement_age_ms, request_age_ms), the gateway's two
// contact clocks (core/node_contact.h), each since boot until it has first
// run (API 13). API 16: out, a list of 2, filled and returned.
static mp_obj_t net_contact(size_t n_args, const mp_obj_t *args)
{
  node_proto_contact_t c;
  node_proto_contact(&c);
  return pair(n_args, args, age_obj(c.adv_age_ms), age_obj(c.request_age_ms));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(net_contact_obj, 0, 1, net_contact);

// on_change(callback): callback(state, rejoined) on a change; None stops the
// calls. One callback: a second replaces the first.
static mp_obj_t net_on_change(mp_obj_t cb)
{
  if (cb != mp_const_none && !mp_obj_is_callable(cb)) {
    mp_raise_TypeError(MP_ERROR_TEXT("callback must be callable or None"));
  }
  MP_STATE_PORT(nodescale_net_on_change) = cb == mp_const_none ? MP_OBJ_NULL : cb;
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(net_on_change_obj, net_on_change);

// ------------------------------------------------------------ the VM's side

// Scheduled by modnodescale_net_changed(). An exception in the callback is
// reported and counted, and the application keeps running (5.8).
static mp_obj_t net_dispatch(mp_obj_t rejoined)
{
  mp_obj_t cb = MP_STATE_PORT(nodescale_net_on_change);
  if (cb == MP_OBJ_NULL) {
    return mp_const_none;
  }
  nlr_buf_t nlr;
  if (nlr_push(&nlr) == 0) {
    mp_call_function_2(cb, net_state(), rejoined);
    nlr_pop();
  } else {
    s_callback_errors++;
    core_log(APP_LOG_LEVEL_ERROR,
                  "py: net.on_change raised (%lu callback errors since boot); the application keeps running\n",
                  (unsigned long)s_callback_errors);
    mp_obj_print_exception(&mp_plat_print, MP_OBJ_FROM_PTR(nlr.ret_val));
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(net_dispatch_obj, net_dispatch);

bool modnodescale_net_changed(bool rejoined)
{
  if (MP_STATE_PORT(nodescale_net_on_change) == MP_OBJ_NULL) {
    return true;   // no one is listening
  }
  return mp_sched_schedule(MP_OBJ_FROM_PTR(&net_dispatch_obj), mp_obj_new_bool(rejoined));
}

void modnodescale_net_deinit(void)
{
  MP_STATE_PORT(nodescale_net_on_change) = MP_OBJ_NULL;
}

static const mp_rom_map_elem_t net_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_nodescale_dot_net) },
  { MP_ROM_QSTR(MP_QSTR_state), MP_ROM_PTR(&net_state_obj) },
  { MP_ROM_QSTR(MP_QSTR_kind), MP_ROM_PTR(&net_kind_obj) },
  { MP_ROM_QSTR(MP_QSTR_registered), MP_ROM_PTR(&net_registered_obj) },
  { MP_ROM_QSTR(MP_QSTR_gateway_status), MP_ROM_PTR(&net_gateway_status_obj) },
  { MP_ROM_QSTR(MP_QSTR_contact), MP_ROM_PTR(&net_contact_obj) },
  { MP_ROM_QSTR(MP_QSTR_on_change), MP_ROM_PTR(&net_on_change_obj) },
};
static MP_DEFINE_CONST_DICT(net_globals, net_globals_table);

const mp_obj_module_t nodescale_net_module = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&net_globals,
};
