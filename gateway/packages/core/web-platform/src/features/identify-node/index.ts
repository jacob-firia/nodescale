// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * features/identify-node — public API
 *
 * User action: toggling node LED identification mode.
 */

// ui
export { IdentifyToggleButton, IdentifyToggleView } from './ui/identify-node-toggle-button'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './ui/identify-node-toggle-button'
