// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* site_key — the key a secure build's bundles must be signed with, in NVM3.
 *
 * Whoever runs the site holds the private half and signs what is installed
 * (bundle_sig.h); the node holds the public half, given to it over USB with
 * `site key <128 hex digits>` (X then Y, crypto_port.h's form). The gateway
 * cannot set or change it: the command is usb-only (shared/mesh_commands.py),
 * so taking over the mesh is not enough to install code.
 */

#ifndef SITE_KEY_H
#define SITE_KEY_H

#include <stdint.h>

/** At boot: read the stored key, and register the `site` command. */
void site_key_init(void);

/** The stored site key (BUNDLE_SITE_KEY_LEN bytes), or NULL when none is stored. */
const uint8_t *site_key_get(void);

#endif /* SITE_KEY_H */
