// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The WP2's firmware targets (core/ota/fw_target.h): the FG25, the core's own
 * chip, and the MG24, the radio coprocessor it feeds from the slot. The FG25
 * dev kit and the MG24 dev kit build the node core against this board's
 * headers and take the same table. Every value here is on the wire or in the
 * data model: the target bytes (fw_slot_owner.h), the gateway's file names,
 * and the base set's properties. */

#include "fw_target.h"

#include "fw_slot_owner.h"

const fw_target_t fw_targets[] = {
  {
    .target = FW_IMAGE_MAIN,
    .apply = FW_APPLY_SELF,
    .name = "main",
    .tag = "Main",
    .file_prefix = "main",
    .goal = FW_PROP(fwMainSet, float),
    .cur = FW_PROP(fwMainCur, float),
    .pct = FW_PROP(fwMainPct, int32_t),
    .sta = FW_PROP(fwMainSta, fw_ota_state_t),
    .err = FW_PROP(fwMainErr, fw_ota_err_t),
    .arm = FW_PROP(fwMainArm, float),
    .cmt = FW_PROP(fwMainCmt, float),
  },
  {
    .target = FW_IMAGE_COPROC,
    .apply = FW_APPLY_FED,
    .name = "coproc",
    .tag = "Coproc",
    .file_prefix = "coproc",
    .goal = FW_PROP(fwCoprocSet, float),
    .cur = FW_PROP(fwCoprocCur, float),
    .pct = FW_PROP(fwCoprocPct, int32_t),
    .sta = FW_PROP(fwCoprocSta, fw_ota_state_t),
    .err = FW_PROP(fwCoprocErr, fw_ota_err_t),
    .arm = FW_PROP_NONE,
    .cmt = FW_PROP_NONE,
  },
};

const uint8_t fw_target_count = sizeof fw_targets / sizeof fw_targets[0];

_Static_assert(sizeof fw_targets / sizeof fw_targets[0] <= FW_TARGET_MAX, "FW_TARGET_MAX holds every target");
