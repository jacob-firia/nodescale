// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* bundle_sig — whether a node installs a bundle, by its signature (bundle.h).
 *
 * Applications come from outside developers, so a secure build installs only a
 * bundle signed by its site's key: the key of whoever runs the site, stored on
 * the node over USB (`site key <hex>`) and nowhere else. A secure build refuses
 *
 *   - every bundle while no site key is stored (it fails closed: a node that
 *     was never given a key installs nothing, rather than anything);
 *   - an unsigned bundle;
 *   - a bundle whose signature is not the site key's over its hash (one byte
 *     changed and rehashed, or signed by another key).
 *
 * A dev build checks no signature: it installs signed and unsigned bundles
 * alike, as it did before bundles were signed, and links no crypto for it.
 *
 * The caller has already checked the bundle's hash (bundle.h's layout) against
 * its bytes; this checks only who signed that hash, through crypto_port.h.
 */

#ifndef BUNDLE_SIG_H
#define BUNDLE_SIG_H

#include <stdint.h>

#include "bundle.h"

#ifdef __cplusplus
extern "C" {
#endif

#define BUNDLE_SITE_KEY_LEN 64   /* a P-256 point, X then Y, big-endian (crypto_port.h) */

typedef enum {
  BUNDLE_SIG_ACCEPT,       /* install it */
  BUNDLE_SIG_NO_KEY,       /* a secure build with no site key stored */
  BUNDLE_SIG_UNSIGNED,     /* a secure build, and the bundle names no signature */
  BUNDLE_SIG_BAD,          /* a secure build, and the signature is not the site key's */
} bundle_sig_verdict_t;

/**
 * Whether to install a bundle whose hash has been checked.
 * @param info     The bundle's parsed header (bundle_parse).
 * @param bundle   The whole bundle (info->size bytes): the hash is at
 *                 info->hash_at and any signature follows it.
 * @param site_key The stored site key, or NULL when none is stored.
 */
bundle_sig_verdict_t bundle_sig_check(const bundle_info_t *info, const uint8_t *bundle,
                                      const uint8_t site_key[BUNDLE_SITE_KEY_LEN]);

/** A verdict in words, for the install's log and outcome. */
const char *bundle_sig_verdict_name(bundle_sig_verdict_t verdict);

#ifdef __cplusplus
}
#endif

#endif /* BUNDLE_SIG_H */
