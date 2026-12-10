// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Register one pack's app-wide contributions into core's slot registries.
 *
 * It names no product concept — only an app's pack list does. It lives in core
 * rather than in an app because more than one consumer composes packs: an app
 * shell does, and so does a pack's own e2e tier, which has to compose the pack
 * under test and cannot import an app to borrow its composition root.
 *
 * It registers the contributions that must be live BEFORE first paint — the
 * post-write refresh roots, the pack's routes and rail entries, sidebar badges,
 * settings sections, dashboard tiles, property annotations, save guards,
 * device-identity facts, sensor-channel labels, alarm types, alarm detail,
 * device card flags and asset tag types.
 * Routes must be in before an app builds its router, which each app does on
 * first render for that reason. The device registry is deliberately not among
 * them: it is app-shaped (seeded with the consumer's own generic view-model
 * schema and its own `unknown` fallback) and it registers at its own module
 * evaluation, so a widget test that renders in isolation gets a populated
 * registry with no ordering assumption. Composing a pack and building a
 * registry are two different jobs with opposite timing requirements.
 *
 * Cheap by construction: a pack's component slots are `lazy()`, so composing
 * one costs a handful of contract objects and no widget code.
 *
 * Registration is idempotent by id, so calling this twice on the same pack —
 * which happens when a setup file composes on top of a module-evaluation
 * registration — is harmless.
 */

// Relative, not `@/…`. Consumers typecheck this package's source against their
// OWN `paths`, and none of them maps `@/device-registry/*` — core's internal
// sigil only resolves where a consumer happens to have mirrored it, so a module
// that ships as public API cannot use it.
import { registerNavBadge } from '../shared/ui/nav-badge-slots'
import {
  registerModuleNavSection,
  registerModuleRoutes,
} from '../shared/ui/module-page-slots'
import { registerSettingsSection } from '../shared/ui/settings-section-slots'
import { registerDashboardTile } from '../shared/ui/dashboard-tile-slots'
import { registerPropertyAnnotations } from '../shared/ui/property-annotation-slots'
import { registerPropertySaveGuards } from '../shared/ui/property-save-guard-slots'
import { registerDeviceIdentityFacts } from '../shared/ui/device-identity-fact-slots'
import { registerSensorChannelLabel } from '../shared/lib/sensor-channel-label-slots'
import { registerAlarmTypes } from '../shared/ui/alarm-type-slots'
import { registerAlarmDetail } from '../shared/ui/alarm-detail-slots'
import { registerDeviceCardFlags } from '../shared/ui/device-card-flag-slots'
import { registerAssetTagTypes } from '../shared/lib/asset-tag-type-slots'
import { registerPackRefreshRoots } from '../shared/lib/query/post-write-refresh'

import type { WebPack } from '../device-registry/contract'

export function composeWebPack(pack: WebPack): void {
  for (const section of pack.settingsSections ?? []) {
    registerSettingsSection(section)
  }
  for (const tile of pack.dashboardTiles ?? []) {
    registerDashboardTile(tile)
  }
  registerPackRefreshRoots(pack.id, {
    aggregate: pack.aggregateRoots ?? [],
    deviceState: pack.deviceStateRoots ?? [],
    postWrite: pack.postWriteRoots ?? [],
  })
  registerPropertyAnnotations(pack.propertyAnnotations ?? {})
  registerPropertySaveGuards(pack.propertySaveGuards ?? {})
  registerDeviceIdentityFacts(pack.id, pack.deviceIdentityFacts ?? [])
  registerSensorChannelLabel(pack.id, pack.sensorChannelLabel)
  registerAlarmTypes(pack.id, pack.alarmTypes ?? {})
  registerAlarmDetail(pack.id, pack.alarmDetail)
  registerDeviceCardFlags(pack.id, pack.deviceCardFlags)
  registerAssetTagTypes(pack.id, pack.assetTagTypes ?? {})
  registerModuleRoutes(pack.id, pack.routes ?? [])
  for (const nav of pack.navSections ?? []) {
    registerModuleNavSection(nav)
    for (const item of nav.items) {
      if (item.badge) registerNavBadge(item.path, item.badge)
    }
  }
}
