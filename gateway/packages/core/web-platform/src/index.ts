// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// @iot/web-platform — the framework's product-neutral web surface.
//
// Every app shell (the reference application's console in packs/demo/web, and each
// product's own) builds on this one base. The package names no product kind: the only
// device kind it owns is `'unknown'`, and every app-shaped value (a pack's role-flag
// vocabulary, its generated view-model schemas, its full device-detail record) enters
// through a contract field, so the package never imports from an app.
//
// It holds the device-kind contract and registry, the pack composition types
// (`WebPack`), the view-model union composer, kind resolution and capability overlays,
// the `'unknown'` fallback factory, the section and sidebar configuration, the router
// scaffold, and the generic widget shells and tiles.
export * from './device-registry'

// Registering a pack's app-wide slots. The loop is the same for every consumer
// — an app shell composing its products, or a pack's own test tier composing
// itself — so it is published rather than copied. The device registry is not
// part of it; see the module's own note for why the two have opposite timing.
export { composeWebPack } from './app/compose-web-pack'
export { setDevicePaths, type DevicePaths } from './shared/lib/device-path'
