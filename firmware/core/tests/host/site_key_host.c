// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* site_key_get() for the host tests that link bundle_mgr.c: no site key is
 * stored, as on a dev build's node before `site key`, so bundle_sig.c accepts
 * every bundle (a dev build installs bundles unchecked). */

#include <stddef.h>

#include "site_key.h"

const uint8_t *site_key_get(void)
{
  return NULL;
}
