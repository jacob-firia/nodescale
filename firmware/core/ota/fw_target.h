// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* fw_target — the firmware images a board's node takes, as its port lists them.
 *
 * A board has one or more chips whose firmware the gateway updates. The port
 * names each in its table, fw_targets[]: the byte that names the image on the
 * wire (the multicast header, the staged record, the USB update), the prefix
 * and extension of the file the gateway serves it as, the base set's
 * properties that carry its goal, progress and state, and how the node applies
 * it. The OTA core (fw_fetch.h, mfota_rx.h, mfota_asm.h, fw_slot.h) iterates
 * the table and names no chip. An application bundle (FW_IMAGE_APP) and a data
 * file (FW_IMAGE_DATA) are the core's own and are never in the table.
 *
 * The table lives with the board's code, never under core/.
 */

#ifndef FW_TARGET_H
#define FW_TARGET_H

#include <stddef.h>
#include <stdint.h>

#include "features.h"
#include "fw_slot.h"

/* The base set's properties, the one place this header names the set. */
typedef node_properties_t fw_base_props_t;

#ifdef __cplusplus
extern "C" {
#endif

/* The most targets a table holds. */
#define FW_TARGET_MAX 4

/* How the node applies an image once the slot holds it, checked. */
typedef enum {
  /* The image of the chip this core runs on: held armed in the slot, then
   * installed by its bootloader when the commit property names its version. */
  FW_APPLY_SELF,
  /* Another chip's image: staged in the slot and fed to that chip by the port.
   * ARMED on its state property means "staged for the enrolled version". */
  FW_APPLY_FED,
} fw_apply_t;

/* A property the target has not got (arm and commit on a fed target). */
#define FW_PROP_NONE 0xFFFFu

/* A property of the base set, as an offset into fw_base_props_t, checked
 * against the type the core reads it as: a field of another type fails the
 * build (comparison of distinct pointer types). */
#define FW_PROP(field, type) \
  ((uint16_t)(offsetof(fw_base_props_t, field) + 0u * sizeof(&((fw_base_props_t *)0)->field == (type *)0)))

typedef struct {
  fw_image_target_t target;  /* the wire byte: never FW_IMAGE_APP or FW_IMAGE_DATA */
  fw_apply_t apply;
  const char *name;          /* in log lines and at the console ("<name> image v0.4") */
  const char *tag;           /* the short form the receiver's lines use ("<tag> 0.4") */
  const char *file_prefix;   /* the gateway's file for version M.m: <prefix>-vM_m.<file_ext> */
  const char *file_ext;      /* that file's extension, without the dot; NULL: "gbl" */
  uint16_t goal;             /* float: the goal (>0 download, <0 multicast enrollment for |v|) */
  uint16_t cur;              /* float: the version running */
  uint16_t pct;              /* int32_t: progress percent */
  uint16_t sta;              /* fw_ota_state_t */
  uint16_t err;              /* fw_ota_err_t */
  uint16_t arm;              /* float: the version held armed; FW_APPLY_SELF only */
  uint16_t cmt;              /* float: the commit request; FW_APPLY_SELF only */
} fw_target_t;

/* The port's table, and its length (at most FW_TARGET_MAX). */
extern const fw_target_t fw_targets[];
extern const uint8_t fw_target_count;

/* A target's properties in @p w; NULL for one it has not got. */
typedef struct {
  float *goal;
  float *cur;
  int32_t *pct;
  fw_ota_state_t *sta;
  fw_ota_err_t *err;
  float *arm;
  float *cmt;
} fw_target_props_t;

static inline void *fw_target_prop_(fw_base_props_t *w, uint16_t offset)
{
  return offset == FW_PROP_NONE ? NULL : (void *)((uint8_t *)w + offset);
}

static inline fw_target_props_t fw_target_props(const fw_target_t *t, fw_base_props_t *w)
{
  fw_target_props_t p = {
    (float *)fw_target_prop_(w, t->goal),         (float *)fw_target_prop_(w, t->cur),
    (int32_t *)fw_target_prop_(w, t->pct),        (fw_ota_state_t *)fw_target_prop_(w, t->sta),
    (fw_ota_err_t *)fw_target_prop_(w, t->err),   (float *)fw_target_prop_(w, t->arm),
    (float *)fw_target_prop_(w, t->cmt),
  };
  return p;
}

/* The table's entry for a wire byte, or NULL (a bundle, a data file, a byte
 * the board does not take). */
static inline const fw_target_t *fw_target_find(fw_image_target_t target)
{
  for (uint8_t i = 0; i < fw_target_count; i++) {
    if (fw_targets[i].target == target) {
      return &fw_targets[i];
    }
  }
  return NULL;
}

/* The first entry applied as @p apply, or NULL. */
static inline const fw_target_t *fw_target_applied(fw_apply_t apply)
{
  for (uint8_t i = 0; i < fw_target_count; i++) {
    if (fw_targets[i].apply == apply) {
      return &fw_targets[i];
    }
  }
  return NULL;
}

/* Whether @p target is in the table and applied as @p apply. */
static inline bool fw_target_is(fw_image_target_t target, fw_apply_t apply)
{
  const fw_target_t *t = fw_target_find(target);
  return t != NULL && t->apply == apply;
}

#ifdef __cplusplus
}
#endif

#endif /* FW_TARGET_H */
