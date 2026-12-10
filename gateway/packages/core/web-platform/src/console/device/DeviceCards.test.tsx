// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device header: the node's name, its status badge and, for a detached node, a read-only
 * "Detached" badge beside the status. Detached means the gateway does not send the node its
 * desired settings, so a change made on the console does not reach it; the header is the one
 * place every tab shares, so the badge goes there.
 */
import { cleanup, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { genericDevice } from '../test-utils/device-fixtures'
import { renderWithApp } from '../test-utils/render'
import { DeviceHeader } from './DeviceCards'
import { toDeviceSummaryViewModel } from './device-detail.vm'

afterEach(cleanup)

function renderHeader(isDetached: boolean): void {
  renderWithApp(
    <DeviceHeader
      vm={toDeviceSummaryViewModel(genericDevice({ isDetached }), null)}
      kind={null}
    />
  )
}

describe('DeviceHeader', () => {
  it('shows a Detached badge beside the status badge for a detached node', () => {
    renderHeader(true)
    const title = screen.getByRole('heading', { level: 2, name: 'Loading Dock' })
    const row = title.parentElement
    expect(row).not.toBeNull()
    const status = screen.getByText('Online')
    const detached = screen.getByText('Detached')
    expect(row?.contains(status)).toBe(true)
    expect(row?.contains(detached)).toBe(true)
    // After the status, so the status still reads first.
    expect(
      status.compareDocumentPosition(detached) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
    // Read-only: a label, not a control.
    expect(detached.closest('button, a, [role="button"]')).toBeNull()
  })

  it('shows no Detached badge for an attached node', () => {
    renderHeader(false)
    expect(screen.getByRole('heading', { level: 2, name: 'Loading Dock' })).toBeVisible()
    expect(screen.queryByText('Detached')).toBeNull()
  })
})
