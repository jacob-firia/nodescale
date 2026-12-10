// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { KeyboardEvent, ReactElement } from 'react'
import { NumberInput, Switch, TextInput } from '@mantine/core'

import type { PropertySchema } from '../../../shared/api/generated/types.gen'
import { editDecimals, numberBounds, type EditValue } from './properties.rules'

/**
 * The editor for one property: a Switch for a bool, a TextInput for text, a
 * NumberInput otherwise.
 * Enter saves and Escape cancels; the save and cancel icons beside it call the
 * same handlers.
 */
export function PropertyEditInput({
  property,
  value,
  onChange,
  onSave,
  onCancel,
  isSaving,
  size = 'xs',
}: {
  readonly property: PropertySchema
  readonly value: EditValue
  readonly onChange: (value: EditValue) => void
  readonly onSave: () => void
  readonly onCancel: () => void
  readonly isSaving: boolean
  readonly size?: 'xs' | 'md'
}): ReactElement {
  const handleKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter') onSave()
    else if (e.key === 'Escape') onCancel()
  }

  if (property.propType === 'bool') {
    return (
      <Switch
        checked={Boolean(value)}
        onChange={e => onChange(e.currentTarget.checked)}
        onKeyDown={handleKeyDown}
        disabled={isSaving}
        aria-label={property.name}
      />
    )
  }

  if (property.propType === 'text') {
    return (
      <TextInput
        value={String(value)}
        onChange={e => onChange(e.currentTarget.value)}
        size={size}
        w={size === 'xs' ? { base: '100%', xs: 220 } : '100%'}
        onKeyDown={handleKeyDown}
        disabled={isSaving}
        aria-label={property.name}
        // The editor opens on request, so it takes the focus with it.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
      />
    )
  }

  return (
    <NumberInput
      value={typeof value === 'boolean' ? Number(value) : value}
      onChange={onChange}
      size={size}
      w={size === 'xs' ? { base: '100%', xs: 140 } : '100%'}
      {...numberBounds(property)}
      decimalScale={editDecimals(property.propType, property.hints)}
      onKeyDown={handleKeyDown}
      disabled={isSaving}
      aria-label={property.name}
      // The editor opens on request, so it takes the focus with it.
      // eslint-disable-next-line jsx-a11y/no-autofocus
      autoFocus
    />
  )
}
