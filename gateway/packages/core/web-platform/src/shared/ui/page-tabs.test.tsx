// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { IconActivity } from '@tabler/icons-react'

import userEvent from '@testing-library/user-event'

import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { PageTabs } from './page-tabs'

afterEach(() => cleanup())

const TABS = [
  { value: 'site', label: 'Site', icon: IconActivity },
  { value: 'mesh', label: 'Mesh' },
  { value: 'lan', label: 'LAN' },
] as const

describe('PageTabs', () => {
  it('gives every tab a mounted panel, so aria-controls names something real', () => {
    renderWithProviders(
      <PageTabs tabs={TABS} value="mesh" onChange={() => {}}>
        <p>Mesh content</p>
      </PageTabs>
    )
    for (const tab of screen.getAllByRole('tab')) {
      const id = tab.getAttribute('aria-controls')
      expect(id).toBeTruthy()
      expect(document.getElementById(id!)).not.toBeNull()
    }
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Mesh content')
  })

  it('reports the tab chosen', async () => {
    const onChange = vi.fn()
    renderWithProviders(
      <PageTabs tabs={TABS} value="site" onChange={onChange}>
        <p>Site</p>
      </PageTabs>
    )
    await userEvent.click(screen.getByRole('tab', { name: 'LAN' }))
    expect(onChange).toHaveBeenCalledWith('lan')
  })

  it('keeps the row on one line', () => {
    renderWithProviders(
      <PageTabs tabs={TABS} value="site" onChange={() => {}}>
        <p>Site</p>
      </PageTabs>
    )
    expect(screen.getByRole('tablist')).toHaveStyle({ flexWrap: 'nowrap' })
  })
  it('fades no edge when every tab fits', () => {
    renderWithProviders(
      <PageTabs tabs={TABS} value="site" onChange={() => {}}>
        <p>Site</p>
      </PageTabs>
    )
    const list = screen.getByRole('tablist')
    expect(list).not.toHaveAttribute('data-hidden-end')
    expect(list.style.maskImage).toBe('')
  })

  describe('on a row too narrow for its tabs', () => {
    // jsdom lays nothing out, so the row is given a width and each tab a place on it: four
    // tabs of 100 px in a 200 px row, each tab's box drawn where the row's scroll puts it.
    const WIDE = [...TABS, { value: 'wan', label: 'WAN' }] as const
    let tabWidth = 100
    let observed: (() => void) | undefined

    beforeEach(() => {
      tabWidth = 100
      vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(
        function (this: HTMLElement) {
          return this.getAttribute('role') === 'tablist' ? 200 : 0
        }
      )
      vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockImplementation(
        function (this: HTMLElement) {
          return this.getAttribute('role') === 'tablist'
            ? WIDE.length * tabWidth
            : 0
        }
      )
      vi.spyOn(
        HTMLElement.prototype,
        'getBoundingClientRect'
      ).mockImplementation(function (this: HTMLElement) {
        if (this.getAttribute('role') !== 'tab')
          return new DOMRect(0, 0, 200, 36)
        const list = this.closest<HTMLElement>('[role="tablist"]')!
        const index = Array.from(list.querySelectorAll('[role="tab"]')).indexOf(
          this
        )
        return new DOMRect(index * tabWidth - list.scrollLeft, 0, tabWidth, 36)
      })
      vi.stubGlobal(
        'ResizeObserver',
        class {
          constructor(callback: () => void) {
            observed = callback
          }
          observe() {}
          disconnect() {}
        }
      )
    })
    afterEach(() => {
      vi.restoreAllMocks()
      vi.unstubAllGlobals()
    })

    it('scrolls the active tab clear of the fade at the end it hides', () => {
      renderWithProviders(
        <PageTabs tabs={WIDE} value="lan" onChange={() => {}}>
          <p>LAN</p>
        </PageTabs>
      )
      const list = screen.getByRole('tablist')
      // LAN ends at 300 px; the row shows 200 px less the 32 px fade, so it scrolls 132 px.
      expect(list.scrollLeft).toBe(132)
      expect(list).toHaveAttribute('data-hidden-end')
      expect(list.style.scrollPaddingInline).toBe('32px')
    })

    it('scrolls again when the tabs widen after the first paint', () => {
      renderWithProviders(
        <PageTabs tabs={WIDE} value="lan" onChange={() => {}}>
          <p>LAN</p>
        </PageTabs>
      )
      const list = screen.getByRole('tablist')
      tabWidth = 110
      observed?.()
      // LAN now ends at 330 px.
      expect(list.scrollLeft).toBe(162)
    })
  })

  describe('on a phone', () => {
    beforeEach(() => {
      const real = window.matchMedia
      vi.stubGlobal('matchMedia', (query: string) =>
        query === '(max-width: 47.99em)'
          ? { ...real(query), matches: true, media: query }
          : real(query)
      )
    })
    afterEach(() => vi.unstubAllGlobals())

    const icons = () =>
      screen.getByRole('tablist').querySelectorAll('svg').length

    it('keeps the icons by default', () => {
      renderWithProviders(
        <PageTabs tabs={TABS} value="site" onChange={() => {}}>
          <p>Site</p>
        </PageTabs>
      )
      expect(icons()).toBe(1)
    })

    it('drops them for a row that fits only as words, and spreads the tabs', () => {
      renderWithProviders(
        <PageTabs
          tabs={TABS}
          value="site"
          onChange={() => {}}
          iconsOnPhone={false}
        >
          <p>Site</p>
        </PageTabs>
      )
      expect(icons()).toBe(0)
      expect(screen.getByRole('tablist')).toHaveAttribute('data-grow')
    })
  })
})
