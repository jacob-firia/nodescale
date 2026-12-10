// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale._bundle: what the frozen _boot.py and _install.py need to install an
// application bundle (bundle_mgr.h, TheoryOfOps.md 6.3). Private: an
// application never imports it.

#include <stdio.h>
#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/nlr.h"
#include "py/objstr.h"
#include "py/persistentcode.h"
#include "py/runtime.h"
#include "extmod/vfs.h"

#include "app_log.h"
#include "bundle_mgr.h"
#include "dm_core.h"
#include "modnodescale.h"
#include "net_core.h"
#include "log_ring.h"

uint32_t modnodescale_mpy_version(void)
{
  uint32_t native = MPY_FEATURE_ENCODE_SUB_VERSION(MPY_SUB_VERSION) | MPY_FEATURE_ENCODE_ARCH(MPY_FEATURE_ARCH);
  return MPY_VERSION | (native << 8);
}

bool modnodescale_mpy_loads(uint32_t mpy)
{
  if ((mpy & 0xFFU) != MPY_VERSION || (mpy >> 16) != 0U) {
    return false;
  }
  uint32_t native = (mpy >> 8) & 0xFFU;
  if (native == 0U) {
    return true;   // bytecode only
  }
  return MPY_FEATURE_DECODE_SUB_VERSION(native) == MPY_SUB_VERSION
         && MPY_FEATURE_ARCH_TEST(MPY_FEATURE_DECODE_ARCH(native));
}

static mp_obj_t str(const char *s)
{
  return mp_obj_new_str(s, strlen(s));
}

// A list of core set names (a bundle's "core") to their enable bits. False,
// with @p why, for one this core does not have, or a list that is too long.
static bool required_of(mp_obj_t list, uint32_t *mask, char *why, size_t why_size)
{
  size_t n;
  mp_obj_t *items;
  mp_obj_get_array(list, &n, &items);
  if (n > BUNDLE_CORE_MAX) {
    (void)snprintf(why, why_size, "names %u core sets; the most is %u", (unsigned)n, (unsigned)BUNDLE_CORE_MAX);
    return false;
  }
  const char *names[BUNDLE_CORE_MAX];
  for (size_t i = 0; i < n; i++) {
    names[i] = mp_obj_str_get_str(items[i]);
  }
  return dm_core_required_mask(names, n, mask, why, why_size);
}

// pending(): this start is to unpack a bundle first.
static mp_obj_t bundle_pending(void)
{
  return mp_obj_new_bool(bundle_mgr_install_starts());
}
static MP_DEFINE_CONST_FUN_OBJ_0(bundle_pending_obj, bundle_pending);

// info(): (app, version, hash, [(path, offset, length), ...], api, mpy, pack,
// [core set, ...]) of the bundle being installed.
static mp_obj_t bundle_info(void)
{
  if (!bundle_mgr_install_pending()) {
    mp_raise_OSError(MP_ENOENT);
  }
  const bundle_info_t *b = bundle_mgr_info();
  mp_obj_t files = mp_obj_new_list(0, NULL);
  for (uint32_t i = 0; i < b->nfiles; i++) {
    mp_obj_t f[3] = { str(b->files[i].path), mp_obj_new_int_from_uint(b->files[i].offset),
                      mp_obj_new_int_from_uint(b->files[i].len) };
    mp_obj_list_append(files, mp_obj_new_tuple(3, f));
  }
  mp_obj_t core = mp_obj_new_list(0, NULL);
  for (uint32_t i = 0; i < b->ncore; i++) {
    mp_obj_list_append(core, str(b->core[i]));
  }
  mp_obj_t t[8] = { str(b->app), str(b->version), str(bundle_mgr_hash_hex()), files,
                    mp_obj_new_int_from_uint(b->api), mp_obj_new_int_from_uint(b->mpy), str(b->pack), core };
  return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(bundle_info_obj, bundle_info);

// read(offset, n): n bytes of the bundle from the slot.
static mp_obj_t bundle_read(mp_obj_t offset_in, mp_obj_t n_in)
{
  mp_uint_t offset = mp_obj_get_int(offset_in);
  mp_uint_t n = mp_obj_get_int(n_in);
  const bundle_info_t *b = bundle_mgr_info();
  const uint8_t *slot = bundle_mgr_slot();
  if (!bundle_mgr_install_pending() || slot == NULL || offset > b->size || n > b->size - offset) {
    mp_raise_ValueError(MP_ERROR_TEXT("out of the bundle"));
  }
  return mp_obj_new_bytes(slot + offset, n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(bundle_read_obj, bundle_read);

// installed(ok, why): the installer's outcome.
static mp_obj_t bundle_installed(mp_obj_t ok_in, mp_obj_t why_in)
{
  bundle_mgr_installed(mp_obj_is_true(ok_in), mp_obj_str_get_str(why_in));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(bundle_installed_obj, bundle_installed);

// trial(): this start runs /apps/next on trial, as first answered in it.
static mp_obj_t bundle_trial(void)
{
  return mp_obj_new_bool(bundle_mgr_start_trial());
}
static MP_DEFINE_CONST_FUN_OBJ_0(bundle_trial_obj, bundle_trial);

// Whether app.json's "networks" names some and not this node's. A node on
// no network is on none to mismatch.
static bool wrong_network(mp_obj_t networks_in)
{
  size_t n;
  mp_obj_t *names;
  mp_obj_get_array(networks_in, &n, &names);
  const char *mine = net_core_name();
  if (n == 0 || strcmp(mine, "none") == 0) {
    return false;
  }
  for (size_t i = 0; i < n; i++) {
    if (mp_obj_is_str(names[i]) && strcmp(mp_obj_str_get_str(names[i]), mine) == 0) {
      return false;
    }
  }
  return true;
}

// running(app, version, hash, dev, pack, core, networks, hold): what the
// started directory holds, and the pack, core sets and networks of the
// application about to run, or of the safe hold (hold: True, no bundle
// named). The data model is set up for that pack here, before main.py
// registers a set; the hold's start never takes NV's records for its pack, as
// a trial's does not (an install after it may: a pass's records waiting to
// move in are moved in first, bundle_mgr_install_starts()). A network the application does not name changes nothing: it is
// reported (app.wrongNet) and logged.
static mp_obj_t bundle_running(size_t n_args, const mp_obj_t *args)
{
  (void)n_args;
  uint32_t required = 0;
  char why[64];
  if (!required_of(args[5], &required, why, sizeof why)) {
    core_log(APP_LOG_LEVEL_WARNING, "Bundle: the application %s\n", why);   // _boot.py checked it
  }
  bool wrong_net = wrong_network(args[6]);
  if (wrong_net) {
    core_log(APP_LOG_LEVEL_WARNING, "Bundle: the application's app.json does not name this node's network, %s\n",
                  net_core_name());
  }
  bool hold = mp_obj_is_true(args[7]);
  // Installed, as _boot.py chose the image: a pass lost to a reset may end
  // the trial between its trial() and here, with /apps/next running still.
  // /apps/dev (dev): an app.json naming no pack keeps the installed pack's.
  const char *pack = mp_obj_str_get_str(args[4]);
  if (mp_obj_is_true(args[3])) {
    pack = bundle_mgr_dev_pack(pack);
  }
  bundle_mgr_app_started(pack, required, !bundle_mgr_start_trial() && !hold);
  bundle_mgr_running(mp_obj_str_get_str(args[0]), mp_obj_str_get_str(args[1]), mp_obj_str_get_str(args[2]),
                     mp_obj_is_true(args[3]), wrong_net, hold);
  if (bundle_mgr_trial_pass_due()) {
    modnodescale_bundle_passed();   // passed before a reset: the image is the application now
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(bundle_running_obj, 8, 8, bundle_running);

// hold(): the core wants the safe hold in the application's place (a crash
// loop, supervisor.c).
static mp_obj_t bundle_hold(void)
{
  return mp_obj_new_bool(bundle_mgr_hold_wanted());
}
static MP_DEFINE_CONST_FUN_OBJ_0(bundle_hold_obj, bundle_hold);

// incompatible(api, mpy, core): why this core cannot run a bundle built for
// them, or None.
static mp_obj_t bundle_incompatible(mp_obj_t api_in, mp_obj_t mpy_in, mp_obj_t core_in)
{
  char why[64];
  uint32_t required;
  if (bundle_mgr_incompatible(mp_obj_get_int(api_in), mp_obj_get_int(mpy_in), why, sizeof why) ||
      !required_of(core_in, &required, why, sizeof why)) {
    return str(why);
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(bundle_incompatible_obj, bundle_incompatible);

// lost(err, why, app, version): the installed bundle is not run (app_err_t
// err: damaged or incompatible).
static mp_obj_t bundle_lost(size_t n_args, const mp_obj_t *args)
{
  (void)n_args;
  bundle_mgr_lost((app_err_t)mp_obj_get_int(args[0]), mp_obj_str_get_str(args[1]), mp_obj_str_get_str(args[2]),
                  mp_obj_str_get_str(args[3]));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(bundle_lost_obj, 4, 4, bundle_lost);

// previous(app, version): what the rollback copy holds.
static mp_obj_t bundle_previous(mp_obj_t app_in, mp_obj_t version_in)
{
  bundle_mgr_previous(mp_obj_str_get_str(app_in), mp_obj_str_get_str(version_in));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(bundle_previous_obj, bundle_previous);

// rollback(): this start is to restore the rollback copy.
static mp_obj_t bundle_rollback(void)
{
  return mp_obj_new_bool(bundle_mgr_rollback_pending());
}
static MP_DEFINE_CONST_FUN_OBJ_0(bundle_rollback_obj, bundle_rollback);

// rolled_back(ok, why, app, version): the rollback's outcome.
static mp_obj_t bundle_rolled_back(size_t n_args, const mp_obj_t *args)
{
  (void)n_args;
  bundle_mgr_rolled_back(mp_obj_is_true(args[0]), mp_obj_str_get_str(args[1]), mp_obj_str_get_str(args[2]),
                         mp_obj_str_get_str(args[3]));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(bundle_rolled_back_obj, 4, 4, bundle_rolled_back);

void modnodescale_bundle_ready(void)
{
  if (bundle_mgr_trial()) {
    bundle_mgr_trial_ready();
  }
}

void modnodescale_bundle_passed(void)
{
  // A failure that ended the trial while this was posted, or another image
  // running, has nothing to rename.
  if (!bundle_mgr_trial_renaming()) {
    return;
  }
  // LittleFS's rename is atomic, so a reset at any point leaves the image
  // either on trial (/apps/next) or passed it (/apps/active).
  nlr_buf_t nlr;
  if (nlr_push(&nlr) == 0) {
    mp_vfs_rename(str("/apps/next"), str("/apps/active"));
    nlr_pop();
    bundle_mgr_trial_passed(true);
    return;
  }
  // Renamed already: a reset after the rename, before the core ended the
  // trial's record (bundle_mgr_trial_pass_due()).
  bool renamed = false;
  if (nlr_push(&nlr) == 0) {
    mp_vfs_stat(str("/apps/active"));
    nlr_pop();
    renamed = true;
  }
  bundle_mgr_trial_passed(renamed);
}

static const mp_rom_map_elem_t bundle_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_nodescale_dot__bundle) },
  { MP_ROM_QSTR(MP_QSTR_pending), MP_ROM_PTR(&bundle_pending_obj) },
  { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&bundle_info_obj) },
  { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&bundle_read_obj) },
  { MP_ROM_QSTR(MP_QSTR_installed), MP_ROM_PTR(&bundle_installed_obj) },
  { MP_ROM_QSTR(MP_QSTR_trial), MP_ROM_PTR(&bundle_trial_obj) },
  { MP_ROM_QSTR(MP_QSTR_hold), MP_ROM_PTR(&bundle_hold_obj) },
  { MP_ROM_QSTR(MP_QSTR_running), MP_ROM_PTR(&bundle_running_obj) },
  { MP_ROM_QSTR(MP_QSTR_incompatible), MP_ROM_PTR(&bundle_incompatible_obj) },
  { MP_ROM_QSTR(MP_QSTR_lost), MP_ROM_PTR(&bundle_lost_obj) },
  { MP_ROM_QSTR(MP_QSTR_previous), MP_ROM_PTR(&bundle_previous_obj) },
  { MP_ROM_QSTR(MP_QSTR_rollback), MP_ROM_PTR(&bundle_rollback_obj) },
  { MP_ROM_QSTR(MP_QSTR_rolled_back), MP_ROM_PTR(&bundle_rolled_back_obj) },
  { MP_ROM_QSTR(MP_QSTR_DAMAGED), MP_ROM_INT(APP_ERR_DAMAGED) },
  { MP_ROM_QSTR(MP_QSTR_INCOMPATIBLE), MP_ROM_INT(APP_ERR_INCOMPATIBLE) },
};
static MP_DEFINE_CONST_DICT(bundle_globals, bundle_globals_table);

const mp_obj_module_t nodescale_bundle_module = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&bundle_globals,
};
