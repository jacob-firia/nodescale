// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The image storage slot's owner (core/ota/fw_slot.h, fw_slot_owner.h),
 * over the bootloader's internal storage slot 0: 640 KB at 0x08136000 (flash_layout.h)
 * (TheoryOfOps.md 6.1). The staged record, the sliced check and the
 * commit's rules: firmware/docs/MulticastUpdate.md.
 *
 * Before anything is armed or fed to the coprocessor, the image's
 * GBL application tag must carry the product ID this board's images are built
 * with (fw_slot_owner.h). An image built for another board on the same chips
 * would drive this board's boot inputs and shared nets (ports/wp2/WP2Hardware.md
 * §9, C1); the check keeps a campaign or rollout of one from being installed. */

#include "fw_slot_owner.h"

#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

#include "app.h"
#include "app_log.h"
#include "btl_interface.h"
#include "btl_interface_storage.h"
#include "cmsis_os2.h"
#if defined(FW_SLOT_RAW_BASE)
#include "em_msc.h"
#else
#include "app_area.h"
#include "bundle_z.h"
#endif
#include "bundle.h"
#include "crc32.h"
#include "features.h"
#include "fw_target.h"
#include "fw_trial_port.h"
#include "gbl_verify.h"
#include "nv_keys.h"
#include "nvm3_default.h"
#include "reset.h"
#include "sl_sleeptimer.h"
#include "log_ring.h"

#define SLOT_ID          0
#define SLOT_MAX_PAGES   128     /* 640 KB of 8 KB pages is 80 */

#define CHECK_SLICE_MS   20      /* well inside AppMain's 50 ms handler warning */
#define CHECK_READ_LEN   GBL_VERIFY_STEP_LEN   /* 256: one read, and one signature-check step */

/* The commit's reboot waits this long for its log line to reach a host. */
#define COMMIT_DELAY_MS  200

/* GBL tags (btl_gbl_format.h): the header comes first, the application tag
 * after it and before any program data. */
#define GBL_TAG_HEADER       0x03A617EBUL
#define GBL_TAG_APPLICATION  0xF40A0AF4UL
#define GBL_HEAD_LEN         64

/* The product IDs the node's images carry: the main SoC's (the image this
 * core applies to itself, FW_APPLY_SELF) is this image's own application
 * properties' (the SDK's app_properties.c), so a main-SoC dev kit, whose
 * images carry its own, takes only its own; the coprocessor's
 * (FW_APPLY_FED) is the image the main SoC feeds to its coprocessor. A
 * coprocessor dev kit stages the node's images to measure a campaign, so it checks for
 * the node's. */
extern const ApplicationProperties_t sl_app_properties;
static const uint8_t s_fed_product_id[16] = FW_PRODUCT_ID_COPROC;
#if defined(FW_SLOT_RAW_BASE)
static const uint8_t s_self_product_id[16] = FW_PRODUCT_ID_MAIN;
#else
#define s_self_product_id (sl_app_properties.app.productId)
#endif

/* The core's own image (FW_APPLY_SELF) held armed for its commit this boot,
 * mirrored to its arm property; 0 for none. Set only by a check that passed. */
static float s_armed_version;
/* A commit was accepted: the bootloader installs from the slot at the reboot,
 * and finishes an install a power cut interrupts from it at the next boot. */
static bool s_committing;

static bool s_check_pending;
static bool s_leased;               /* a fed chip's update or a bundle install reads the slot */
static uint32_t s_gen;              /* fw_slot_generation() */
static fw_image_target_t s_target;  /* the last begin's */
static uint32_t s_image_size;       /* the last begin's, exact */
static uint32_t s_write_base;       /* where it lies: the slot's start, or a bundle in transit's place */
static uint32_t s_base;             /* the slot's address, from the bootloader */
static uint32_t s_erased[SLOT_MAX_PAGES / 32];
static fw_slot_stats_t s_stats;

/* The staged record: an image that was assembled and verified, so the hold
 * survives a reboot. s_staged mirrors it while the slot holds that image and
 * it has been checked this boot; image_id 0 means nothing is staged. */
typedef struct {
  uint8_t  target;      /* fw_image_target_t */
  uint8_t  reserved[3];
  float    version;
  uint32_t image_id;    /* CRC-32 of the image, checked against the slot at boot */
  uint32_t size;
  uint32_t src_id;      /* a bundle expanded from a transit file: that file's CRC-32; else 0 */
} staged_nv_t;
static staged_nv_t s_staged;

/* A core before bundles in transit wrote the record without src_id. */
#define STAGED_NV_V1_LEN offsetof(staged_nv_t, src_id)

static bool read_record(staged_nv_t *rec)
{
  uint32_t type;
  size_t len;
  memset(rec, 0, sizeof *rec);
  return nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_FW_STAGED_IMAGE, &type, &len) == ECODE_NVM3_OK &&
         (len == sizeof *rec || len == STAGED_NV_V1_LEN) &&
         nvm3_readData(nvm3_defaultHandle, NV_KEY_FW_STAGED_IMAGE, rec, len) == ECODE_NVM3_OK;
}

// ------------------------------------------------------------ state words

// A target's properties (fw_target.h); every pointer NULL for a bundle's
// (bundle_mgr's) and a data file's (data_fetch's), which have none here.
static fw_target_props_t props_of(fw_image_target_t target)
{
  const fw_target_t *t = fw_target_find(target);
  if (t == NULL) {
    return (fw_target_props_t){ NULL, NULL, NULL, NULL, NULL, NULL, NULL };
  }
  return fw_target_props(t, features_get_node());
}

// The core's own image's properties: its arm, cur and state.
static fw_target_props_t self_props(void)
{
  const fw_target_t *t = fw_target_applied(FW_APPLY_SELF);
  return props_of(t != NULL ? t->target : FW_IMAGE_APP);
}

static void set_armed_prop(float version)
{
  fw_target_props_t p = self_props();
  if (p.arm != NULL) {
    *p.arm = version;
  }
}

static float self_cur(void)
{
  fw_target_props_t p = self_props();
  return p.cur != NULL ? *p.cur : 0.0f;
}

static void report(fw_image_target_t target, int32_t pct, fw_ota_state_t sta, fw_ota_err_t err)
{
  fw_target_props_t p = props_of(target);
  if (p.pct == NULL) {
    return;
  }
  *p.pct = pct;
  *p.sta = sta;
  *p.err = err;
}

static void report_self(int32_t pct, fw_ota_state_t sta, fw_ota_err_t err)
{
  const fw_target_t *t = fw_target_applied(FW_APPLY_SELF);
  if (t != NULL) {
    report(t->target, pct, sta, err);
  }
}

static const char *target_name(fw_image_target_t target)
{
  const fw_target_t *t = fw_target_find(target);
  return t != NULL                   ? t->name
         : target == FW_IMAGE_APP   ? "bundle"
         : target == FW_IMAGE_APP_Z ? "bundle in transit"
         : target == FW_IMAGE_DATA  ? "data"
                                    : "?";
}

static const char *self_name(void)
{
  const fw_target_t *t = fw_target_applied(FW_APPLY_SELF);
  return t != NULL ? t->name : "?";
}

void fw_slot_forget_staged(void)
{
  fw_target_props_t p = props_of(s_staged.target);
  if (s_staged.image_id != 0 && fw_target_is(s_staged.target, FW_APPLY_FED) && *p.sta == FW_OTA_ARMED) {
    *p.pct = 0;
    *p.sta = FW_OTA_IDLE;
  }
  memset(&s_staged, 0, sizeof s_staged);
  (void)nvm3_deleteObject(nvm3_defaultHandle, NV_KEY_FW_STAGED_IMAGE);
}

// --------------------------------------------------------------- backend
//
// Where the bytes live. On the node (and dk_fg25) the bootloader's
// storage slot, which it installs from. The one-chip dev kit's (dk_mg24)
// serial bootloader has no slot, so a region of its own flash above the
// application stands in (FW_SLOT_RAW_BASE, _SIZE): there it stages and checks
// the node's images, to measure a campaign as a second Thread receiver, and
// applies none.

#if defined(FW_SLOT_RAW_BASE)

uint32_t fw_slot_size(void)
{
  s_base = FW_SLOT_RAW_BASE;
  return FW_SLOT_RAW_SIZE;
}

static int32_t erase_page(uint32_t address)
{
  MSC_Init();
  return MSC_ErasePage((uint32_t *)address) == mscReturnOk ? 0 : -1;
}

static int32_t write_storage(uint32_t offset, const uint8_t *buf, size_t len)
{
  MSC_Init();
  return MSC_WriteWord((uint32_t *)(s_base + offset), buf, len) == mscReturnOk ? 0 : -1;
}

bool fw_slot_read_at(uint32_t offset, uint8_t *buf, size_t len)
{
  offset += s_write_base;
  if ((uint64_t)offset + len > FW_SLOT_RAW_SIZE) {
    return false;
  }
  memcpy(buf, (const void *)(FW_SLOT_RAW_BASE + offset), len);
  return true;
}

#else

uint32_t fw_slot_size(void)
{
  BootloaderStorageSlot_t info = { 0 };
  bootloader_init();
  if (bootloader_getStorageSlotInfo(SLOT_ID, &info) != BOOTLOADER_OK) {
    return 0;
  }
  s_base = info.address;
  return info.length;
}

static int32_t erase_page(uint32_t address)
{
  return bootloader_eraseRawStorage(address, FLASH_PAGE_SIZE);
}

static int32_t write_storage(uint32_t offset, const uint8_t *buf, size_t len)
{
  return bootloader_writeStorage(SLOT_ID, offset, (uint8_t *)buf, len);
}

bool fw_slot_read_at(uint32_t offset, uint8_t *buf, size_t len)
{
  return bootloader_readStorage(SLOT_ID, s_write_base + offset, buf, len) == BOOTLOADER_OK;
}

#endif

// ------------------------------------------------------------------ slot

static bool s_held;                 /* the USB update session holds the slot */

void fw_slot_hold(bool held)
{
  s_held = held;
}

bool fw_slot_held(void)
{
  return s_held;
}

static bool begin(fw_image_target_t target, uint32_t image_size);

bool fw_slot_begin(fw_image_target_t target, uint32_t image_size)
{
  return !s_held && begin(target, image_size);
}

bool fw_slot_begin_held(fw_image_target_t target, uint32_t image_size)
{
  return s_held && begin(target, image_size);
}

static bool begin(fw_image_target_t target, uint32_t image_size)
{
  // A check or a fed chip's update reads what this is about to overwrite.
  if (s_check_pending || s_leased) {
    return false;
  }
  // No writer while the core's own image is armed or committing, its own
  // next one included: the bootloader installs from it. A changed goal
  // disarms it first (fw_slot_disarm_for()).
  bool held_image = s_armed_version > 0.0f || s_committing;
  if (held_image) {
    return false;
  }
  // A data file is the lowest writer: never over a staged image or bundle,
  // nor over a record the boot restore has yet to check.
  if (target == FW_IMAGE_DATA && fw_slot_any_staged()) {
    return false;
  }
  uint32_t capacity = fw_slot_size();
  if (image_size == 0 || image_size > capacity) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: an image of %lu B does not fit the slot (%lu B)\n",
                  (unsigned long)image_size, (unsigned long)capacity);
    return false;
  }
  uint32_t base = 0;
#if !defined(FW_SLOT_RAW_BASE)
  // The application's area at the slot's top: the download fits below it, or
  // takes the rollback copy's pages, or (a core image) the application's. A
  // bundle in transit lies at the top of the pages below it, leaving the room
  // beneath for the bundle it expands into.
  uint32_t pages = (image_size + FLASH_PAGE_SIZE - 1u) / FLASH_PAGE_SIZE;
  uint32_t below = 0;
  slot_dl_t d = target == FW_IMAGE_DATA    ? app_area_admit_data(pages)
                : target == FW_IMAGE_APP_Z ? app_area_admit_top(pages, &below)
                                           : app_area_admit(pages, fw_target_is(target, FW_APPLY_SELF), held_image);
  if (d == SLOT_DL_REFUSED) {
    return false;
  }
  if (target == FW_IMAGE_APP_Z) {
    base = (below - pages) * FLASH_PAGE_SIZE;
  }
#else
  // A coprocessor dev kit stages images to measure a campaign; it expands nothing.
  if (target == FW_IMAGE_APP_Z) {
    return false;
  }
#endif

  // The slot stops holding anything valid at the first write: the staged
  // record goes with it, and the arm property stops naming an image.
  set_armed_prop(0.0f);
  s_image_size = image_size;
  s_write_base = base;
  memset(s_erased, 0, sizeof s_erased);
  s_gen++;
  s_target = target;
  fw_slot_forget_staged();
  report(target, 1, FW_OTA_DOWNLOADING, FW_OTA_ERR_NONE);
  return true;
}

uint32_t fw_slot_generation(void)
{
  return s_gen;
}

// Erases each page the first time any write touches it: fragments land in
// any order. A fragment straddling a boundary erases the second page first;
// nothing can have been written there, since a page is erased only on the
// first write that touches it and no range is written twice.
bool fw_slot_write_at(uint32_t offset, const uint8_t *buf, size_t len)
{
  uint32_t limit = (s_image_size + 3u) & ~3u;
  if (len == 0 || (offset & 3u) || (len & 3u) || (uint64_t)offset + len > limit) {
    return false;
  }
#if !defined(FW_SLOT_RAW_BASE)
  // A bundle in transit names its bundle in its first block: one that is not
  // a transit file this core expands, or whose bundle has no room beneath it,
  // is refused there rather than after the whole download.
  if (s_target == FW_IMAGE_APP_Z && offset == 0) {
    bundle_z_t z;
    if (!bundle_z_parse(buf, len < s_image_size ? len : s_image_size, &z) || z.size > s_write_base) {
      core_log(APP_LOG_LEVEL_WARNING, "Slot: a bundle in transit refused at its first block (%lu B to %lu B of room)\n",
               (unsigned long)z.size, (unsigned long)s_write_base);
      report(s_target, 0, FW_OTA_ERROR, FW_OTA_ERR_WRITE);
      return false;
    }
  }
#endif
  offset += s_write_base;   // a page multiple
  for (uint32_t page = offset / FLASH_PAGE_SIZE; page <= (offset + len - 1u) / FLASH_PAGE_SIZE; page++) {
    if (page >= SLOT_MAX_PAGES) {
      return false;
    }
#if !defined(FW_SLOT_RAW_BASE)
    // Never the application's area: a core download that took its place
    // writes there only once the VM has stopped using it. A refused write is
    // sent again (the fetch's retry, the multicast's repair).
    if (!app_area_download_writable(page)) {
      return false;
    }
#endif
    if (s_erased[page >> 5] & (1u << (page & 31))) {
      continue;
    }
    int32_t ret = erase_page(s_base + page * FLASH_PAGE_SIZE);
    if (ret != 0) {
      core_log(APP_LOG_LEVEL_ERROR, "ERROR: slot page %lu erase failed (0x%lx)\n", (unsigned long)page,
                    (unsigned long)ret);
      report(s_target, 0, FW_OTA_ERROR, FW_OTA_ERR_ERASE);
      return false;
    }
    s_erased[page >> 5] |= 1u << (page & 31);
  }
  int32_t ret = write_storage(offset, buf, len);
  if (ret != 0) {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: slot write at 0x%lx failed (0x%lx)\n", (unsigned long)offset,
                  (unsigned long)ret);
    report(s_target, 0, FW_OTA_ERROR, FW_OTA_ERR_WRITE);
    return false;
  }
  return true;
}

// ----------------------------------------------------------------- check
//
// bootloader_verifyImage() hashes the whole image in one call, about 2 s for
// a 470 KB image, against an AppMain queue of a few events. The SDK's
// init/continue pair is the same loop split at its natural seam; the check
// runs it CHECK_SLICE_MS at a time and hands AppMain back between slices, with
// the CRC before it sliced the same way. Each slice reaches the next through a
// one-shot timer rather than a direct re-post: a post fails when the queue is
// full, and a check that silently stopped would refuse every begin until the
// next reboot. The timer retries a refused post on the next tick.

typedef enum {
  CHECK_IDLE,
  CHECK_CRC,
  CHECK_PRODUCT,
  CHECK_VERIFY_INIT,
  CHECK_VERIFY,
#if defined(NODESCALE_SECURE_BUILD)
  CHECK_SIGNATURE,
#endif
  CHECK_EXPAND_INIT,
  CHECK_EXPAND,
} check_phase_t;

/* A bundle in transit expands this much of its bundle per call, inside the
 * slice's time. */
#define EXPAND_STEP_BYTES 1024u

/* The bundle the last transit file expanded into, for its staged record, and
 * the transit file's end while it expands, which the slot still holds. */
static struct {
  uint32_t crc;
  uint32_t size;
  uint32_t transit_end;
  const char *why;
} s_expand;

const char *fw_slot_expand_why(void)
{
  return s_expand.why != NULL ? s_expand.why : "";
}

static struct {
  check_phase_t phase;
  fw_image_target_t target;
  float version;
  uint32_t size;
  uint32_t expect_crc;
  uint32_t offset;
  uint32_t crc;
  uint32_t from;        /* a bundle expanded from a transit file: that file's size */
  fw_slot_check_done_fn done;
  uint32_t slices;
  uint32_t longest_ms;
} s_check;

// The parser context bootloader_verifyImage() would keep on its stack, here
// because it outlives each slice. Word-aligned, as init requires.
static uint32_t s_verify_ctx[(BOOTLOADER_STORAGE_VERIFICATION_CONTEXT_SIZE + 3u) / 4u];
static uint8_t s_check_buf[CHECK_READ_LEN] __attribute__((aligned(4)));
static osTimerId_t s_check_timer;

#if defined(NODESCALE_SECURE_BUILD)
// A secure build checks a coprocessor image's GBL signature here, before any
// DFU starts: the coprocessor's bootloader would catch a bad one only after it
// had overwritten the coprocessor. The key is the one the build itself was signed
// with (secure_build.sh writes it with sign.py pubkey).
#include "nodescale_signing_key.h"
static const uint8_t s_signing_key[CRYPTO_P256_KEY_LEN] = NODESCALE_SIGNING_KEY_XY;
static gbl_verify_t s_gbl;

static bool gbl_read(void *ctx, uint32_t offset, uint8_t *buf, uint32_t len)
{
  (void)ctx;
  return fw_slot_read_at(offset, buf, len);
}
#endif

static void check_step(void *arg);

static void check_timer_cb(void *arg)
{
  (void)arg;
  if (!post_event_handler(check_step, NULL)) {
    (void)osTimerStart(s_check_timer, 1);
  }
}

static void check_schedule(void)
{
  if (osTimerStart(s_check_timer, 1) != osOK) {
    (void)post_event_handler(check_step, NULL);
  }
}

static uint32_t le32(const uint8_t *p)
{
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

// Whether the GBL in the slot is built for this board's chip @p target: its
// application tag's product ID is the one this board's images carry.
static bool product_matches(fw_image_target_t target)
{
  const uint8_t *want = fw_target_is(target, FW_APPLY_FED) ? s_fed_product_id : s_self_product_id;
  uint8_t head[GBL_HEAD_LEN];
  if (s_check.size < sizeof head || !fw_slot_read_at(0, head, sizeof head) || le32(head) != GBL_TAG_HEADER) {
    return false;
  }
  // tag id, length, then the value: the header's, then the application's,
  // an ApplicationData_t.
  uint32_t at = 8u + le32(head + 4);
  if (at + 8u + sizeof(ApplicationData_t) > sizeof head || le32(head + at) != GBL_TAG_APPLICATION) {
    return false;
  }
  const uint8_t *product_id = head + at + 8u + offsetof(ApplicationData_t, productId);
  return memcmp(product_id, want, sizeof(((ApplicationData_t *)0)->productId)) == 0;
}

static void check_finish(fw_slot_check_result_t result, int32_t ret)
{
  fw_slot_check_done_fn done = s_check.done;
  const char *what = target_name(s_check.target);

  switch (result) {
    case FW_SLOT_CHECK_ARMED:
      if (s_check.target == FW_IMAGE_APP && s_check.from != 0) {
        app_log_info("Bundle staged in the slot (%lu B, expanded from %lu B in %lu slices, longest %lu ms)\n",
                     (unsigned long)s_check.size, (unsigned long)s_check.from, (unsigned long)s_check.slices,
                     (unsigned long)s_check.longest_ms);
        break;
      }
      if (s_check.target == FW_IMAGE_APP) {
        app_log_info("Bundle staged in the slot (%lu B)\n", (unsigned long)s_check.size);
        break;
      }
      if (s_check.target == FW_IMAGE_DATA) {
        app_log_info("Data file in the slot (%lu B)\n", (unsigned long)s_check.size);
        break;
      }
      if (fw_target_is(s_check.target, FW_APPLY_FED)) {
        // Staged, not armed: no commit applies it. ARMED on its state means
        // staged for the enrolled version (fw_slot_report_staged).
        if (fw_version_eq(fabsf(*props_of(s_check.target).goal), s_check.version)) {
          report(s_check.target, 100, FW_OTA_ARMED, FW_OTA_ERR_NONE);
        }
        app_log_info("%s image v%.1f staged in the slot (%lu slices, longest %lu ms)\n", what,
                     (double)s_check.version, (unsigned long)s_check.slices, (unsigned long)s_check.longest_ms);
        break;
      }
      s_armed_version = s_check.version;
      set_armed_prop(s_check.version);
      report(s_check.target, 100, FW_OTA_ARMED, FW_OTA_ERR_NONE);
      app_log_info("%s image v%.1f armed, holding for commit (%lu slices, longest %lu ms)\n", what,
                   (double)s_check.version, (unsigned long)s_check.slices, (unsigned long)s_check.longest_ms);
      break;
    case FW_SLOT_CHECK_CRC_MISMATCH:
      core_log(APP_LOG_LEVEL_WARNING, "%s image CRC 0x%08lX, not 0x%08lX\n", what,
                    (unsigned long)s_check.crc, (unsigned long)s_check.expect_crc);
      break;
    case FW_SLOT_CHECK_VERIFY_FAILED:
      if (s_check.target == FW_IMAGE_APP_Z) {
        core_log(APP_LOG_LEVEL_WARNING, "The bundle in transit (%lu B) did not expand: %s\n",
                 (unsigned long)s_check.size, fw_slot_expand_why());
        break;
      }
      core_log(APP_LOG_LEVEL_ERROR, "ERROR: %s image v%.1f rejected (%s, 0x%lx)\n", what,
                    (double)s_check.version, ret == 0 ? "built for another board" : "bootloader verify",
                    (unsigned long)ret);
      if (fw_target_is(s_check.target, FW_APPLY_SELF)) {
        set_armed_prop(0.0f);
      }
      report(s_check.target, 0, FW_OTA_ERROR, FW_OTA_ERR_VERIFY);
      break;
  }
  s_stats.slices = s_check.slices;
  s_stats.longest_ms = s_check.longest_ms;
#if !defined(FW_SLOT_RAW_BASE)
  bundle_z_end();
#endif
  s_expand.transit_end = 0;
  s_check.phase = CHECK_IDLE;
  s_check_pending = false;
  if (done != NULL) {
    done(result);
  }
}

// AppMain. One slice: the CRC, the product ID, then (the core's own image) the bootloader's
// verify, until the slice's time is spent.
static void check_step(void *arg)
{
  (void)arg;
  uint64_t start = sl_sleeptimer_get_tick_count64();
  uint32_t budget = sl_sleeptimer_ms_to_tick(CHECK_SLICE_MS);
  int32_t ret;

  s_check.slices++;
  do {
    switch (s_check.phase) {
      case CHECK_IDLE:
        return;

      case CHECK_CRC:
        if (s_check.offset >= s_check.size) {
          if (s_check.crc != s_check.expect_crc) {
            check_finish(FW_SLOT_CHECK_CRC_MISMATCH, 0);
            return;
          }
          s_check.phase = s_check.target == FW_IMAGE_APP_Z ? CHECK_EXPAND_INIT : CHECK_PRODUCT;
          break;
        }
        {
          uint32_t n = s_check.size - s_check.offset;
          if (n > sizeof s_check_buf) {
            n = sizeof s_check_buf;
          }
          if (!fw_slot_read_at(s_check.offset, s_check_buf, n)) {
            s_check.crc = ~s_check.expect_crc;   // an unreadable slot does not hold the image
            check_finish(FW_SLOT_CHECK_CRC_MISMATCH, 0);
            return;
          }
          s_check.crc = crc32_update(s_check.crc, s_check_buf, n);
          s_check.offset += n;
        }
        break;

      case CHECK_PRODUCT:
        // A bundle is no GBL: its own check (bundle_mgr.c) follows; a data
        // file's is the application's that asked for it.
        if (s_check.target == FW_IMAGE_APP || s_check.target == FW_IMAGE_DATA) {
          check_finish(FW_SLOT_CHECK_ARMED, BOOTLOADER_OK);
          return;
        }
        if (!product_matches(s_check.target)) {
          s_stats.product_refused++;
          check_finish(FW_SLOT_CHECK_VERIFY_FAILED, 0);
          return;
        }
        // The main SoC's bootloader cannot vouch for another chip's GBL; the
        // coprocessor's bootloader checks its own at the end of the DFU.
        // With no bootloader slot (a coprocessor dev kit) the CRC and the
        // product are all there is.
#if defined(FW_SLOT_RAW_BASE)
        if (true) {
#else
        if (fw_target_is(s_check.target, FW_APPLY_FED)) {
#endif
#if defined(NODESCALE_SECURE_BUILD)
          if (fw_target_is(s_check.target, FW_APPLY_FED)) {
            gbl_verify_init(&s_gbl, s_check.size, s_signing_key, gbl_read, NULL);
            s_check.phase = CHECK_SIGNATURE;
            break;
          }
#endif
          check_finish(FW_SLOT_CHECK_ARMED, BOOTLOADER_OK);
          return;
        }
        s_check.phase = CHECK_VERIFY_INIT;
        break;

#if defined(NODESCALE_SECURE_BUILD)
      case CHECK_SIGNATURE: {
        // One bounded step: one slot read of at most CHECK_READ_LEN bytes, or the ECDSA verify.
        gbl_verify_result_t r = gbl_verify_step(&s_gbl, s_check_buf);
        if (r == GBL_VERIFY_CONTINUE) {
          break;
        }
        if (r == GBL_VERIFY_OK) {
          check_finish(FW_SLOT_CHECK_ARMED, BOOTLOADER_OK);
        } else {
          core_log(APP_LOG_LEVEL_ERROR, "ERROR: coprocessor image refused before its DFU: %s (%s)\n",
                   gbl_verify_result_name(r), s_gbl.reason);
          check_finish(FW_SLOT_CHECK_VERIFY_FAILED, (int32_t)r);
        }
        return;
      }
#endif

      case CHECK_VERIFY_INIT:
        ret = bootloader_initVerifyImage(SLOT_ID, s_verify_ctx, sizeof s_verify_ctx);
        if (ret != BOOTLOADER_OK) {
          check_finish(FW_SLOT_CHECK_VERIFY_FAILED, ret);
          return;
        }
        s_check.phase = CHECK_VERIFY;
        break;

#if !defined(FW_SLOT_RAW_BASE)
      case CHECK_EXPAND_INIT:
        // The transit file passed its CRC: expand it into the slot's start,
        // below it, as the bundle, then check that like any bundle.
        {
          const uint8_t *src = fw_slot_mapped();
          bundle_z_t z;
          // A delta's base: the application's image, read in place.
          uint32_t image_addr = 0;
          uint32_t image_len = app_area_segment(0, &image_addr);
          s_expand.why = NULL;
          if (src == NULL || !bundle_z_parse(src + s_write_base, s_check.size, &z)) {
            s_expand.why = "not a bundle in transit this core expands";
          } else if (z.size > s_write_base) {
            s_expand.why = "no room for the bundle below it";
          } else if (!bundle_z_begin(src + s_write_base, s_check.size, &z, fw_slot_write_at,
                                     image_len != 0 ? (const uint8_t *)(uintptr_t)image_addr : NULL, image_len)) {
            s_expand.why = bundle_z_why();
          }
          if (s_expand.why != NULL) {
            check_finish(FW_SLOT_CHECK_VERIFY_FAILED, 0);
            return;
          }
          s_expand.crc = z.crc;
          s_expand.size = z.size;
          s_expand.transit_end = s_write_base + s_check.size;
          s_target = FW_IMAGE_APP;
          s_write_base = 0;
          s_image_size = z.size;
          s_check.phase = CHECK_EXPAND;
        }
        break;

      case CHECK_EXPAND:
        switch (bundle_z_step(EXPAND_STEP_BYTES)) {
          case BUNDLE_Z_MORE:
            break;
          case BUNDLE_Z_DONE:
            // Read back what was written, as any image is checked.
            app_area_low((s_expand.size + FLASH_PAGE_SIZE - 1u) / FLASH_PAGE_SIZE);
            s_expand.transit_end = 0;
            s_check.from = s_check.size;
            s_check.target = FW_IMAGE_APP;
            s_check.size = s_expand.size;
            s_check.expect_crc = s_expand.crc;
            s_check.offset = 0;
            s_check.crc = 0;
            s_check.phase = CHECK_CRC;
            break;
          case BUNDLE_Z_FAILED:
            s_expand.why = bundle_z_why();
            s_check.target = FW_IMAGE_APP_Z;
            check_finish(FW_SLOT_CHECK_VERIFY_FAILED, 0);
            return;
        }
        break;
#else
      case CHECK_EXPAND_INIT:
      case CHECK_EXPAND:
        check_finish(FW_SLOT_CHECK_VERIFY_FAILED, 0);
        return;
#endif

      case CHECK_VERIFY:
        ret = bootloader_continueVerifyImage(s_verify_ctx, NULL);
        if (ret == BOOTLOADER_ERROR_PARSE_SUCCESS) {
          check_finish(FW_SLOT_CHECK_ARMED, BOOTLOADER_OK);
          return;
        }
        if (ret != BOOTLOADER_ERROR_PARSE_CONTINUE) {
          check_finish(FW_SLOT_CHECK_VERIFY_FAILED, ret);
          return;
        }
        break;
    }
  } while (sl_sleeptimer_get_tick_count64() - start < budget);

  uint32_t ms = sl_sleeptimer_tick_to_ms((uint32_t)(sl_sleeptimer_get_tick_count64() - start));
  if (ms > s_check.longest_ms) {
    s_check.longest_ms = ms;
  }
  check_schedule();
}

bool fw_slot_check_pending(void)
{
  return s_check_pending;
}

bool fw_slot_check_start(fw_image_target_t target, float version, uint32_t size, uint32_t expect_crc,
                         fw_slot_check_done_fn done)
{
  if (s_check_pending || s_leased || size == 0) {
    return false;
  }
  if (s_check_timer == NULL) {
    s_check_timer = osTimerNew(check_timer_cb, osTimerOnce, NULL, NULL);
    if (s_check_timer == NULL) {
      core_log(APP_LOG_LEVEL_ERROR, "ERROR: the slot check's timer is unavailable\n");
      return false;
    }
  }
  s_check_pending = true;
  // Nothing is armed until the check passes: a commit that lands mid-check
  // finds no armed version and is refused.
  s_armed_version = 0.0f;
  memset(&s_check, 0, sizeof s_check);
  s_check.target = target;
  s_check.version = version;
  s_check.size = size;
  s_check.expect_crc = expect_crc;
  s_check.done = done;
  s_check.phase = CHECK_CRC;
  s_stats.checks++;
#if !defined(FW_SLOT_RAW_BASE)
  bootloader_init();
#endif
  app_log_info("Checking the %s image v%.1f in the slot\n", target_name(target), (double)version);
  check_schedule();
  return true;
}

// ---------------------------------------------------------- staged record

void fw_slot_stage_record(fw_image_target_t target, float version, uint32_t image_id, uint32_t size)
{
  staged_nv_t rec = { .target = (uint8_t)target, .version = version, .image_id = image_id, .size = size };
  if (target == FW_IMAGE_APP_Z) {
    // What is staged is the bundle it expanded into; the transit file is
    // remembered so a campaign of it finds it staged (fw_slot_holds_staged()).
    rec = (staged_nv_t){ .target = FW_IMAGE_APP, .version = version, .image_id = s_expand.crc,
                         .size = s_expand.size, .src_id = image_id };
  }
  // Without a transit file the record keeps its older 16 bytes, so an older
  // core installed from it still reads it (its commit's reset reason).
  Ecode_t ec = nvm3_writeData(nvm3_defaultHandle, NV_KEY_FW_STAGED_IMAGE, &rec,
                              rec.src_id != 0 ? sizeof rec : STAGED_NV_V1_LEN);
  if (ec != ECODE_NVM3_OK) {
    // Held for this boot; it just will not survive one.
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: the staged record did not write (0x%08lX)\n", (unsigned long)ec);
  }
  s_staged = rec;
}

bool fw_slot_holds_staged(fw_image_target_t target, float version, uint32_t image_id)
{
  if (target == FW_IMAGE_APP_Z) {
    // The bundle a transit file expanded into.
    return s_staged.image_id != 0 && s_staged.src_id == image_id && s_staged.target == FW_IMAGE_APP &&
           fw_version_eq(s_staged.version, version);
  }
  return s_staged.image_id != 0 && s_staged.image_id == image_id && s_staged.target == target &&
         fw_version_eq(s_staged.version, version);
}

bool fw_slot_any_staged(void)
{
  uint32_t type;
  size_t len;
  return s_staged.image_id != 0 || s_armed_version > 0.0f || s_committing ||
         nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_FW_STAGED_IMAGE, &type, &len) == ECODE_NVM3_OK;
}

uint32_t fw_slot_staged_image_id(void)
{
  return s_staged.image_id;
}

fw_image_target_t fw_slot_staged_target(void)
{
  return (fw_image_target_t)s_staged.target;
}

float fw_slot_staged_version(void)
{
  return s_staged.image_id != 0 ? s_staged.version : 0.0f;
}

float fw_slot_coproc_staged_version(void)
{
  return (s_staged.image_id != 0 && fw_target_is(s_staged.target, FW_APPLY_FED)) ? s_staged.version : 0.0f;
}

uint32_t fw_slot_coproc_staged_size(void)
{
  return fw_slot_coproc_staged_version() > 0.0f ? s_staged.size : 0;
}

uint32_t fw_slot_app_staged_size(void)
{
  return (s_staged.image_id != 0 && s_staged.target == FW_IMAGE_APP) ? s_staged.size : 0;
}

const uint8_t *fw_slot_mapped(void)
{
  if (s_base == 0) {
    (void)fw_slot_size();
  }
  return s_base != 0 ? (const uint8_t *)(uintptr_t)s_base : NULL;
}

void fw_slot_report_staged(fw_image_target_t target, float enrolled_version)
{
  if (!fw_target_is(target, FW_APPLY_FED)) {
    return;
  }
  fw_target_props_t p = props_of(target);
  float staged = (s_staged.image_id != 0 && s_staged.target == target) ? s_staged.version : 0.0f;
  if (fw_version_eq(staged, enrolled_version)) {
    report(target, 100, FW_OTA_ARMED, FW_OTA_ERR_NONE);
  } else if (*p.sta == FW_OTA_ARMED) {
    *p.pct = 0;
    *p.sta = FW_OTA_IDLE;
  }
}

void fw_slot_retire_coproc_if_running(float coproc_cur, float coproc_goal)
{
  float staged = fw_slot_coproc_staged_version();
  if (staged > 0.0f && coproc_goal >= 0.0f && fw_version_eq(staged, coproc_cur) && !s_leased) {
    app_log_info("The staged coprocessor image v%.1f is running; record cleared\n", (double)staged);
    fw_slot_forget_staged();
  }
}

bool fw_slot_lease(bool leased)
{
  if (leased && s_check_pending) {
    return false;
  }
  s_leased = leased;
  return true;
}

// The record a boot restore is checking.
static staged_nv_t s_restore;

static void restore_done(fw_slot_check_result_t result)
{
  if (result != FW_SLOT_CHECK_ARMED) {
    if (result == FW_SLOT_CHECK_CRC_MISMATCH) {
      core_log(APP_LOG_LEVEL_WARNING, "The staged record v%.1f does not match the slot; cleared\n",
                    (double)s_restore.version);
    }
    fw_slot_forget_staged();
    return;
  }
  s_staged = s_restore;
  app_log_info("Staged %s image v%.1f restored from its record\n", target_name((fw_image_target_t)s_restore.target),
               (double)s_restore.version);
}

void fw_slot_restore_staged(void)
{
  staged_nv_t rec;
  uint32_t type;
  size_t len;
  if (nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_FW_STAGED_IMAGE, &type, &len) != ECODE_NVM3_OK) {
    return;
  }
  if (!read_record(&rec) ||
      (fw_target_find((fw_image_target_t)rec.target) == NULL && rec.target != FW_IMAGE_APP)) {
    fw_slot_forget_staged();
    return;
  }
  // A fed chip's version is not known this early (the link's hello), so its
  // record, once applied, is retired later.
  if (fw_target_is((fw_image_target_t)rec.target, FW_APPLY_SELF) && fw_version_eq(rec.version, self_cur())) {
    app_log_info("The staged image v%.1f is running; record cleared\n", (double)rec.version);
    fw_slot_forget_staged();
    return;
  }
  if (rec.size == 0 || rec.size > fw_slot_size()) {
    fw_slot_forget_staged();
    return;
  }
  // Trust the record only while the slot still holds the bytes it describes.
  s_restore = rec;
  s_image_size = rec.size;
  s_write_base = 0;
  if (!fw_slot_check_start((fw_image_target_t)rec.target, rec.version, rec.size, rec.image_id, restore_done)) {
    core_log(APP_LOG_LEVEL_WARNING, "The staged record v%.1f was not re-checked: the slot is busy\n",
                  (double)rec.version);
  }
}

// ---------------------------------------------------------------- commit

void fw_slot_claim_commit_reset(void)
{
  staged_nv_t rec;
  char reason[40];
  if (!read_record(&rec) || !fw_target_is((fw_image_target_t)rec.target, FW_APPLY_SELF) ||
      !fw_version_eq(rec.version, self_cur())) {
    return;
  }
  (void)snprintf(reason, sizeof reason, "OTA: commit %s v%.1f", self_name(), (double)rec.version);
  if (reset_claim_reason(reason)) {
    char cause[96];
    reset_cause_str(cause, sizeof cause);
    app_log_info("Reset cause: %s; the bootloader installed the staged image\n", cause);
  }
}

static void commit_reboot(void *arg)
{
  (void)arg;
#if !defined(FW_SLOT_RAW_BASE)
  reset_prepare("OTA commit");   // the bootloader's install resets without reset_reboot()
  bootloader_rebootAndInstall();
#endif
}

// The reboot runs in AppMain after COMMIT_DELAY_MS, through a timer of its own
// that tries again a tick later whenever the queue refuses the post (each
// refusal counts once in the loop's queue-full statistic). Once a commit is
// under way nothing else ends it, so a reboot that is lost leaves the node
// committing, refusing every download, until some other reset. Where the timer
// cannot start, the reboot runs at once: without the wait from the commit, and
// in the timer's own task when a refused post cannot be tried again.
static osTimerId_t s_commit_timer;

static void commit_timer_cb(void *arg)
{
  (void)arg;
  if (!post_event_handler(commit_reboot, NULL) && osTimerStart(s_commit_timer, 1) != osOK) {
    commit_reboot(NULL);
  }
}

static void commit_reboot_later(void)
{
  if (s_commit_timer == NULL) {
    s_commit_timer = osTimerNew(commit_timer_cb, osTimerOnce, NULL, NULL);
  }
  if (s_commit_timer == NULL ||
      osTimerStart(s_commit_timer, COMMIT_DELAY_MS * osKernelGetTickFreq() / 1000u) != osOK) {
    commit_reboot(NULL);
  }
}

static void commit(void *arg)
{
  (void)arg;
#if defined(FW_SLOT_RAW_BASE)
  int32_t ret = -1;   // nothing installs from a raw region
#else
  int32_t ret = bootloader_setImageToBootload(SLOT_ID);
#endif
  if (ret != BOOTLOADER_OK) {
    s_committing = false;
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: the armed image could not be set to bootload (0x%lx)\n",
                  (unsigned long)ret);
    report_self(0, FW_OTA_ERROR, FW_OTA_ERR_VERIFY);
    return;
  }
  float armed = *self_props().arm;
  fw_trial_port_committing(armed);
  // The one reboot path that names its cause (runtime/reset.h). The
  // bootloader's install overwrites the marker in RAM, so the next boot claims
  // the same reason from the staged record (fw_slot_claim_commit_reset), and
  // deletes the record once the new version is seen running.
  char reason[40];
  (void)snprintf(reason, sizeof reason, "OTA: commit %s v%.1f", self_name(), (double)armed);
  (void)reset_mark_software(reason);
  app_log_info("Rebooting to install the %s image v%.1f\n", self_name(), (double)armed);
  commit_reboot_later();
}

bool fw_slot_commit_if_armed(float version)
{
  if (s_armed_version <= 0.0f || !fw_version_eq(version, s_armed_version) || s_check_pending) {
    return false;
  }
  app_log_info("%s commit v%.1f accepted\n", self_name(), (double)version);
  // Dropped so later ticks do not post the commit again before the reboot.
  // The arm property keeps reporting the image: it is still in the slot.
  s_armed_version = 0.0f;
  s_committing = true;
  *self_props().sta = FW_OTA_COMMITTING;
  if (!post_event_handler(commit, NULL)) {
    s_committing = false;
    return false;
  }
  return true;
}

float fw_slot_armed_version(void)
{
  return s_armed_version;
}

void fw_slot_disarm_for(float goal)
{
  // A negative goal enrolls the node in a multicast campaign for |goal|.
  goal = fabsf(goal);
  if (goal == 0.0f || s_armed_version <= 0.0f || fw_version_eq(goal, s_armed_version) || s_committing) {
    return;
  }
  app_log_info("%s image v%.1f disarmed: the goal changed\n", self_name(), (double)s_armed_version);
  s_armed_version = 0.0f;
  set_armed_prop(0.0f);
  fw_slot_forget_staged();
}

uint32_t fw_slot_low_pages(void)
{
  // s_image_size is the size of what the slot holds (begin, or a boot restore,
  // sets it), from s_write_base: a bundle in transit lies above the slot's
  // start, and while it expands the slot holds it and the bundle beneath.
  bool holds = s_staged.image_id != 0 || s_check_pending || s_leased || s_armed_version > 0.0f || s_committing;
  uint32_t end = s_write_base + s_image_size;
  if (s_expand.transit_end > end) {
    end = s_expand.transit_end;
  }
  return holds ? (end + FLASH_PAGE_SIZE - 1u) / FLASH_PAGE_SIZE : 0u;
}

void fw_slot_get_stats(fw_slot_stats_t *out)
{
  *out = s_stats;
}
