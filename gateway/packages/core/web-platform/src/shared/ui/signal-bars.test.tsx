// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The "Mesh" bars show a device's poll success, 0-100 %.
 *
 * Every caller passes `signalStrength`, which the gateway defines as the
 * poll-success percentage. The bars once defaulted to reading that number as
 * an RSSI in dBm, where anything above -50 is "Excellent" -- so a device that
 * answered no polls at all (0 %) drew five green bars. These tests pin the
 * grading to the percentage the value really is.
 */

import { describe, it, expect, afterEach } from 'vitest'
import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { SignalBars } from './signal-bars'

afterEach(cleanup)

function meshLabel(): string | null {
  return screen.getByRole('img').getAttribute('aria-label')
}

describe('SignalBars', () => {
  it('does not call a device that answers no polls excellent', () => {
    renderWithProviders(<SignalBars strength={0} />)
    expect(meshLabel()).toBe('Mesh: Degraded')
  })

  it('grades poll success with the mesh cut-offs', () => {
    const cases: Array<[number, string]> = [
      [100, 'Healthy'],
      [91, 'Healthy'],
      [90, 'Fair'],
      [61, 'Fair'],
      [60, 'Degraded'],
    ]
    for (const [pct, word] of cases) {
      renderWithProviders(<SignalBars strength={pct} />)
      expect(meshLabel()).toBe(`Mesh: ${word}`)
      cleanup()
    }
  })

  it('says unknown when there is no reading', () => {
    renderWithProviders(<SignalBars strength={null} />)
    expect(meshLabel()).toBe('Mesh: Unknown')
  })

  it('prints the value as a percentage', () => {
    renderWithProviders(<SignalBars strength={87.4} showLabel />)
    expect(screen.getByText('87%')).toBeTruthy()
  })
})
