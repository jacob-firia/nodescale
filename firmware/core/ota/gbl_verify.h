// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* gbl_verify — check a signed GBL's structure and signature a step at a time.
 *
 * The main SoC cannot ask a bootloader to vouch for the coprocessor's image:
 * its own bootloader checks only its own images, and the coprocessor's checks
 * the image only at the end of a DFU, after it has overwritten that chip. So
 * a secure build checks a coprocessor GBL here, in the slot, before any DFU
 * starts.
 *
 * What is checked, the rules the bootloader and python/tools/gbl.py apply:
 *   - a version 3 header tag first, not encrypted, and no second header;
 *   - every tag fits in the file, up to an end tag;
 *   - one signature tag, the last tag before the end tag, holding r then s
 *     (64 bytes), and the header's signed bit;
 *   - the end tag's CRC-32 (zlib's) over everything before its value;
 *   - nothing after the end tag but 0xFF padding;
 *   - the signature: ECDSA P-256 over the SHA-256 of every byte before the
 *     signature tag, by the key the secure build signed with (crypto_port.h).
 * The secure-boot signature of the core inside the GBL is the coprocessor
 * bootloader's to check; it is not checked here.
 *
 * Each call to gbl_verify_step() does one bounded piece of work: it reads and
 * hashes at most GBL_VERIFY_STEP_LEN bytes, or it runs the one ECDSA verify,
 * which is a step of its own. The caller runs steps until its time slice is
 * spent (fw_slot.c), so the check never holds the event loop for long.
 */

#ifndef GBL_VERIFY_H
#define GBL_VERIFY_H

#include <stdbool.h>
#include <stdint.h>

#include "../crypto_port.h"
#include "sha256.h"

#ifdef __cplusplus
extern "C" {
#endif

/** The most one step reads or hashes; also the slot check's read size (fw_slot.c). */
#define GBL_VERIFY_STEP_LEN 256

typedef enum {
  GBL_VERIFY_CONTINUE = 0,  // call again
  GBL_VERIFY_OK,            // signed by the key, and well formed
  GBL_VERIFY_E_READ,        // the reader failed
  GBL_VERIFY_E_FORMAT,      // not a GBL this check accepts (the reason names the rule)
  GBL_VERIFY_E_TRUNCATED,   // the file ends inside a tag or before the end tag
  GBL_VERIFY_E_UNSIGNED,    // no signature tag, or the header does not say signed
  GBL_VERIFY_E_CRC,         // the end tag's CRC does not match
  GBL_VERIFY_E_PADDING,     // bytes after the end tag that are not 0xFF
  GBL_VERIFY_E_SIGNATURE,   // the signature does not verify with the key
} gbl_verify_result_t;

/** Reads @p len bytes at @p offset of the image into @p buf; false on failure. */
typedef bool (*gbl_verify_read_fn)(void *ctx, uint32_t offset, uint8_t *buf, uint32_t len);

typedef struct {
  // What is checked.
  uint32_t size;
  const uint8_t *pubkey;
  gbl_verify_read_fn read;
  void *read_ctx;
  // Where the check is.
  uint8_t phase;
  uint8_t result;      // a gbl_verify_result_t; CONTINUE until the check ends
  uint32_t tag_at;     // the next tag header to read
  uint32_t hashed;     // bytes [0, hashed) are in the hash and the CRC
  uint32_t sig_at;     // the signature tag's offset; 0 until it is found
  uint32_t end_at;     // the end tag's offset
  uint32_t pad_at;     // the next padding byte to check
  uint32_t gbl_type;
  uint32_t crc;
  sha256_ctx_t sha;
  uint8_t digest[SHA256_LEN];
  uint8_t sig[CRYPTO_P256_SIG_LEN];
  const char *reason;  // why it was refused, for the log; NULL until then
  // What it cost, for the tests and the log.
  uint32_t steps;
  uint32_t most_read;  // the most bytes one step read
  uint32_t verify_step_read;  // bytes read by the step that ran the ECDSA verify (0)
} gbl_verify_t;

/**
 * @brief Start checking the @p size byte GBL that @p read reads, against
 *        @p pubkey (CRYPTO_P256_KEY_LEN bytes, kept by pointer).
 */
void gbl_verify_init(gbl_verify_t *v, uint32_t size, const uint8_t *pubkey, gbl_verify_read_fn read,
                     void *read_ctx);

/**
 * @brief Do one step of the check, using @p buf (GBL_VERIFY_STEP_LEN bytes) for
 *        its read.
 * @return GBL_VERIFY_CONTINUE until the check ends; then its result, which
 *         every later call returns again.
 */
gbl_verify_result_t gbl_verify_step(gbl_verify_t *v, uint8_t *buf);

/** @brief A short name for @p result, for logs and tests. */
const char *gbl_verify_result_name(gbl_verify_result_t result);

#ifdef __cplusplus
}
#endif

#endif /* GBL_VERIFY_H */
