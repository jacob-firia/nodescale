// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { Button, TextInput } from '@mantine/core'

import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { signInAs, signOut } from '../test-utils/sign-in-as'
import { RoleFieldset } from './role-fieldset'

afterEach(() => {
  cleanup()
  signOut()
})

function SiteName() {
  return (
    <RoleFieldset operation="PUT /api/v1/gateway/site-name">
      <TextInput label="Site name" defaultValue="North field" />
      <Button type="submit">Save</Button>
    </RoleFieldset>
  )
}

describe('RoleFieldset', () => {
  it.each(['viewer'] as const)(
    'a %s reads the values but cannot change them, and is told which role can',
    role => {
      signInAs(role)
      renderWithProviders(<SiteName />)
      expect(screen.getByLabelText('Site name')).toBeDisabled()
      expect(screen.getByLabelText('Site name')).toHaveValue('North field')
      expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
      expect(screen.getByText(/need the operator role/)).toBeInTheDocument()
    }
  )

  it.each(['operator', 'owner'] as const)('an %s can change them, with no note', role => {
    signInAs(role)
    renderWithProviders(<SiteName />)
    expect(screen.getByLabelText('Site name')).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
    expect(screen.queryByText(/need the \w+ role/)).toBeNull()
  })
})
