// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmCausalityIcon — the icon's colour beside the type pill.
 *
 * A threshold alarm's flame is red by default. When the alarm's kind gives a
 * tier colour (orange for a warning), the flame takes it, so the icon and the
 * type pill beside it never disagree.
 */

import { describe, it, expect, afterEach } from 'vitest'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '@iot/web-platform/shared/test-utils'
import { AlarmCausalityIcon } from './alarm-causality-icon'

afterEach(cleanup)

const svgColour = (): string =>
  (
    screen.getByRole('img', { name: 'Threshold alarm' }).querySelector('svg')
      ?.style.color ?? ''
  ).replace(/\s/g, '')

describe('AlarmCausalityIcon', () => {
  it("keeps the causality's own colour without a tier", () => {
    renderWithProviders(<AlarmCausalityIcon causality="threshold" />)
    expect(svgColour()).toBe('var(--mantine-color-red-6)')
  })

  it("takes the kind's tier colour when it has one", () => {
    renderWithProviders(
      <AlarmCausalityIcon causality="threshold" color="orange" />
    )
    expect(svgColour()).toBe('var(--mantine-color-orange-6)')
  })
})
