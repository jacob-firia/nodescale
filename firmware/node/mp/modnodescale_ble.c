// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.ble: AltBeacon scanning and advertising on the coprocessor, from Python
// (TheoryOfOps.md 7.3, 5.10).
//
// The calls wait for the coprocessor's answer in the VM task (ble_core.h), never in
// AppMain. Received windows reach on_beacon(callback) as a tuple of
// (id, count, rssi_last, rssi_max, ref_rssi, mfg_rsvd, mfg, addr) tuples, one
// per beacon ID heard in the window. Both scan and advertisement stop when
// the VM restarts.

#include <string.h>

#include "py/mperrno.h"
#include "py/runtime.h"

#include "app_log.h"
#include "ble_core.h"
#include "modnodescale.h"
#include "log_ring.h"

// The application's on_beacon callback, or NULL; mp_init() clears it.
MP_REGISTER_ROOT_POINTER(mp_obj_t nodescale_ble_on_beacon);

// The manufacturer ID our beacons carry unless the application says
// otherwise.
#define DEFAULT_MFG_ID  0x005A

static uint32_t s_callback_errors;

static void raise_status(int status)
{
  switch (status) {
    case COPROC_LINK_OK:
      return;
    case COPROC_LINK_E_ARGS:
      mp_raise_ValueError(MP_ERROR_TEXT("the coprocessor refused the parameters"));
    case COPROC_LINK_E_TIMEOUT:
      mp_raise_OSError(MP_ETIMEDOUT);
    default:
      mp_raise_OSError(MP_EIO);
  }
}

static mp_int_t int_in(mp_obj_t o, mp_int_t lo, mp_int_t hi, const char *what)
{
  mp_int_t v = mp_obj_get_int(o);
  if (v < lo || v > hi) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%s: %d to %d"), what, (int)lo, (int)hi);
  }
  return v;
}

// scan(enable, *, mfg=None, prefix=b"", window_ms=1000, duty=25): scan for
// AltBeacons from manufacturer mfg (None: any) whose 20-byte ID starts with
// prefix, reporting each window_ms; duty is the percentage of the radio's
// time spent scanning, which a Thread router gives up.
static mp_obj_t ble_scan(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  enum { ARG_enable, ARG_mfg, ARG_prefix, ARG_window_ms, ARG_duty };
  static const mp_arg_t allowed[] = {
    { MP_QSTR_enable, MP_ARG_REQUIRED | MP_ARG_BOOL, { .u_bool = false } },
    { MP_QSTR_mfg, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_prefix, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_window_ms, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 1000 } },
    { MP_QSTR_duty, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 25 } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
  mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, args);
  ble_scan_cfg_t cfg = { .enable = args[ARG_enable].u_bool, .mfg_id = -1 };
  if (cfg.enable) {
    cfg.window_ms = (uint32_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_window_ms].u_int), COPROC_LINK_BLE_WINDOW_MIN_MS,
                                     COPROC_LINK_BLE_WINDOW_MAX_MS, "window_ms");
    cfg.duty_pct = (uint8_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_duty].u_int), 1, 100, "duty");
    if (args[ARG_mfg].u_obj != mp_const_none) {
      cfg.mfg_id = (int32_t)int_in(args[ARG_mfg].u_obj, 0, 0xFFFF, "mfg");
    }
    if (args[ARG_prefix].u_obj != mp_const_none) {
      mp_buffer_info_t buf;
      mp_get_buffer_raise(args[ARG_prefix].u_obj, &buf, MP_BUFFER_READ);
      if (buf.len > COPROC_LINK_BEACON_ID_LEN) {
        mp_raise_ValueError(MP_ERROR_TEXT("prefix: 20 bytes at most"));
      }
      memcpy(cfg.prefix, buf.buf, buf.len);
      cfg.prefix_len = (uint8_t)buf.len;
    }
  }
  raise_status(ble_core_set_scan(&cfg));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(ble_scan_obj, 1, ble_scan);

// on_beacon(callback): callback(beacons) after each window with anything
// heard; None stops the calls.
static mp_obj_t ble_on_beacon(mp_obj_t cb)
{
  if (cb != mp_const_none && !mp_obj_is_callable(cb)) {
    mp_raise_TypeError(MP_ERROR_TEXT("callback must be callable or None"));
  }
  MP_STATE_PORT(nodescale_ble_on_beacon) = cb == mp_const_none ? MP_OBJ_NULL : cb;
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_on_beacon_obj, ble_on_beacon);

// advertise(beacon_id, *, ref_rssi=-59, mfg_rsvd=0, mfg=0x005A,
// interval_ms=1000, tx_dbm=0): send one AltBeacon, non-connectable.
static mp_obj_t ble_advertise(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  enum { ARG_id, ARG_ref_rssi, ARG_mfg_rsvd, ARG_mfg, ARG_interval_ms, ARG_tx_dbm };
  static const mp_arg_t allowed[] = {
    { MP_QSTR_beacon_id, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
    { MP_QSTR_ref_rssi, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = -59 } },
    { MP_QSTR_mfg_rsvd, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 0 } },
    { MP_QSTR_mfg, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = DEFAULT_MFG_ID } },
    { MP_QSTR_interval_ms, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 1000 } },
    { MP_QSTR_tx_dbm, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 0 } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
  mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, args);
  mp_buffer_info_t buf;
  mp_get_buffer_raise(args[ARG_id].u_obj, &buf, MP_BUFFER_READ);
  if (buf.len != COPROC_LINK_BEACON_ID_LEN) {
    mp_raise_ValueError(MP_ERROR_TEXT("beacon_id: 20 bytes"));
  }
  ble_adv_cfg_t cfg = { .enable = true };
  memcpy(cfg.id, buf.buf, sizeof cfg.id);
  cfg.ref_rssi = (int8_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_ref_rssi].u_int), -128, 127, "ref_rssi");
  cfg.mfg_rsvd = (uint8_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_mfg_rsvd].u_int), 0, 255, "mfg_rsvd");
  cfg.mfg_id = (uint16_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_mfg].u_int), 0, 0xFFFF, "mfg");
  cfg.interval_ms = (uint16_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_interval_ms].u_int), 20, 10240, "interval_ms");
  cfg.tx_dbm = (int8_t)int_in(MP_OBJ_NEW_SMALL_INT(args[ARG_tx_dbm].u_int), -30, 20, "tx_dbm");
  raise_status(ble_core_set_adv(&cfg));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(ble_advertise_obj, 1, ble_advertise);

static mp_obj_t ble_advertise_stop(void)
{
  const ble_adv_cfg_t cfg = { .enable = false };
  raise_status(ble_core_set_adv(&cfg));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(ble_advertise_stop_obj, ble_advertise_stop);

// stats(): {"windows": taken, "dropped": replaced before the VM took them,
// "overflow": beacon IDs past what a window holds}.
static mp_obj_t ble_stats(void)
{
  ble_core_stats_t st;
  ble_core_get_stats(&st);
  mp_obj_t d = mp_obj_new_dict(3);
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_windows), mp_obj_new_int_from_uint(st.windows));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_dropped), mp_obj_new_int_from_uint(st.dropped));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_overflow), mp_obj_new_int_from_uint(st.overflow));
  return d;
}
static MP_DEFINE_CONST_FUN_OBJ_0(ble_stats_obj, ble_stats);

// ------------------------------------------------------------ the VM's side

// Scheduled by modnodescale_ble_window(): the window to the callback. An
// exception there is reported and counted, and the application keeps running.
static mp_obj_t ble_dispatch(mp_obj_t beacons)
{
  mp_obj_t cb = MP_STATE_PORT(nodescale_ble_on_beacon);
  if (cb == MP_OBJ_NULL) {
    return mp_const_none;
  }
  nlr_buf_t nlr;
  if (nlr_push(&nlr) == 0) {
    mp_call_function_1(cb, beacons);
    nlr_pop();
  } else {
    s_callback_errors++;
    core_log(APP_LOG_LEVEL_ERROR,
                  "py: on_beacon raised (%lu callback errors since boot); the application keeps running\n",
                  (unsigned long)s_callback_errors);
    mp_obj_print_exception(&mp_plat_print, MP_OBJ_FROM_PTR(nlr.ret_val));
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_dispatch_obj, ble_dispatch);

bool modnodescale_ble_window(void)
{
  static ble_beacon_t window[COPROC_LINK_MAX_BEACONS];
  bool had;
  size_t n = ble_core_take_window(window, COPROC_LINK_MAX_BEACONS, &had);
  if (!had || MP_STATE_PORT(nodescale_ble_on_beacon) == MP_OBJ_NULL) {
    return true;   // nothing waited, or no one is listening
  }
  mp_obj_t items[COPROC_LINK_MAX_BEACONS];
  for (size_t i = 0; i < n; i++) {
    const ble_beacon_t *b = &window[i];
    mp_obj_t t[8] = {
      mp_obj_new_bytes(b->id, sizeof b->id),
      MP_OBJ_NEW_SMALL_INT(b->count),
      MP_OBJ_NEW_SMALL_INT(b->rssi_last),
      MP_OBJ_NEW_SMALL_INT(b->rssi_max),
      MP_OBJ_NEW_SMALL_INT(b->ref_rssi),
      MP_OBJ_NEW_SMALL_INT(b->mfg_rsvd),
      MP_OBJ_NEW_SMALL_INT(b->mfg_id),
      mp_obj_new_bytes(b->addr, sizeof b->addr),
    };
    items[i] = mp_obj_new_tuple(8, t);
  }
  // A full scheduler loses this window, as a slow application does.
  (void)mp_sched_schedule(MP_OBJ_FROM_PTR(&ble_dispatch_obj), mp_obj_new_tuple(n, items));
  return true;
}

void modnodescale_ble_deinit(void)
{
  ble_core_release();
}

static const mp_rom_map_elem_t ble_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_nodescale_dot_ble) },
  { MP_ROM_QSTR(MP_QSTR_scan), MP_ROM_PTR(&ble_scan_obj) },
  { MP_ROM_QSTR(MP_QSTR_on_beacon), MP_ROM_PTR(&ble_on_beacon_obj) },
  { MP_ROM_QSTR(MP_QSTR_advertise), MP_ROM_PTR(&ble_advertise_obj) },
  { MP_ROM_QSTR(MP_QSTR_advertise_stop), MP_ROM_PTR(&ble_advertise_stop_obj) },
  { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&ble_stats_obj) },
};
static MP_DEFINE_CONST_DICT(ble_globals, ble_globals_table);

const mp_obj_module_t nodescale_ble_module = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&ble_globals,
};
