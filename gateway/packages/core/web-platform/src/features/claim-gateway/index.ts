// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * features/claim-gateway — public API
 *
 * User action: claiming a gateway that has no owner yet, or recovering an
 * owner, with a one-time setup code issued on the gateway.
 */

// api
export { claimGateway, setupStatusKey, useSetupStatus } from './api/setup.api'

// ui
export { ClaimGatewayForm } from './ui/claim-gateway-form'

// Every module in this group, so the barrel is the group's whole surface.
export * from './api/setup.api'
export * from './model/claim-errors'
export * from './ui/claim-gateway-form'
