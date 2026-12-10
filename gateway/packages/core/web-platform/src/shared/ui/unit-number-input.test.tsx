// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { useState } from 'react'
import userEvent from '@testing-library/user-event'
import { screen } from '@testing-library/react'
import { renderWithProviders, cleanup } from '../test-utils/render'
import { makeStaticDistanceFormatter } from '../lib/distance.utils'
import type { LinearUnitFormatter } from '../lib/distance.utils'
import { UnitNumberInput } from './unit-number-input'

function StatefulHarness({
  formatter,
  min,
  max,
}: {
  formatter: LinearUnitFormatter
  min?: number
  max?: number
}) {
  const [canonical, setCanonical] = useState<number | string>(2)
  return (
    <>
      <UnitNumberInput
        label="Live Bounded"
        value={canonical}
        onChange={setCanonical}
        formatter={formatter}
        min={min}
        max={max}
      />
      <span data-testid="canonical">{String(canonical)}</span>
    </>
  )
}

/**
 * A parent with a strictly numeric store
 * slot fed by Number(v). The component contract must protect such parents —
 * a half-typed display string coerced by Number() skips the ft→m conversion
 * and corrupts canonical state.
 */
function NumberCoercingHarness({
  formatter,
}: {
  formatter: LinearUnitFormatter
}) {
  const [canonical, setCanonical] = useState<number | string>('')
  return (
    <>
      <UnitNumberInput
        label="Coerced"
        value={canonical}
        onChange={v => setCanonical(Number(v))}
        formatter={formatter}
      />
      <span data-testid="canonical">{String(canonical)}</span>
    </>
  )
}

/**
 * Post-fix contract consumer: stores only numbers, deliberately ignores ''.
 * (The wizard editor adopts this shape — every installation param is required,
 * so an emptied field snaps back to its last committed value on blur.)
 */
function NumericOnlyHarness({ formatter }: { formatter: LinearUnitFormatter }) {
  const [canonical, setCanonical] = useState<number>(6.096) // exactly 20 ft
  return (
    <>
      <UnitNumberInput
        label="Snapback"
        value={canonical}
        onChange={v => {
          if (typeof v === 'number') setCanonical(v)
        }}
        formatter={formatter}
      />
      <span data-testid="canonical">{String(canonical)}</span>
    </>
  )
}

// RTL auto-cleanup via afterEach is normally registered automatically, but
// tests 1 (async, userEvent.type) and 2 (sync, rerender) run in the same
// jsdom document body. The async test's microtask tail can leave the first
// test's "Spacing" label in the DOM just long enough for getByLabelText(/spacing/i)
// to find both labels. Explicit cleanup removes the render container before
// every new render.
afterEach(cleanup)

const ft = makeStaticDistanceFormatter('ft').m
const m = makeStaticDistanceFormatter('m').m

describe('UnitNumberInput', () => {
  it('emits the canonical meters value when the user types in feet mode', async () => {
    const onChange = vi.fn()
    renderWithProviders(
      <UnitNumberInput
        label="Mount Height East"
        value=""
        onChange={onChange}
        formatter={ft}
      />
    )
    // Label is "Mount Height East (ft)" — the regex matches on the base label
    // name
    await userEvent.type(screen.getByLabelText(/mount height east/i), '1')
    const last = onChange.mock.lastCall?.[0]
    expect(last).toBeCloseTo(0.3048, 6)
  })

  it('never snaps: toggling units re-derives display from canonical state', () => {
    const canonicalMeters = 0.3048 // what "1 ft" stored
    const { rerender } = renderWithProviders(
      <UnitNumberInput
        label="Spacing"
        value={canonicalMeters}
        onChange={() => {}}
        formatter={ft}
      />
    )
    // Unit lives in the LABEL now ("Spacing (ft)"), NOT in the input box value.
    // Box value is a bare number; the label text carries and swaps the unit.
    expect(screen.getByLabelText(/spacing \(ft\)/i)).toHaveValue('1')
    rerender(
      <UnitNumberInput
        label="Spacing"
        value={canonicalMeters}
        onChange={() => {}}
        formatter={m}
      />
    )
    // Label swapped to "(m)"; display re-derives from canonical — no drift
    expect(screen.getByLabelText(/spacing \(m\)/i)).toHaveValue('0.305')
    rerender(
      <UnitNumberInput
        label="Spacing"
        value={canonicalMeters}
        onChange={() => {}}
        formatter={ft}
      />
    )
    // Label back to "(ft)"; exact round-trip — 0.3048 m → 1 ft
    expect(screen.getByLabelText(/spacing \(ft\)/i)).toHaveValue('1')
  })

  it('converts canonical min/max bounds into display units', async () => {
    const onChange = vi.fn()
    renderWithProviders(
      <UnitNumberInput
        label="Bounded"
        value={2}
        onChange={onChange}
        formatter={ft}
        min={0}
        max={10}
      />
    )
    // max 10 m ≈ 32.81 ft. Type "40" (above the display-unit cap), then tab.
    // During typing, onChange emits the raw canonical per keystroke (the
    // component does not clamp mid-typing — clamping is a blur concern).
    const input = screen.getByLabelText(/bounded/i)
    await userEvent.clear(input)
    await userEvent.type(input, '40')

    // Typing "40" after clear emits: '' (cleared), 4 ft, 40 ft — raw,
    // unclamped canonical values.
    const callsAfterTyping = onChange.mock.calls.length
    const lastTyped = onChange.mock.lastCall?.[0]
    expect(lastTyped as number).toBeCloseTo(40 * 0.3048, 3) // ≈ 12.192 m raw

    await userEvent.tab()

    // Blur applies Mantine's clamp to the TYPED text (the internal draft) —
    // even when the parent never echoed a value back — and emits exactly one
    // additional onChange with the display-clamped value converted to
    // canonical: 40 ft > 32.81 ft cap → clamped to the 10 m max.
    expect(onChange.mock.calls.length).toBe(callsAfterTyping + 1)
    const last = onChange.mock.lastCall?.[0]
    expect(typeof last).toBe('number')
    expect(last as number).toBeCloseTo(10, 3) // canonical max bound
  })

  it('typing a decimal survives a Number()-coercing numeric parent', async () => {
    // Emitting the display STRING "22." would let Number("22.") = 22 store the
    // half-typed FEET digits as canonical METERS, and the box would rewrite
    // itself to ≈72.18 mid-typing.
    renderWithProviders(<NumberCoercingHarness formatter={ft} />)
    const input = screen.getByLabelText(/coerced/i)
    await userEvent.type(input, '22.5')
    expect(input).toHaveValue('22.5')
    const canonical = parseFloat(
      screen.getByTestId('canonical').textContent ?? 'NaN'
    )
    expect(canonical).toBeCloseTo(22.5 * 0.3048, 3) // ≈ 6.858 m
  })

  it('emits only numbers and empty string — partials never escape', async () => {
    const onChange = vi.fn()
    renderWithProviders(
      <UnitNumberInput
        label="Spacing"
        value={6.7056}
        onChange={onChange}
        formatter={ft}
      />
    )
    const input = screen.getByLabelText(/spacing/i)
    await userEvent.clear(input)
    // "22.50" walks through both partial states: trailing separator ("22.")
    // and trailing zero ("22.50") — neither may reach the parent.
    await userEvent.type(input, '22.50')
    const partialStrings = onChange.mock.calls
      .map(call => call[0] as number | string)
      .filter(v => typeof v === 'string' && v !== '')
    expect(partialStrings).toEqual([])
  })

  it('clearing then blurring snaps the box back to the committed value', async () => {
    renderWithProviders(<NumericOnlyHarness formatter={ft} />)
    const input = screen.getByLabelText(/snapback/i)
    expect(input).toHaveValue('20')
    await userEvent.clear(input)
    await userEvent.tab()
    // Parent ignored the '' emission; on blur the box must re-derive from the
    // committed canonical value instead of sitting empty (UI/state mismatch).
    expect(input).toHaveValue('20')
    expect(screen.getByTestId('canonical').textContent).toBe('6.096')
  })

  it('live controlled loop: blur-clamp settles canonical to max bound', async () => {
    // StatefulHarness wires setCanonical directly as onChange so Mantine's
    // controlled re-render loop is live. min=0, max=10 (meters). Initial
    // canonical=2 m. Type "40 ft" (≈12.19 m, above the 10 m cap), then tab.
    // On blur, Mantine clamps the internal display value and emits onChange
    // with the display-unit-clamped value; the component converts it back to
    // canonical meters. The span must settle to ≈10 m (the cap).
    renderWithProviders(<StatefulHarness formatter={ft} min={0} max={10} />)
    const input = screen.getByLabelText(/live bounded/i)
    await userEvent.clear(input)
    await userEvent.type(input, '40')
    await userEvent.tab()
    const canonical = parseFloat(
      screen.getByTestId('canonical').textContent ?? 'NaN'
    )
    expect(canonical).toBeCloseTo(10, 2)
  })
})
