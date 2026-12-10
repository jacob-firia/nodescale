// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The image slot's policy (firmware/node/slot_plan.h), against every writer:
// a core download (unicast, multicast or USB), a coprocessor download, a
// bundle download, the installer placing a new image and its rollback copy, and a
// rollback. The real sizes first (the release and debug cores' GBLs, a large
// application), then every small case exhaustively: no writer's pages ever
// overlap what another holds.

#include <assert.h>
#include <stdio.h>

#include "slot_plan.h"

#define PAGE 8192u
#define P 80u   // 640 KB

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

static bool overlap(uint32_t a0, uint32_t a1, uint32_t b0, uint32_t b1)
{
  return a0 < b1 && b0 < a1;
}

static void real_sizes(void)
{
  const uint32_t release = slot_pages_for(527776u, PAGE);   // 65
  const uint32_t debug = slot_pages_for(560520u, PAGE);     // 69
  const uint32_t coproc = slot_pages_for(171696u, PAGE);    // 21
  const uint32_t app = 13;                                  // 92,210 B and the 8 KB margin
  const uint32_t bundle = slot_pages_for(90409u, PAGE);     // 12
  CHECK(release == 65 && debug == 69 && coproc == 21 && bundle == 12);

  slot_area_t a = { .image = app, .copy = 0, .copy_top = 0 };
  CHECK(slot_plan_download(&a, P, release, true, false, false) == SLOT_DL_FITS);
  CHECK(slot_plan_download(&a, P, debug, true, false, false) == SLOT_DL_TAKES_APP);
  CHECK(slot_plan_download(&a, P, coproc, false, false, false) == SLOT_DL_FITS);
  CHECK(slot_plan_download(&a, P, bundle, false, false, false) == SLOT_DL_FITS);

  // With the rollback copy below the application: a release core needs the copy's pages.
  slot_area_t c = { .image = app, .copy = app, .copy_top = app };
  CHECK(slot_area_pages(&c) == 26);
  CHECK(slot_plan_download(&c, P, release, true, false, false) == SLOT_DL_DROPS_COPY);
  CHECK(slot_plan_download(&c, P, bundle, false, false, false) == SLOT_DL_FITS);
  CHECK(slot_plan_download(&c, P, coproc, false, false, false) == SLOT_DL_FITS);
  // Not while the area is being written: neither part can go now.
  CHECK(slot_plan_download(&c, P, release, true, false, true) == SLOT_DL_REFUSED);
  CHECK(slot_plan_download(&c, P, bundle, false, false, true) == SLOT_DL_FITS);

  // An armed or committing core image: every writer is refused, the core's own too.
  CHECK(slot_plan_download(&a, P, release, true, true, false) == SLOT_DL_REFUSED);
  CHECK(slot_plan_download(&a, P, bundle, false, true, false) == SLOT_DL_REFUSED);
  CHECK(slot_plan_download(&a, P, coproc, false, true, false) == SLOT_DL_REFUSED);

  // Bigger than the slot, or nothing: refused.
  CHECK(slot_plan_download(&a, P, P + 1, true, false, false) == SLOT_DL_REFUSED);
  CHECK(slot_plan_download(&a, P, 0, true, false, false) == SLOT_DL_REFUSED);

  // Installing the application's next version over the staged 12-page bundle: copy, then image.
  slot_area_t out;
  CHECK(slot_plan_place(&a, P, bundle, app, true, &out) == SLOT_PLACE_OK);
  CHECK(out.image == app && out.copy == app && out.copy_top == app);
  // A first install: nothing to copy.
  slot_area_t none = { 0, 0, 0 };
  CHECK(slot_plan_place(&none, P, bundle, app, true, &out) == SLOT_PLACE_OK && out.copy == 0);
  // The rollback: the copy back to the top.
  CHECK(slot_plan_restore(&c, &out) && out.image == app && out.copy == 0);
  CHECK(!slot_plan_restore(&a, &out));
}

// Every area, staged size, new size and choice in a small slot.
static void exhaustive(void)
{
  const uint32_t sp = 12;
  for (uint32_t image = 0; image <= sp; image++) {
    for (uint32_t copy = 0; copy <= sp; copy++) {
      for (uint32_t ctop = 0; ctop <= sp; ctop++) {
        slot_area_t a = { (uint16_t)image, (uint16_t)copy, (uint16_t)(copy ? ctop : 0) };
        if (!slot_area_ok(&a, sp) || (copy == 0 && ctop != 0)) {
          continue;
        }
        const uint32_t area_lo = sp - slot_area_pages(&a);

        // Downloads: what each outcome lets the download write.
        for (uint32_t pages = 0; pages <= sp + 1; pages++) {
          for (int core = 0; core < 2; core++) {
            for (int held = 0; held < 2; held++) {
              for (int busy = 0; busy < 2; busy++) {
                slot_dl_t d = slot_plan_download(&a, sp, pages, core, held, busy);
                if (held || pages == 0 || pages > sp) {
                  CHECK(d == SLOT_DL_REFUSED);
                } else if (d == SLOT_DL_FITS) {
                  CHECK(pages <= area_lo);
                  for (uint32_t pg = 0; pg < pages; pg++) {
                    CHECK(slot_plan_download_writable(&a, sp, pg));
                    CHECK(!slot_plan_image_writable(&a, sp, pg) || a.image == 0);
                  }
                } else if (d == SLOT_DL_DROPS_COPY) {
                  CHECK(!busy && pages > area_lo && pages <= sp - image);
                  slot_area_t left = { a.image, 0, 0 };
                  CHECK(slot_plan_download_writable(&left, sp, pages - 1));
                } else if (d == SLOT_DL_TAKES_APP) {
                  CHECK(core && !busy && pages > sp - image);
                } else {
                  CHECK(!(pages <= area_lo));
                  CHECK(busy || !core);
                }
                // Never may a download write the image's pages while it stands.
                if (image != 0 && d != SLOT_DL_TAKES_APP && d != SLOT_DL_REFUSED) {
                  CHECK(pages <= sp - image);
                }
              }
            }
          }
        }

        // The installer: the new image and the copy never overlap the staged
        // bundle, each other, or (the copy) the running image it is copied from.
        for (uint32_t low = 0; low <= sp; low++) {
          for (uint32_t pages = 0; pages <= sp + 1; pages++) {
            for (int want = 0; want < 2; want++) {
              slot_area_t out = { 99, 99, 99 };
              slot_place_t r = slot_plan_place(&a, sp, low, pages, want, &out);
              if (pages == 0 || pages + low > sp) {
                CHECK(r == SLOT_PLACE_NO_ROOM);
                continue;
              }
              // A running image to keep and no room for its copy below the
              // new one: refused, never written over with nothing to return to.
              if (want && image != 0 && (pages > image ? pages : image) + image > sp - low) {
                CHECK(r == SLOT_PLACE_NO_COPY_ROOM);
                continue;
              }
              CHECK(r != SLOT_PLACE_NO_ROOM && r != SLOT_PLACE_NO_COPY_ROOM);
              if (want && image != 0) {
                CHECK(r == SLOT_PLACE_OK);
              }
              CHECK(out.image == pages && slot_area_ok(&out, sp));
              CHECK(sp - out.image >= low);
              if (out.copy != 0) {
                uint32_t c0 = sp - out.copy_top - out.copy, c1 = sp - out.copy_top;
                CHECK(c0 >= low);
                CHECK(!overlap(c0, c1, sp - out.image, sp));
                if (want) {
                  CHECK(out.copy == image);
                  CHECK(!overlap(c0, c1, sp - image, sp));   // the source stays whole while copied
                } else {
                  CHECK(out.copy == a.copy && out.copy_top == a.copy_top);
                }
              }
              if (r == SLOT_PLACE_OK && want && image != 0) {
                CHECK(out.copy == image);
              }
            }
          }
        }

        // The rollback: the copy's pages are not the ones written.
        slot_area_t out;
        if (slot_plan_restore(&a, &out)) {
          uint32_t c0 = sp - a.copy_top - a.copy, c1 = sp - a.copy_top;
          CHECK(out.image == a.copy && out.copy == 0);
          CHECK(!overlap(c0, c1, sp - out.image, sp));
        } else {
          CHECK(a.copy == 0);
        }
      }
    }
  }
}

int main(void)
{
  real_sizes();
  exhaustive();
  printf("test_slot_plan: %d checks, 0 failed\n", s_checks);
  return 0;
}
