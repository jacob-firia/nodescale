// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export { useFormattedTimestamp } from './use-formatted-timestamp'
export { useAsideDetail } from './use-aside-detail'
export { useDashboardStats } from './use-dashboard-stats'
export { usePageTitle } from './use-page-title'
export { useSyncStatus } from './use-sync-status'
export { useTemperatureFormatter } from './use-temperature-formatter'
export { useDistanceFormatter } from './use-distance-formatter'
export { useWizardBase } from './use-wizard-base'
export { useWizardDraftRestore } from './use-wizard-draft-restore'
export { useWizardNavigation } from './use-wizard-navigation'
export { useCommandEvents } from './use-command-events'
export { useCommandStatus } from './use-command-status'
export { useCan } from './use-can'
export type { Command, CancelResult } from './use-command-status'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './use-aside-detail'
export * from './use-can'
export * from './use-command-events'
export * from './use-command-status'
export * from './use-dashboard-stats'
export * from './use-distance-formatter'
export * from './use-fleet-sync'
export * from './use-formatted-timestamp'
export * from './use-nv-sync'
export * from './use-page-title'
export * from './use-sync-status'
export * from './use-temperature-formatter'
export * from './use-unsaved-changes-guard'
export * from './use-wizard-base'
export * from './use-wizard-draft-restore'
export * from './use-wizard-navigation'
