// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The site key in NVM3, and its console command (site_key.h). */

#include "site_key.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "app_log.h"
#include "bundle_sig.h"
#include "cli.h"
#include "hex_decode.h"
#include "log_ring.h"
#include "nv_keys.h"
#include "nvm3_default.h"

static uint8_t s_key[BUNDLE_SITE_KEY_LEN];
static bool s_have;

const uint8_t *site_key_get(void)
{
  return s_have ? s_key : NULL;
}

static bool parse_key(const char *hex, uint8_t out[BUNDLE_SITE_KEY_LEN])
{
  return hex_decode(hex, out, BUNDLE_SITE_KEY_LEN) == BUNDLE_SITE_KEY_LEN;
}

static void show(void)
{
  if (!s_have) {
    printf("\r\nsite key: none stored%s",
#if defined(NODESCALE_SECURE_BUILD)
           ", so no bundle installs"
#else
           " (a dev build installs bundles unchecked)"
#endif
    );
    return;
  }
  printf("\r\nsite key: ");
  for (int i = 0; i < 4; i++) {
    printf("%02x", s_key[i]);
  }
  printf("...");
  for (int i = BUNDLE_SITE_KEY_LEN - 4; i < BUNDLE_SITE_KEY_LEN; i++) {
    printf("%02x", s_key[i]);
  }
}

static void cmd_site(int argc, char *argv[])
{
  if (argc == 1 || (argc == 2 && strcmp(argv[1], "key") == 0)) {
    show();
    return;
  }
  uint8_t key[BUNDLE_SITE_KEY_LEN];
  if (argc != 3 || strcmp(argv[1], "key") != 0 || !parse_key(argv[2], key)) {
    printf("\r\nsite key [<%d hex digits: the public key's X then Y>]", 2 * BUNDLE_SITE_KEY_LEN);
    return;
  }
  Ecode_t ec = nvm3_writeData(nvm3_defaultHandle, NV_KEY_SITE_KEY, key, sizeof key);
  if (ec != ECODE_NVM3_OK) {
    printf("\r\nNVM3 write failed (0x%lx); the key is unchanged", (unsigned long)ec);
    return;
  }
  memcpy(s_key, key, sizeof s_key);
  s_have = true;
  core_log(APP_LOG_LEVEL_WARNING, "Site key: replaced over USB\n");
  show();
}

void site_key_init(void)
{
  uint32_t type;
  size_t len;
  s_have = nvm3_getObjectInfo(nvm3_defaultHandle, NV_KEY_SITE_KEY, &type, &len) == ECODE_NVM3_OK &&
           len == sizeof s_key && nvm3_readData(nvm3_defaultHandle, NV_KEY_SITE_KEY, s_key, sizeof s_key) == ECODE_NVM3_OK;
  cli_register("site", cmd_site, "the key bundles are signed with: site key [<128 hex digits>]");
}
