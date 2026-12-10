// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { FirmwareRolloutCard } from './FirmwareRolloutCard'
import { toFirmwareRolloutViewModel } from './firmware-rollout.vm'

afterEach(cleanup)

describe('FirmwareRolloutCard', () => {
  it('says once that there are no rollouts', () => {
    render(
      <MantineProvider env="test">
        <FirmwareRolloutCard vm={toFirmwareRolloutViewModel([])} />
      </MantineProvider>
    )
    expect(screen.getByText('No firmware rollouts')).toBeInTheDocument()
    expect(screen.queryByText(/^No rollouts$/)).toBeNull()
  })
})
