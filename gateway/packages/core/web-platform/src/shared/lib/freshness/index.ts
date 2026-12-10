// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export type {
  FreshnessColor,
  FreshnessEntry,
  PollSchedule,
} from './freshness.types'
export { FreshnessProvider, useFreshness } from './freshness.context'
export {
  computeFleetPollColor,
  computeFleetShareColor,
  countdownStaleLabel,
  formatMissedPolls,
  formatNextPoll,
  isCountdownStale,
  secondsUntilOnServerClock,
  serverClockSkewMs,
} from './freshness.rules'
export { useDeviceContactFreshness } from './use-freshness-sources'

// Every module in this group, so the barrel is the group's whole surface.
// A named re-export is not enough on its own — `export { x } from './x'`
// publishes one binding and leaves that module's types and siblings
// unreachable — and a consumer reaches this group only through this subpath.
export * from './freshness.context'
export * from './freshness.rules'
export * from './freshness.types'
export * from './use-freshness-sources'
