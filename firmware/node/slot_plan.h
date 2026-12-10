// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* slot_plan: who may write which pages of the image slot (AppPartitions.md §10).
 *
 * The slot is P pages. Downloads (a core GBL, a coprocessor GBL, a bundle) are
 * written from page 0 up. The application area sits at the top: the running
 * image in the top `image` pages, and below it the rollback copy of the image
 * that ran before, `copy` pages ending `copy_top` pages below the top:
 *
 *   page 0                                                         page P
 *   | download or staged bundle ->  ...  | copy |  (gap)  |  image  |
 *                                        ^ P - copy_top - copy      ^ P - image
 *
 * This header is policy only, in pages, with no flash and no state, so the
 * host tests hold every writer to it (core/tests/test_slot_plan.c):
 * fw_slot.c asks slot_plan_download() at each download's start, app_area.c
 * asks slot_plan_place() and slot_plan_restore() before it writes the area.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

/* The application area, in pages. image 0: no application. copy 0: no copy.
 * Invariants (slot_area_ok): the copy lies wholly below the image
 * (copy_top >= image), ends no lower than its own size below the top
 * (copy_top >= copy, so a rollback's new image never overlaps it), and lies
 * inside the slot. slot_plan_place() makes only such areas. */
typedef struct {
  uint16_t image;
  uint16_t copy;
  uint16_t copy_top;
} slot_area_t;

/* Pages from the area's lowest page to the slot's top. */
static inline uint32_t slot_area_pages(const slot_area_t *a)
{
  uint32_t copy_end = a->copy != 0 ? (uint32_t)a->copy_top + a->copy : 0u;
  return copy_end > a->image ? copy_end : a->image;
}

static inline bool slot_area_ok(const slot_area_t *a, uint32_t slot_pages)
{
  return slot_area_pages(a) <= slot_pages &&
         (a->copy == 0 || (a->copy_top >= a->image && a->copy_top >= a->copy));
}

static inline uint32_t slot_pages_for(uint32_t bytes, uint32_t page_size)
{
  return (bytes + page_size - 1u) / page_size;
}

typedef enum {
  SLOT_DL_FITS,        /* below the area */
  SLOT_DL_DROPS_COPY,  /* fits once the rollback copy goes */
  SLOT_DL_TAKES_APP,   /* a core image that fits only once the application goes */
  SLOT_DL_REFUSED,     /* too big, or not now (below) */
} slot_dl_t;

/* A download of @p pages pages may start. @p core: a main-SoC core image, the
 * one download that may take the application's place. @p held_image: an
 * image the core has verified and armed, or is committing, is in the slot;
 * the bootloader installs from it, so nothing may write the slot until it is
 * gone (fw_slot_disarm_for(), or the commit's reboot). @p area_busy: the area is
 * being written (an install or a rollback), so neither of its parts can be
 * given up now. */
static inline slot_dl_t slot_plan_download(const slot_area_t *a, uint32_t slot_pages, uint32_t pages, bool core,
                                           bool held_image, bool area_busy)
{
  if (held_image || pages == 0 || pages > slot_pages) {
    return SLOT_DL_REFUSED;
  }
  if (pages <= slot_pages - slot_area_pages(a)) {
    return SLOT_DL_FITS;
  }
  if (area_busy) {
    return SLOT_DL_REFUSED;
  }
  if (pages <= slot_pages - a->image) {
    return SLOT_DL_DROPS_COPY;
  }
  return core ? SLOT_DL_TAKES_APP : SLOT_DL_REFUSED;
}

typedef enum {
  SLOT_PLACE_OK,           /* the new image, and the copy as asked */
  SLOT_PLACE_NO_COPY,      /* the new image, but the older copy it overlaps goes */
  SLOT_PLACE_NO_ROOM,      /* the new image does not fit beside what is staged */
  SLOT_PLACE_NO_COPY_ROOM, /* refused: no room to keep the running image as the copy */
} slot_place_t;

/* Where a new image of @p pages pages goes: always the top. @p low is the
 * pages the slot's own content holds from page 0 (the bundle being
 * installed). @p copy_running: copy the running image (a->image pages) below
 * the new one first, and refuse when there is no room for it: the new image
 * is written over the running one, which only its copy can bring back after
 * a failed write or a reset (firmware/python/tools/bundle.py fails a build
 * that could come to this). Otherwise any existing copy is kept where it lies, if
 * the new image leaves it whole. @p out is the area once the install is
 * done. The copy goes below both the old image and the new one, so the copy
 * never overlaps what it is copied from nor what is written after it. */
static inline slot_place_t slot_plan_place(const slot_area_t *a, uint32_t slot_pages, uint32_t low, uint32_t pages,
                                           bool copy_running, slot_area_t *out)
{
  if (pages == 0 || low > slot_pages || pages > slot_pages - low) {
    return SLOT_PLACE_NO_ROOM;
  }
  out->image = (uint16_t)pages;
  out->copy = 0;
  out->copy_top = 0;
  if (copy_running && a->image != 0) {
    uint32_t top = a->image > pages ? a->image : pages;
    if (top + a->image <= slot_pages - low) {
      out->copy = a->image;
      out->copy_top = (uint16_t)top;
      return SLOT_PLACE_OK;
    }
    return SLOT_PLACE_NO_COPY_ROOM;
  }
  if (!copy_running && a->copy != 0 && a->copy_top >= pages &&
      (uint32_t)a->copy_top + a->copy <= slot_pages - low) {
    out->copy = a->copy;
    out->copy_top = a->copy_top;
    return SLOT_PLACE_OK;
  }
  return a->copy != 0 ? SLOT_PLACE_NO_COPY : SLOT_PLACE_OK;
}

/* The rollback: the copy back to the top, as the image, and no copy after.
 * copy_top >= copy, so the image's new pages never overlap the copy being
 * read. False with no copy (or an area that breaks the invariant). */
static inline bool slot_plan_restore(const slot_area_t *a, slot_area_t *out)
{
  if (a->copy == 0 || a->copy_top < a->copy) {
    return false;
  }
  out->image = a->copy;
  out->copy = 0;
  out->copy_top = 0;
  return true;
}

/* A download may write page @p page: below the area, or anywhere once the
 * area is given up (slot_plan_download's DROPS_COPY and TAKES_APP shrink the
 * area first). */
static inline bool slot_plan_download_writable(const slot_area_t *a, uint32_t slot_pages, uint32_t page)
{
  return page < slot_pages - slot_area_pages(a);
}

/* The installer or a rollback may write page @p page: inside the image. */
static inline bool slot_plan_image_writable(const slot_area_t *a, uint32_t slot_pages, uint32_t page)
{
  return page >= slot_pages - a->image && page < slot_pages;
}
