// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The OTA manager's tick (node/ota_mgr.c) against the trial (node/fw_trial_port.h)
// and the slot (fw_slot_owner.h), both stubbed: a goal that does not name the
// armed image disarms it, except the previous core a revert fetched, which the
// trial holds for its install.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../../node/ota_mgr.c"

#define OLD 1.1f
#define NEW 1.2f
#define THIRD 1.3f

static int s_failures;

#define CHECK(cond)                                                    \
  do {                                                                 \
    if (!(cond)) {                                                     \
      printf("test_ota_mgr: %s:%d: %s\n", __FILE__, __LINE__, #cond); \
      s_failures++;                                                    \
    }                                                                  \
  } while (0)

// ------------------------------------------------------------- the stubs

// The trial: reverting toward s_prev, or none.
static bool s_reverting;
static float s_prev;

void fw_trial_port_init(void) {}
void fw_trial_port_committing(float version) { (void)version; }
bool fw_trial_port_owns_goal(float goal) { (void)goal; return s_reverting; }
bool fw_trial_port_keeps_armed(float armed) { return s_reverting && armed > 0.0f && fw_version_eq(armed, s_prev); }
void fw_trial_port_show(void) {}

// The slot: the image armed, and what disarmed it.
static float s_armed;
static int s_disarms;

float fw_slot_armed_version(void) { return s_armed; }
void fw_slot_disarm_for(float goal)
{
  goal = fabsf(goal);
  if (goal == 0.0f || s_armed <= 0.0f || fw_version_eq(goal, s_armed)) {
    return;
  }
  s_armed = 0.0f;
  s_disarms++;
}
void fw_slot_poll(void) {}
bool fw_slot_committing(void) { return false; }
bool fw_slot_held(void) { return false; }
bool fw_slot_check_pending(void) { return false; }
bool fw_slot_commit_if_armed(float version) { (void)version; return false; }
void fw_slot_delta_goal_seen(float goal, float cur) { (void)goal; (void)cur; }
void fw_slot_retire_coproc_if_running(float cur, float goal) { (void)cur; (void)goal; }
float fw_slot_coproc_staged_version(void) { return 0.0f; }
bool fw_slot_delta_wanted(float version) { (void)version; return false; }
void fw_slot_delta_refuse(float version) { (void)version; }
void fw_slot_restore_staged(void) {}
void fw_slot_claim_commit_reset(void) {}
uint32_t fw_slot_staged_image_id(void) { return 0; }
fw_image_target_t fw_slot_staged_target(void) { return (fw_image_target_t)0; }
float fw_slot_staged_version(void) { return 0.0f; }
void fw_slot_get_stats(fw_slot_stats_t *out) { memset(out, 0, sizeof *out); }

// Nothing else runs: no fetch, no DFU, no multicast, no gateway known.
bool fw_fetch_active(void) { return false; }
void fw_fetch_abort(void) {}
void fw_fetch_filename(char *buf, size_t len, fw_image_target_t target, float version)
{
  (void)target;
  (void)snprintf(buf, len, "main-v%.1f.gbl", (double)version);
}
bool fw_fetch_start_file(fw_image_target_t target, const char *name, float version, const net_addr_t *gateway,
                         fw_fetch_done_fn done)
{
  (void)target, (void)name, (void)version, (void)gateway, (void)done;
  return false;
}
bool coproc_dfu_active(void) { return false; }
bool coproc_dfu_start(coproc_dfu_done_fn done) { (void)done; return false; }
void coproc_dfu_get_status(coproc_dfu_status_t *out) { memset(out, 0, sizeof *out); }
const char *coproc_dfu_result_name(coproc_dfu_result_t r) { (void)r; return "?"; }
void mfota_rx_tick(void) {}
void mfota_rx_get_status(mfota_rx_status_t *out) { memset(out, 0, sizeof *out); }
void mfota_asm_get_status(mfota_asm_status_t *out) { memset(out, 0, sizeof *out); }
static mfota_asm_stats_t s_asm_stats;
const mfota_asm_stats_t *mfota_asm_get_stats(void) { return &s_asm_stats; }
bool net_core_gateway(net_addr_t *out) { (void)out; return false; }
void tftp_get_get_status(tftp_get_status_t *out) { memset(out, 0, sizeof *out); }
const char *tftp_get_result_name(tftp_get_result_t r) { (void)r; return "?"; }

// The runtime: the tick is captured to be run by hand; time stands still.
static PeriodicEventHandler_t s_tick;
app_timer_t register_periodic_event(PeriodicEventHandler_t handler, uint32_t period_ms)
{
  (void)period_ms;
  s_tick = handler;
  return (app_timer_t)1;
}
void post_event_handler_delayed(AppEventHandler_t func, void *arg, uint32_t delay_ms)
{
  (void)func, (void)arg, (void)delay_ms;
}
uint64_t get_system_time_ms(void) { return 1000000u; }
uint64_t core_uptime_ms(void) { return 1000000u; }   // the log's timestamps
void cli_register(const char *name, void (*fn)(int, char **), const char *help) { (void)name, (void)fn, (void)help; }
sl_status_t commit_nv(void) { return SL_STATUS_OK; }
// NV holds the version record of the core that runs (NV_KEY_LAST_MAIN_FW), so
// no goal is dropped as stale.
static float s_last_main = NEW;
nvm3_Handle_t *nvm3_defaultHandle;
Ecode_t nvm3_getObjectInfo(nvm3_Handle_t *h, nvm3_ObjectKey_t key, uint32_t *type, size_t *len)
{
  (void)h, (void)type;
  if (key != NV_KEY_LAST_MAIN_FW) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  *len = sizeof s_last_main;
  return ECODE_NVM3_OK;
}
Ecode_t nvm3_readData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, void *value, size_t len)
{
  (void)h;
  if (key != NV_KEY_LAST_MAIN_FW || len != sizeof s_last_main) {
    return ECODE_NVM3_ERR_KEY_NOT_FOUND;
  }
  memcpy(value, &s_last_main, len);
  return ECODE_NVM3_OK;
}
Ecode_t nvm3_writeData(nvm3_Handle_t *h, nvm3_ObjectKey_t key, const void *value, size_t len)
{
  (void)h;
  if (key == NV_KEY_LAST_MAIN_FW && len == sizeof s_last_main) {
    memcpy(&s_last_main, value, len);
  }
  return ECODE_NVM3_OK;
}

// ------------------------------------------------------------- the cases

// One tick of the manager with the core running @p cur, its goal @p goal, and
// @p armed in the slot.
static void tick_with(float cur, float goal, float armed)
{
  fw_target_props_t self = fw_target_props(fw_target_applied(FW_APPLY_SELF), features_get_node());
  *self.cur = cur;
  *self.goal = goal;
  *self.arm = armed;
  s_armed = armed;
  s_disarms = 0;
  s_tick(NULL);
}

int main(void)
{
  ota_mgr_init();
  if (s_tick == NULL) {
    printf("test_ota_mgr: the OTA tick was not registered\n");
    return 1;
  }

  // No trial: a goal that does not name the armed image disarms it.
  s_reverting = false;
  tick_with(NEW, THIRD, OLD);
  CHECK(s_armed == 0.0f && s_disarms == 1);

  // A revert toward OLD, the goal still naming the failed NEW core: the
  // previous core the revert fetched stays armed for its install.
  s_reverting = true;
  s_prev = OLD;
  tick_with(NEW, NEW, OLD);
  CHECK(s_armed == OLD && s_disarms == 0);
  // ... and with the goal naming a third core, or withdrawn to 0.
  tick_with(NEW, THIRD, OLD);
  CHECK(s_armed == OLD && s_disarms == 0);
  tick_with(NEW, 0.0f, OLD);
  CHECK(s_armed == OLD && s_disarms == 0);
  // ... and a multicast enrollment for the failed core.
  tick_with(NEW, -NEW, OLD);
  CHECK(s_armed == OLD && s_disarms == 0);

  // During a revert, an image other than the previous core still follows the goal.
  tick_with(NEW, NEW, THIRD);
  CHECK(s_armed == 0.0f && s_disarms == 1);

  if (s_failures != 0) {
    printf("test_ota_mgr: %d failed\n", s_failures);
    return 1;
  }
  printf("test_ota_mgr: ok\n");
  return 0;
}
