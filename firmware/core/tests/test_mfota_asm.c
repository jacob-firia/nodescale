// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The multicast assembler (ota/mfota_asm.c) carrying a signed GBL: from
// fragments sent shuffled and twice over, and from fragments lost and repaired
// by parity, it assembles the image byte for byte, and the image still passes
// the secure build's GBL check (ota/gbl_verify.c). A fragment changed in
// flight fails the CRC; an image changed and re-labelled with its new CRC
// passes the CRC and fails the signature.
//
// The slot owner (fw_slot.h) is a RAM slot here whose check runs the CRC and,
// as a secure main SoC does for a coprocessor image, the GBL check, when the test says,
// as the real one runs later in slices.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "features.h"
#include "fw_slot_owner.h"
#include "gbl_make.h"
#include "ota/crc32.h"
#include "ota/fw_slot.h"
#include "ota/fw_target.h"
#include "ota/gbl_verify.h"
#include "ota/mfota_asm.h"

#define FAIL(...)                                                                                                  \
  do {                                                                                                             \
    printf("test_mfota_asm: " __VA_ARGS__);                                                                        \
    printf("\n");                                                                                                  \
    exit(1);                                                                                                       \
  } while (0)

#define SLOT_SIZE (256u * 1024u)
#define VERSION   1.2f
#define FRAG      640u
#define STRIDE    4u

uint64_t core_uptime_ms(void) { return 1000; }   // the log ring's clock

// ---------------------------------------------------------------- the slot owner

static uint8_t s_slot[SLOT_SIZE];
static uint32_t s_gen;
static struct {
  bool pending;
  fw_image_target_t target;
  uint32_t size, crc;
  fw_slot_check_done_fn done;
} s_check;
static struct {
  bool held;
  fw_image_target_t target;
  float version;
  uint32_t image_id;
} s_staged;
static uint8_t s_key[CRYPTO_P256_KEY_LEN];
static gbl_verify_result_t s_last_verify;

bool fw_slot_begin(fw_image_target_t target, uint32_t image_size)
{
  (void)target;
  if (s_check.pending || image_size > SLOT_SIZE - 4) {
    return false;
  }
  memset(s_slot, 0xFF, sizeof s_slot);
  s_staged.held = false;
  s_gen++;
  return true;
}

uint32_t fw_slot_generation(void) { return s_gen; }

bool fw_slot_write_at(uint32_t offset, const uint8_t *buf, size_t len)
{
  if (offset > SLOT_SIZE || len > SLOT_SIZE - offset) {
    return false;
  }
  memcpy(s_slot + offset, buf, len);
  return true;
}

bool fw_slot_read_at(uint32_t offset, uint8_t *buf, size_t len)
{
  if (offset > SLOT_SIZE || len > SLOT_SIZE - offset) {
    return false;
  }
  memcpy(buf, s_slot + offset, len);
  return true;
}

bool fw_slot_check_pending(void) { return s_check.pending; }

bool fw_slot_check_start(fw_image_target_t target, float version, uint32_t size, uint32_t expect_crc,
                         fw_slot_check_done_fn done)
{
  (void)version;
  if (s_check.pending) {
    return false;
  }
  s_check.pending = true;
  s_check.target = target;
  s_check.size = size;
  s_check.crc = expect_crc;
  s_check.done = done;
  return true;
}

void fw_slot_stage_record(fw_image_target_t target, float version, uint32_t image_id, uint32_t size)
{
  (void)size;
  s_staged.held = true;
  s_staged.target = target;
  s_staged.version = version;
  s_staged.image_id = image_id;
}

bool fw_slot_holds_staged(fw_image_target_t target, float version, uint32_t image_id)
{
  return s_staged.held && s_staged.target == target && fw_version_eq(s_staged.version, version) &&
         s_staged.image_id == image_id;
}

static bool read_slot(void *ctx, uint32_t offset, uint8_t *buf, uint32_t len)
{
  (void)ctx;
  return fw_slot_read_at(offset, buf, len);
}

// The check a secure main SoC runs on a whole coprocessor image: the CRC, then the GBL's.
static void run_check(void)
{
  if (!s_check.pending) {
    return;
  }
  s_check.pending = false;
  fw_slot_check_result_t result = FW_SLOT_CHECK_ARMED;
  if (crc32_update(0, s_slot, s_check.size) != s_check.crc) {
    result = FW_SLOT_CHECK_CRC_MISMATCH;
  } else {
    gbl_verify_t v;
    uint8_t buf[GBL_VERIFY_STEP_LEN];
    gbl_verify_init(&v, s_check.size, s_key, read_slot, NULL);
    while ((s_last_verify = gbl_verify_step(&v, buf)) == GBL_VERIFY_CONTINUE) {
    }
    if (s_last_verify != GBL_VERIFY_OK) {
      result = FW_SLOT_CHECK_VERIFY_FAILED;
    }
  }
  s_check.done(result);
}

// ---------------------------------------------------------------- the sender

static void put_be(uint8_t *p, uint32_t v, int n)
{
  for (int i = n - 1; i >= 0; i--, v >>= 8) {
    p[i] = (uint8_t)v;
  }
}

// One datagram: the header (mfota_asm.h), then the payload.
// Enrolled for the coprocessor image at VERSION, not the main SoC's:
// the reference table's order (fw_targets.c).
static const float ENROLLED[FW_TARGET_MAX] = { 0.0f, VERSION };

static size_t datagram(uint8_t *out, uint8_t kind, const gbl_blob_t *img, uint32_t image_id, uint16_t index,
                       const uint8_t *payload, size_t len)
{
  float version = VERSION;
  uint32_t vbits;
  memcpy(&vbits, &version, sizeof vbits);
  out[0] = 'F';
  out[1] = (uint8_t)((MFOTA_PROTO << 4) | kind);
  out[2] = FW_IMAGE_COPROC;
  put_be(out + 3, vbits, 4);
  put_be(out + 7, image_id, 4);
  put_be(out + 11, img->size, 4);
  put_be(out + 15, FRAG, 2);
  put_be(out + 17, index, 2);
  put_be(out + 19, STRIDE, 2);
  memcpy(out + MFOTA_HDR_LEN, payload, len);
  return MFOTA_HDR_LEN + len;
}

static uint32_t frags_of(const gbl_blob_t *img) { return (img->size + FRAG - 1) / FRAG; }

static void send_data(const gbl_blob_t *img, uint32_t image_id, uint32_t i)
{
  static uint8_t pkt[MFOTA_HDR_LEN + FRAG];
  uint32_t off = i * FRAG;
  uint32_t len = img->size - off < FRAG ? img->size - off : FRAG;
  size_t n = datagram(pkt, MFOTA_KIND_DATA, img, image_id, (uint16_t)i, img->data + off, len);
  mfota_asm_datagram(pkt, n, ENROLLED, 0);
  run_check();
}

static void send_parity(const gbl_blob_t *img, uint32_t image_id, uint32_t group)
{
  static uint8_t pkt[MFOTA_HDR_LEN + FRAG];
  uint8_t xor[FRAG] = {0};
  for (uint32_t i = group; i < frags_of(img); i += STRIDE) {
    uint32_t off = i * FRAG;
    uint32_t len = img->size - off < FRAG ? img->size - off : FRAG;
    for (uint32_t b = 0; b < len; b++) {
      xor[b] ^= img->data[off + b];
    }
  }
  size_t n = datagram(pkt, MFOTA_KIND_XOR, img, image_id, (uint16_t)group, xor, FRAG);
  mfota_asm_datagram(pkt, n, ENROLLED, 0);
  run_check();
}

static uint32_t s_rng = 12345;
static uint32_t rnd(void)
{
  s_rng = s_rng * 1103515245u + 12345u;
  return s_rng >> 8;
}

static void reset(void)
{
  mfota_asm_reset();
  memset(&s_staged, 0, sizeof s_staged);
  memset(&s_check, 0, sizeof s_check);
  s_last_verify = GBL_VERIFY_CONTINUE;
}

static void expect_staged(const char *what, const gbl_blob_t *img, uint32_t image_id)
{
  if (!fw_slot_holds_staged(FW_IMAGE_COPROC, VERSION, image_id)) {
    FAIL("%s: not staged (verify %s)", what, gbl_verify_result_name(s_last_verify));
  }
  if (memcmp(s_slot, img->data, img->size) != 0) {
    FAIL("%s: the slot does not hold the image", what);
  }
  if (s_last_verify != GBL_VERIFY_OK) {
    FAIL("%s: the assembled image's GBL check said %s", what, gbl_verify_result_name(s_last_verify));
  }
}

// ---------------------------------------------------------------- the tests

static void test_shuffled_and_duplicated(const gbl_blob_t *img, uint32_t id)
{
  reset();
  uint32_t k = frags_of(img);
  uint32_t order[2 * 1024];
  for (uint32_t i = 0; i < 2 * k; i++) {
    order[i] = i % k;
  }
  for (uint32_t i = 2 * k - 1; i > 0; i--) {
    uint32_t j = rnd() % (i + 1), t = order[i];
    order[i] = order[j], order[j] = t;
  }
  uint32_t dup_before = mfota_asm_get_stats()->data_dup;
  for (uint32_t i = 0; i < 2 * k; i++) {
    send_data(img, id, order[i]);
  }
  expect_staged("shuffled and duplicated", img, id);
  if (mfota_asm_get_stats()->data_dup == dup_before) {
    FAIL("no duplicate was seen as one");
  }
  printf("  ok: %u fragments shuffled and each sent twice assemble a GBL that verifies\n", (unsigned)k);
}

static void test_repaired(const gbl_blob_t *img, uint32_t id)
{
  reset();
  uint32_t k = frags_of(img);
  uint32_t repaired_before = mfota_asm_get_stats()->parity_repaired;
  // Lose one fragment of every parity group, the last fragment (the short one) among them.
  for (uint32_t i = 0; i < k; i++) {
    // Fragments 4..7 (one from each group), and the last, which shares a group with one of them
    // unless its group is spared: drop 4..7 except that group's member.
    uint32_t last_group = (k - 1) % STRIDE;
    bool lost = (i / STRIDE == 1 && i % STRIDE != last_group) || i == k - 1;
    if (!lost) {
      send_data(img, id, i);
    }
  }
  for (uint32_t g = 0; g < STRIDE; g++) {
    send_parity(img, id, g);
  }
  expect_staged("repaired by parity", img, id);
  uint32_t repaired = mfota_asm_get_stats()->parity_repaired - repaired_before;
  if (repaired < STRIDE - 1) {
    FAIL("parity repaired %u fragments", (unsigned)repaired);
  }
  printf("  ok: %u lost fragments repaired by parity, and the GBL verifies\n", (unsigned)repaired);
}

static void test_changed_in_flight(const gbl_blob_t *img, uint32_t id)
{
  reset();
  uint32_t k = frags_of(img);
  uint32_t crc_before = mfota_asm_get_stats()->crc_fail;
  gbl_blob_t bad = {malloc(img->size), img->size};
  memcpy(bad.data, img->data, img->size);
  bad.data[3 * FRAG + 17] ^= 0x40;
  for (uint32_t i = 0; i < k; i++) {
    send_data(&bad, id, i);   // still labelled with the true image's CRC
  }
  if (mfota_asm_get_stats()->crc_fail != crc_before + 1 || s_staged.held) {
    FAIL("a fragment changed in flight was not caught by the CRC");
  }

  // The GBL's end-tag CRC re-sealed and the image re-labelled with its new CRC, as someone
  // altering it would: every CRC passes, and only the signature refuses it.
  gbl_put32(bad.data + bad.size - 4, crc32_update(0, bad.data, bad.size - 4));
  reset();
  uint32_t verify_before = mfota_asm_get_stats()->verify_fail;
  uint32_t bad_id = crc32_update(0, bad.data, bad.size);
  for (uint32_t i = 0; i < k; i++) {
    send_data(&bad, bad_id, i);
  }
  if (mfota_asm_get_stats()->verify_fail != verify_before + 1 || s_staged.held ||
      s_last_verify != GBL_VERIFY_E_SIGNATURE) {
    FAIL("a changed image with a matching CRC was not refused by its signature (%s)",
         gbl_verify_result_name(s_last_verify));
  }
  free(bad.data);
  printf("  ok: a changed fragment fails the CRC; a changed image with its own CRC fails the signature\n");
}

int main(void)
{
  printf("mfota_asm:\n");
  EVP_PKEY *key = gbl_make_key();
  gbl_make_key_xy(key, s_key);
  // About 30 KB: 48 fragments of 640 bytes, the last one short.
  gbl_blob_t img = gbl_make(30000, key, 0);
  uint32_t id = crc32_update(0, img.data, img.size);
  if (img.size % FRAG == 0) {
    FAIL("the image should end in a short fragment");
  }
  test_shuffled_and_duplicated(&img, id);
  test_repaired(&img, id);
  test_changed_in_flight(&img, id);
  free(img.data);
  EVP_PKEY_free(key);
  return 0;
}
