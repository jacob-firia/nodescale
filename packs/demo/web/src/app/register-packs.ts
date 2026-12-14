// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The app's pack-composition root, imported for its side effects at boot.
 *
 * The reference application composes its own web packs, the environmental
 * sensor's (its dashboard tile; the kind itself is in the device registry) and
 * Zigbee's (its page, in the rail while the 2.4 GHz radio runs Zigbee), then
 * any a repository that builds it adds at build time: `@extra-web-packs`
 * is the module `GATEWAY_WEB_EXTRA_PACKS` names (`extra-web-packs.config.ts`),
 * or `extra-web-packs.ts`, which adds none. Each pack adds its pages to this
 * app (its routes and its rail entries, through `WebPack`), and nothing else
 * in the app changes. `composeWebPack` is the loop every gateway web app runs
 * over its packs.
 */
import { extraWebPacks } from '@extra-web-packs'
import { composeWebPack } from '@iot/web-platform'
import { getApiBaseUrl } from '@iot/web-platform/shared/lib'

import { useCurrentUser } from '@iot/web-platform/console'
import { roleFromUser, type Role } from '@iot/web-platform/shared/lib/roles'
import { zigbeeWebPack } from '@iot/zigbee-web'
import { environmentWebPack } from '@/app/device-registry'

/**
 * The signed-in role, from the gateway's user payload. A gateway too old to
 * send one reads as owner when it says admin, otherwise unknown (the packs
 * then offer no writes; the gateway refuses what the role cannot do anyway).
 */
function useSignedInRole(): Role | null {
  const user = useCurrentUser().data
  return roleFromUser(user) ?? (user?.isAdmin === true ? 'owner' : null)
}

const context = {
  // The gateway's `/api`, where the platform's client finds it (under the
  // console's base path, or the test gateway's URL): packs add the version.
  apiBase: () => getApiBaseUrl().replace(/\/v1$/, ''),
  useRole: useSignedInRole,
}

for (const pack of [
  environmentWebPack,
  zigbeeWebPack(context),
  ...extraWebPacks(context),
]) {
  composeWebPack(pack)
}
