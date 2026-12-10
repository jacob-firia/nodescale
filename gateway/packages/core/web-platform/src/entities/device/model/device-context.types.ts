// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceContext — shared outlet context type for all device-detail tab routes.
 *
 * Provided by DeviceDetailLayout via <Outlet context={{ device }} />.
 * Used by all child tab routes via useOutletContext<DeviceContext>().
 * isLoading is optional for forward-compatibility.
 */
import type { NodeDetail } from '../../../shared/api'

export interface DeviceContext {
  readonly device: NodeDetail
  readonly isLoading?: boolean
}
