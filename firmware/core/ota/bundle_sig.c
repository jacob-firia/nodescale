// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Whether a node installs a bundle, by its signature (bundle_sig.h). */

#include "bundle_sig.h"

#include <stddef.h>

#if defined(NODESCALE_SECURE_BUILD)
#include "crypto_port.h"
#endif

bundle_sig_verdict_t bundle_sig_check(const bundle_info_t *info, const uint8_t *bundle,
                                      const uint8_t site_key[BUNDLE_SITE_KEY_LEN])
{
#if defined(NODESCALE_SECURE_BUILD)
  if (site_key == NULL) {
    return BUNDLE_SIG_NO_KEY;
  }
  if (info->sig != BUNDLE_SIG_P256) {
    return BUNDLE_SIG_UNSIGNED;
  }
  const uint8_t *hash = bundle + info->hash_at;
  return crypto_p256_verify(site_key, hash, hash + BUNDLE_HASH_LEN) ? BUNDLE_SIG_ACCEPT : BUNDLE_SIG_BAD;
#else
  (void)info;
  (void)bundle;
  (void)site_key;
  return BUNDLE_SIG_ACCEPT;
#endif
}

const char *bundle_sig_verdict_name(bundle_sig_verdict_t verdict)
{
  switch (verdict) {
    case BUNDLE_SIG_ACCEPT:   return "accepted";
    case BUNDLE_SIG_NO_KEY:   return "no site key stored";
    case BUNDLE_SIG_UNSIGNED: return "unsigned";
    case BUNDLE_SIG_BAD:      return "not signed by the site key";
  }
  return "?";
}
