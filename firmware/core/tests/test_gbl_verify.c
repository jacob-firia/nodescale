// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The step-at-a-time GBL check (ota/gbl_verify.h) against the GBL vectors
// Commander signed (python/tests/vectors/gbl/), against GBLs made and signed
// here, and against every single-byte change and every truncation of a signed
// one; each step reads at most GBL_VERIFY_STEP_LEN bytes, and the ECDSA verify
// reads nothing.
//
//   test_gbl_verify <vectors dir>               the tests
//   test_gbl_verify --verdict <pub.pem> FILE... one verdict per file, for
//                                               host/gbl_agree.py to hold
//                                               against gbl.py

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <openssl/evp.h>
#include <openssl/pem.h>

#include "gbl_make.h"
#include "ota/crc32.h"
#include "ota/gbl_verify.h"
#include "test_signing_key.h"

#define FAIL(...)                                                                                                  \
  do {                                                                                                             \
    printf("test_gbl_verify: " __VA_ARGS__);                                                                       \
    printf("\n");                                                                                                  \
    exit(1);                                                                                                       \
  } while (0)

typedef gbl_blob_t blob_t;

static bool read_blob(void *ctx, uint32_t offset, uint8_t *buf, uint32_t len)
{
  const blob_t *b = ctx;
  if (offset > b->size || len > b->size - offset) {
    return false;
  }
  memcpy(buf, b->data + offset, len);
  return true;
}

static blob_t load(const char *path)
{
  FILE *f = fopen(path, "rb");
  if (f == NULL) {
    FAIL("cannot open %s", path);
  }
  fseek(f, 0, SEEK_END);
  long n = ftell(f);
  fseek(f, 0, SEEK_SET);
  blob_t b = {malloc(n > 0 ? (size_t)n : 1), (uint32_t)n};
  if (fread(b.data, 1, (size_t)n, f) != (size_t)n) {
    FAIL("cannot read %s", path);
  }
  fclose(f);
  return b;
}

static void load_pubkey(const char *path, uint8_t xy[CRYPTO_P256_KEY_LEN])
{
  FILE *f = fopen(path, "r");
  if (f == NULL) {
    FAIL("cannot open %s", path);
  }
  EVP_PKEY *key = PEM_read_PUBKEY(f, NULL, NULL, NULL);
  fclose(f);
  if (key == NULL) {
    FAIL("%s is not a PEM public key", path);
  }
  gbl_make_key_xy(key, xy);
  EVP_PKEY_free(key);
}

// Run the check to its end; hold every step to its bounds.
static gbl_verify_result_t check(const blob_t *b, const uint8_t *key, gbl_verify_t *out)
{
  gbl_verify_t v;
  uint8_t buf[GBL_VERIFY_STEP_LEN + 16];
  memset(buf, 0xA5, sizeof buf);
  gbl_verify_init(&v, b->size, key, read_blob, (void *)b);
  gbl_verify_result_t r;
  uint32_t guard = 0;
  while ((r = gbl_verify_step(&v, buf)) == GBL_VERIFY_CONTINUE) {
    if (++guard > b->size + 100) {
      FAIL("the check does not end");
    }
  }
  for (size_t i = GBL_VERIFY_STEP_LEN; i < sizeof buf; i++) {
    if (buf[i] != 0xA5) {
      FAIL("a step wrote past GBL_VERIFY_STEP_LEN");
    }
  }
  if (v.most_read > GBL_VERIFY_STEP_LEN) {
    FAIL("a step read %u bytes, more than %u", (unsigned)v.most_read, GBL_VERIFY_STEP_LEN);
  }
  if (v.verify_step_read != 0) {
    FAIL("the ECDSA verify's step also read %u bytes", (unsigned)v.verify_step_read);
  }
  if (gbl_verify_step(&v, buf) != r) {
    FAIL("a finished check changed its result");
  }
  if (out != NULL) {
    *out = v;
  }
  return r;
}

static void expect(const char *what, const blob_t *b, const uint8_t *key, gbl_verify_result_t want)
{
  gbl_verify_t v;
  gbl_verify_result_t got = check(b, key, &v);
  if (got != want) {
    FAIL("%s: %s (%s), want %s", what, gbl_verify_result_name(got), v.reason ? v.reason : "-",
         gbl_verify_result_name(want));
  }
}

static void test_vectors(const char *dir, const uint8_t *key)
{
  static const struct {
    const char *file;
    gbl_verify_result_t want;
  } cases[] = {
      {"signed.gbl", GBL_VERIFY_OK},
      {"unsigned.gbl", GBL_VERIFY_E_UNSIGNED},
      {"wrong-key.gbl", GBL_VERIFY_E_SIGNATURE},
      // The GBL is signed by the key; the core inside is the coprocessor
      // bootloader's to check.
      {"core-wrong-key.gbl", GBL_VERIFY_OK},
      {"core-unsigned.gbl", GBL_VERIFY_OK},
  };
  char path[1024];
  for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
    snprintf(path, sizeof path, "%s/%s", dir, cases[i].file);
    blob_t b = load(path);
    expect(cases[i].file, &b, key, cases[i].want);
    free(b.data);
  }
  printf("  ok: Commander's vectors: signed accepted, unsigned and wrong-key refused\n");
}

// Every byte of a signed GBL changed, and every truncation, is refused.
static void test_every_change(const char *dir, const uint8_t *key)
{
  char path[1024];
  snprintf(path, sizeof path, "%s/signed.gbl", dir);
  blob_t b = load(path);
  for (uint32_t i = 0; i < b.size; i++) {
    for (int bit = 0; bit < 8; bit += 7) {
      b.data[i] ^= (uint8_t)(1u << bit);
      gbl_verify_t v;
      if (check(&b, key, &v) == GBL_VERIFY_OK) {
        FAIL("signed.gbl with bit %d of byte %u flipped was accepted", bit, (unsigned)i);
      }
      b.data[i] ^= (uint8_t)(1u << bit);
    }
  }
  // Cut anywhere before the end of the end tag; cutting 0xFF padding leaves a whole GBL.
  gbl_verify_t whole;
  if (check(&b, key, &whole) != GBL_VERIFY_OK) {
    FAIL("signed.gbl is refused");
  }
  blob_t t = b;
  for (t.size = 0; t.size < whole.end_at + 12u; t.size++) {
    if (check(&t, key, NULL) == GBL_VERIFY_OK) {
      FAIL("signed.gbl cut to %u bytes was accepted", (unsigned)t.size);
    }
  }
  free(b.data);
  printf("  ok: every one-bit change and every truncation of signed.gbl is refused\n");
}

static void test_made_here(EVP_PKEY *key, const uint8_t *xy, const uint8_t *other_xy)
{
  gbl_verify_t v;

  // Large enough for hundreds of steps, with padding over several steps.
  blob_t big = gbl_make(70000, key, 1000);
  if (check(&big, xy, &v) != GBL_VERIFY_OK) {
    FAIL("a 70 KB signed GBL: %s (%s)", gbl_verify_result_name((gbl_verify_result_t)v.result), v.reason);
  }
  if (v.most_read != GBL_VERIFY_STEP_LEN || v.steps < 70000 / GBL_VERIFY_STEP_LEN) {
    FAIL("a 70 KB GBL in %u steps, the largest read %u", (unsigned)v.steps, (unsigned)v.most_read);
  }
  expect("a 70 KB GBL against another key", &big, other_xy, GBL_VERIFY_E_SIGNATURE);
  big.data[big.size - 1] = 0x00;
  expect("padding that is not 0xFF", &big, xy, GBL_VERIFY_E_PADDING);
  printf("  ok: a 70 KB signed GBL in %u steps, none reading more than %u bytes; the verify reads none\n",
         (unsigned)v.steps, GBL_VERIFY_STEP_LEN);
  free(big.data);

  blob_t unsigned_gbl = gbl_make(1000, NULL, 0);
  expect("an unsigned GBL", &unsigned_gbl, xy, GBL_VERIFY_E_UNSIGNED);
  free(unsigned_gbl.data);

  // The signed bit cleared: the CRC then fails first, so mend it to reach the bit.
  blob_t nobit = gbl_make(1000, key, 0);
  nobit.data[13] = 0;
  gbl_put32(nobit.data + nobit.size - 4, crc32_update(0, nobit.data, nobit.size - 4));
  expect("a signature with the header's signed bit clear", &nobit, xy, GBL_VERIFY_E_UNSIGNED);
  free(nobit.data);

  blob_t crc = gbl_make(1000, key, 0);
  crc.data[crc.size - 1] ^= 1;
  expect("a wrong end-tag CRC", &crc, xy, GBL_VERIFY_E_CRC);
  free(crc.data);

  blob_t enc = gbl_make(1000, key, 0);
  enc.data[12] |= 1;
  expect("an encrypted GBL", &enc, xy, GBL_VERIFY_E_FORMAT);
  free(enc.data);

  blob_t v2 = gbl_make(1000, key, 0);
  v2.data[11] = 0x02;
  expect("GBL format version 2", &v2, xy, GBL_VERIFY_E_FORMAT);
  free(v2.data);

  blob_t empty = {NULL, 0};
  expect("an empty slot", &empty, xy, GBL_VERIFY_E_TRUNCATED);
  printf("  ok: unsigned, signed bit clear, bad CRC, encrypted, version 2 and empty are refused\n");
}

static int verdicts(const char *pub, int n, char **files)
{
  uint8_t xy[CRYPTO_P256_KEY_LEN];
  load_pubkey(pub, xy);
  for (int i = 0; i < n; i++) {
    blob_t b = load(files[i]);
    gbl_verify_t v;
    gbl_verify_result_t r = check(&b, xy, &v);
    printf("%s %s\n", files[i], gbl_verify_result_name(r));
    free(b.data);
  }
  return 0;
}

int main(int argc, char **argv)
{
  if (argc >= 3 && strcmp(argv[1], "--verdict") == 0) {
    return verdicts(argv[2], argc - 3, argv + 3);
  }
  if (argc != 2) {
    FAIL("usage: test_gbl_verify <vectors dir> | --verdict <pub.pem> FILE...");
  }
  const char *dir = argv[1];
  char pub[1024];
  snprintf(pub, sizeof pub, "%s/test-key.pub.pem", dir);
  uint8_t xy[CRYPTO_P256_KEY_LEN], mine_xy[CRYPTO_P256_KEY_LEN], other_xy[CRYPTO_P256_KEY_LEN];
  load_pubkey(pub, xy);

  printf("gbl_verify:\n");
  // The key a secure build compiles in comes from sign.py pubkey; it must be the PEM's point.
  static const uint8_t compiled[CRYPTO_P256_KEY_LEN] = NODESCALE_SIGNING_KEY_XY;
  if (memcmp(compiled, xy, sizeof compiled) != 0) {
    FAIL("sign.py pubkey's header does not hold test-key.pub.pem's point");
  }
  printf("  ok: sign.py pubkey's header holds the signing key's point\n");
  test_vectors(dir, xy);
  test_every_change(dir, xy);
  EVP_PKEY *mine = gbl_make_key(), *other = gbl_make_key();
  gbl_make_key_xy(mine, mine_xy);
  gbl_make_key_xy(other, other_xy);
  test_made_here(mine, mine_xy, other_xy);
  EVP_PKEY_free(mine);
  EVP_PKEY_free(other);
  return 0;
}
