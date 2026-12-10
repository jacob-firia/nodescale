// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Settings Entity
 *
 * Gateway settings and system version queries.
 */

// --- API (query keys + hooks) ---
export { gatewayKeys } from './api/settings.keys'
export { useGatewaySettings } from './api/settings.queries'
export { SettingsBootstrap } from './ui/settings-bootstrap'
export { systemKeys } from './api/system.keys'
export { useSystemVersion } from './api/system.queries'
