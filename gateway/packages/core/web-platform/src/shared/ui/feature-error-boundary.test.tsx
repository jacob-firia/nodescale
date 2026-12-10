// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * FeatureErrorBoundary — defense-in-depth chunk-load recovery.
 * Catches a chunk error thrown during render of an already-loaded page
 * (e.g. a lazy import nested inside the page), offering a cloud-safe Reload.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '../test-utils/render'
import { FeatureErrorBoundary } from './feature-error-boundary'

const { mockReloadApp } = vi.hoisted(() => ({ mockReloadApp: vi.fn() }))

vi.mock('../lib/reload-app', async importActual => {
  const actual = await importActual<typeof import('../lib/reload-app')>()
  return { ...actual, reloadApp: mockReloadApp }
})

const CHUNK_ERROR = new Error('error loading dynamically imported module')

function Bomb({ error }: { error: Error }): never {
  throw error
}

let consoleErr: ReturnType<typeof vi.spyOn>

beforeEach(() => {
  consoleErr = vi.spyOn(console, 'error').mockImplementation(() => {})
})

afterEach(() => {
  consoleErr.mockRestore()
  cleanup()
  vi.clearAllMocks()
})

describe('FeatureErrorBoundary', () => {
  it('renders children when there is no error', () => {
    renderWithProviders(
      <FeatureErrorBoundary>
        <div>safe content</div>
      </FeatureErrorBoundary>
    )
    expect(screen.getByText('safe content')).toBeInTheDocument()
  })

  it('offers a Reload action on a chunk-load error', async () => {
    const user = userEvent.setup()
    renderWithProviders(
      <FeatureErrorBoundary>
        <Bomb error={CHUNK_ERROR} />
      </FeatureErrorBoundary>
    )
    expect(screen.getByText('A newer version is available')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Reload' }))
    expect(mockReloadApp).toHaveBeenCalledTimes(1)
  })

  it('keeps the Try again path for non-chunk errors', () => {
    renderWithProviders(
      <FeatureErrorBoundary>
        <Bomb error={new Error('nope')} />
      </FeatureErrorBoundary>
    )
    expect(
      screen.getByRole('button', { name: 'Try again' })
    ).toBeInTheDocument()
    expect(screen.getByText('nope')).toBeInTheDocument()
  })
})
