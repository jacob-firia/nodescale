// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The title shown whole is an option, off by default: a heading that does not
 * ask for it keeps its one line and its ellipsis.
 */
import { afterEach, describe, expect, test } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, renderWithProviders, screen } from '../test-utils/render'
import { PageHeading } from './page-heading'

afterEach(cleanup)

function heading(wrapTitle?: boolean) {
  renderWithProviders(
    <MemoryRouter>
      <PageHeading
        title="Shipping Office"
        adornment={<span>Online</span>}
        {...(wrapTitle === undefined ? {} : { wrapTitle })}
      />
    </MemoryRouter>
  )
  const title = screen.getByRole('heading', { name: 'Shipping Office' })
  return { title, row: title.parentElement! }
}

describe('PageHeading — wrapTitle', () => {
  test('off by default: one line, cut with an ellipsis', () => {
    const { title, row } = heading()

    expect(title.style.whiteSpace).toBe('nowrap')
    expect(title.style.textOverflow).toBe('ellipsis')
    expect(title.style.overflow).toBe('hidden')
    expect(row.style.getPropertyValue('--group-wrap')).toBe('nowrap')
  })

  test('false draws the same as leaving it out', () => {
    const off = heading(false)
    const offHtml = off.row.outerHTML
    cleanup()
    const unset = heading()

    expect(unset.row.outerHTML).toBe(offHtml)
  })

  test('on: the title wraps whole, and its row wraps', () => {
    const { title, row } = heading(true)

    expect(title.style.whiteSpace).toBe('')
    expect(title.style.textOverflow).toBe('')
    expect(title.style.overflowWrap).toBe('anywhere')
    expect(row.style.getPropertyValue('--group-wrap')).toBe('wrap')
  })
})
