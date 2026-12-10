// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export { FreshnessDot } from './freshness-dot'

// Every module in this group, so the barrel is the group's whole surface.
// A named re-export is not enough on its own — `export { x } from './x'`
// publishes one binding and leaves that module's types and siblings
// unreachable — and a consumer reaches this group only through this subpath.
export * from './freshness-dot.rules'
export * from './freshness-dot'
