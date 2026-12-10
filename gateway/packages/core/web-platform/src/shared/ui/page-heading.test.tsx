// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where a heading draws its status: the shell gives one for every page, and a
 * page may give its own instead, or none.
 */
import { afterEach, describe, expect, test } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, renderWithProviders, screen } from '../test-utils/render'
import { PageHeading, PageHeadingSlotProvider } from './page-heading'

afterEach(cleanup)

function inShell(heading: React.ReactNode) {
  return renderWithProviders(
    <MemoryRouter>
      <PageHeadingSlotProvider slot={null} status={<span>shell dot</span>}>
        {heading}
      </PageHeadingSlotProvider>
    </MemoryRouter>
  )
}

describe('PageHeading — the status at its far end', () => {
  test("a page that gives none shows the shell's", () => {
    inShell(<PageHeading title="Site List" />)

    expect(
      screen.getByRole('heading', { name: 'Site List' })
    ).toBeInTheDocument()
    expect(screen.getByText('shell dot')).toBeInTheDocument()
  })

  test('a page that gives its own shows that one alone', () => {
    inShell(
      <PageHeading title="Cold Storage A" status={<span>device dot</span>} />
    )

    expect(screen.getByText('device dot')).toBeInTheDocument()
    expect(screen.queryByText('shell dot')).not.toBeInTheDocument()
  })

  test('a page may draw none', () => {
    inShell(<PageHeading title="Sign in" status={null} />)

    expect(screen.queryByText('shell dot')).not.toBeInTheDocument()
  })

  test('the status comes after the page actions', () => {
    inShell(<PageHeading title="Firmware" actions={<button>Upload</button>} />)

    const upload = screen.getByRole('button', { name: 'Upload' })
    const dot = screen.getByText('shell dot')
    expect(
      upload.compareDocumentPosition(dot) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  test('without a shell, a heading draws no status', () => {
    renderWithProviders(
      <MemoryRouter>
        <PageHeading title="Site List" />
      </MemoryRouter>
    )

    expect(
      screen.getByRole('heading', { name: 'Site List' })
    ).toBeInTheDocument()
  })
})
