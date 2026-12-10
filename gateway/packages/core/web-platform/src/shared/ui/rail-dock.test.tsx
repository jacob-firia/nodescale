// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { ActionIcon } from '@mantine/core'

import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { RailDock, railDockIconSize } from './rail-dock'

afterEach(cleanup)

const ACCOUNT = {
  username: 'alex.morgan',
  displayName: 'Alex Morgan',
  userRole: 'owner' as const,
  onLogout: () => {},
}

function theme(size: number | 'md' | 'lg') {
  return (
    <ActionIcon aria-label="Theme" size={size} data-size-given={String(size)}>
      T
    </ActionIcon>
  )
}

/** The dock's controls in the order a keyboard reaches them. */
function tabOrder(): string[] {
  return screen
    .getAllByRole('button')
    .map(b => b.getAttribute('aria-label') ?? '')
}

describe('RailDock', () => {
  it('open rail: account, theme, collapse, in one bordered dock', async () => {
    const onToggle = vi.fn()
    renderWithProviders(
      <RailDock account={ACCOUNT} renderTheme={theme} onToggleCollapse={onToggle} />
    )
    expect(tabOrder()).toEqual([
      'Alex Morgan, Owner',
      'Theme',
      'Collapse sidebar',
    ])
    expect(screen.getByLabelText('Theme')).toHaveAttribute('data-size-given', 'md')
    await userEvent.click(screen.getByLabelText('Collapse sidebar'))
    expect(onToggle).toHaveBeenCalledOnce()
  })

  it('collapsed rail: expand, theme, then the initial alone', () => {
    renderWithProviders(
      <RailDock
        account={ACCOUNT}
        layout="upright"
        renderTheme={theme}
        onToggleCollapse={() => {}}
      />
    )
    expect(tabOrder()).toEqual([
      'Expand sidebar',
      'Theme',
      'Alex Morgan, Owner',
    ])
    expect(
      screen.getByRole('button', { name: 'Alex Morgan, Owner' })
    ).toHaveTextContent(/^A$/)
  })

  it('phone drawer: account and a 44 px theme control, no collapse', () => {
    renderWithProviders(
      <RailDock
        account={ACCOUNT}
        layout="drawer"
        renderTheme={theme}
        onToggleCollapse={() => {}}
      />
    )
    expect(tabOrder()).toEqual(['Alex Morgan, Owner', 'Theme'])
    expect(screen.getByLabelText('Theme')).toHaveAttribute('data-size-given', '44')
  })

  it('stacks the account menu above the drawer it opens from', async () => {
    renderWithProviders(
      <RailDock account={ACCOUNT} layout="drawer" menuZIndex={1001} />
    )
    await userEvent.click(screen.getByRole('button', { name: 'Alex Morgan, Owner' }))
    const menu = await screen.findByRole('menu')
    expect(getComputedStyle(menu).zIndex).toBe('1001')
  })

  it('draws the collapse icon larger when the dock stands upright', () => {
    renderWithProviders(
      <RailDock account={ACCOUNT} layout="upright" onToggleCollapse={() => {}} />
    )
    const icon = screen.getByLabelText('Expand sidebar').querySelector('svg')
    expect(icon).toHaveAttribute('width', '20')
    cleanup()
    renderWithProviders(<RailDock account={ACCOUNT} onToggleCollapse={() => {}} />)
    const open = screen.getByLabelText('Collapse sidebar').querySelector('svg')
    expect(open).toHaveAttribute('width', '18')
  })

  it('gives each control size its icon size: 18 open, 20 upright, 24 in the drawer', () => {
    expect(railDockIconSize('md')).toBe(18)
    expect(railDockIconSize('lg')).toBe(20)
    expect(railDockIconSize(44)).toBe(24)
  })
})
