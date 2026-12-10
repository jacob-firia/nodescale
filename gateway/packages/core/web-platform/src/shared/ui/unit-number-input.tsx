// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * UnitNumberInput — NumberInput with its engineering unit in the label.
 *
 * Renders "Mount Height (ft)" instead of suffixing the value text ("3.28 ft"):
 * a react-number-format suffix is part of the editable string, so the
 * caret lands inside it while typing. The box stays number-only.
 * Focus selects the whole value so a tap-then-type replaces it.
 *
 * Two modes — distinguished at runtime by which prop is supplied:
 *
 *   • Convertible mode (`formatter` present):
 *     `value`/`onChange`/`min`/`max` are all CANONICAL wire units (meters,
 *     mm/h, mph). The component converts for display and emits canonical
 *     values. The label unit comes from `formatter.unit` and swaps
 *     automatically when the formatter changes (e.g. site preference toggle).
 *
 *   • Static mode (`unit` present, no `formatter`):
 *     Pass-through NumberInput for non-convertible quantities like seconds
 *     (s), minutes (min), degrees (°), amps (A), or percentages (%).
 *     `value`/`onChange`/`decimalScale`/`min`/`max` carry no conversion.
 *     `unit=""` renders the label without a unit parenthetical, for
 *     dimensionless fields that still want the partial-input protection.
 *
 * Partial-input contract (both modes):
 *   Mantine's NumberInput emits half-typed states as STRINGS — a trailing
 *   decimal separator ("22."), trailing zeros after a decimal ("22.50"), a
 *   lone "-" — expecting the parent to echo them back verbatim. That echo
 *   contract is a trap (a parent that coerces with Number() corrupts state
 *   mid-keystroke; in convertible mode it stores display digits as canonical
 *   units). This component absorbs it: partials are held in an internal
 *   draft and NEVER emitted. `onChange` receives only canonical numbers and
 *   '' (cleared). The draft routes through the controlled value, so the box
 *   keeps the in-progress text; blur clears the draft, re-deriving display
 *   from the parent value — a parent that ignored '' gets its committed
 *   value back in the box (snap-back), a parent that stored '' keeps the box
 *   empty (e.g. an RHF form showing a required-field error).
 *
 * Never-snap invariant (convertible mode only):
 *   Rounding happens only in pixels. Toggling the site unit preference
 *   re-derives the display from the canonical value and never writes back —
 *   1 ft → stored as 0.3048 m → re-displayed as exactly 1 ft (no drift).
 *   The only event that changes stored precision is the user actually editing
 *   the number.
 *
 * Clamp invariant (convertible mode only):
 *   min/max are specified in canonical units. Mantine v8 controlled
 *   NumberInput with default clampBehavior="blur" emits onChange once with
 *   the clamped value on blur — no custom handler needed.
 *
 * Interface shape — flat rather than discriminated union:
 *   Both `formatter?` and `unit?` are optional so that call sites can spread
 *   `{...field}` from RHF Controller (ControllerRenderProps carries
 *   value/onChange/onBlur/name/ref — a discriminated union would demand the
 *   discriminant before the spread). Exactly one of `formatter` or `unit`
 *   must be supplied per call site; the runtime branch below enforces it.
 */
import { forwardRef, useCallback, useState } from 'react'
import type { FocusEvent } from 'react'
import { NumberInput, type NumberInputProps } from '@mantine/core'
import type { LinearUnitFormatter } from '../lib/distance.utils'

/**
 * Select-all-on-focus handler, as in Mantine ≥8.4 (selectAllOnFocus is not
 * in the pinned 8.3.13). Deferred past the focusing click's mouseup, which
 * would otherwise collapse the selection to a caret. Use directly for
 * unitless numeric fields that should match UnitNumberInput's focus feel.
 */
export function useSelectAllOnFocus(
  onFocus?: (event: FocusEvent<HTMLInputElement>) => void
): (event: FocusEvent<HTMLInputElement>) => void {
  return useCallback(
    (event: FocusEvent<HTMLInputElement>) => {
      const input = event.currentTarget
      setTimeout(() => input.select(), 0)
      onFocus?.(event)
    },
    [onFocus]
  )
}

export interface UnitNumberInputProps extends Omit<
  NumberInputProps,
  'label' | 'prefix' | 'suffix' | 'value' | 'onChange'
> {
  /** Visible field name — rendered as "Label (unit)" in the input label. */
  readonly label: string

  /**
   * Convertible mode: a LinearUnitFormatter bound to the current site unit
   * preference. When present, `value`/`onChange`/`min`/`max` are interpreted
   * as canonical wire units (meters, mm/h, mph); the component converts for
   * display and back. The label unit is derived from `formatter.unit`.
   *
   * Exactly one of `formatter` or `unit` must be provided.
   */
  formatter?: LinearUnitFormatter

  /**
   * Static mode: the engineering unit string shown in the label
   * ("s", "min", "°", "A", "%", …). When present (and `formatter` absent),
   * values carry no conversion. `""` renders the label bare.
   *
   * Exactly one of `formatter` or `unit` must be provided.
   */
  unit?: string

  /**
   * Committed value: canonical wire units in convertible mode, plain number
   * in static mode; '' (or undefined) when empty.
   */
  value?: number | string | undefined

  /**
   * Receives canonical numbers (convertible mode converts from display) and
   * '' when the field is cleared. Partial input strings ("22.", "-") are
   * held internally and never emitted.
   */
  onChange?: (canonical: number | '') => void

  /**
   * Convertible mode: canonical-unit lower bound (converted internally).
   * Forwarded unchanged in static mode.
   */
  min?: number

  /**
   * Convertible mode: canonical-unit upper bound (converted internally).
   * Forwarded unchanged in static mode.
   */
  max?: number
}

export const UnitNumberInput = forwardRef<
  HTMLInputElement,
  UnitNumberInputProps
>(function UnitNumberInput(
  {
    label,
    formatter,
    unit,
    value,
    onChange,
    onFocus,
    onBlur,
    min,
    max,
    decimalScale,
    ...rest
  },
  ref
) {
  const handleFocus = useSelectAllOnFocus(onFocus)

  // The box text for the whole focus session ("22", "22.", "22.5", "").
  // Mirrored on every edit — numeric or partial — so the box never falls
  // back to the committed prop mid-typing (a parent that ignores or defers
  // an emission must not yank the operator's text away). Routed through the
  // controlled value prop; cleared on blur, which re-derives display from
  // the committed value. External value changes while focused show on blur.
  const [draft, setDraft] = useState<string | null>(null)

  const handleChange = useCallback(
    (v: number | string) => {
      if (typeof v === 'number') {
        setDraft(String(v))
        onChange?.(formatter === undefined ? v : formatter.fromDisplay(v))
      } else if (v === '') {
        // Cleared: the parent decides what empty means (store it and show a
        // validation error, or ignore it and rely on blur snap-back).
        setDraft('')
        onChange?.('')
      } else {
        // Partial input ("22.", "-", "22.50") — held locally, never emitted.
        setDraft(v)
      }
    },
    [onChange, formatter]
  )

  const handleBlur = useCallback(
    (event: FocusEvent<HTMLInputElement>) => {
      setDraft(null)
      onBlur?.(event)
    },
    [onBlur]
  )

  // Use convertRounded (toFixed → Number) rather than raw convert so that
  // IEEE 754 drift (e.g. 0.3048 * M_TO_FT = 0.9999…) is resolved to the
  // correct display precision before react-number-format sees it. Raw
  // 0.9999… with decimalScale=2 formats as "1.00"; rounded 1 formats as "1".
  // This preserves the never-snap round-trip: 1 ft → m → ft stays exactly "1".
  const committedDisplay =
    formatter !== undefined && typeof value === 'number'
      ? formatter.convertRounded(value, formatter.inputDecimalScale)
      : value

  const displayValue = draft ?? committedDisplay
  const displayMin =
    formatter !== undefined && min !== undefined ? formatter.convert(min) : min
  const displayMax =
    formatter !== undefined && max !== undefined ? formatter.convert(max) : max
  const labelUnit = formatter !== undefined ? formatter.unit : (unit ?? '?')

  return (
    <NumberInput
      {...rest}
      ref={ref}
      label={labelUnit === '' ? label : `${label} (${labelUnit})`}
      value={displayValue}
      onChange={handleChange}
      onFocus={handleFocus}
      onBlur={handleBlur}
      decimalScale={
        formatter !== undefined ? formatter.inputDecimalScale : decimalScale
      }
      min={displayMin}
      max={displayMax}
    />
  )
})
