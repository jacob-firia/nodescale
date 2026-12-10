// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect, beforeEach } from 'vitest'

import {
  clearModulePages,
  getModuleRoutes,
  hasConditionalModuleNavItems,
  registerModuleNavSection,
  registerModuleRoutes,
  visibleModuleNavSections,
} from './module-page-slots'
import { composeWebPack } from '../../app/compose-web-pack'
import type {
  NavContext,
  NavSection,
  NavSectionItem,
} from '../../device-registry/contract'

// Made-up ids throughout: the framework names no pack, product or protocol.
const runsAcme = (c: NavContext): boolean =>
  c.radios.some(r => r.radio === '2p4ghz' && r.protocol === 'acme')

const ACME_PAGE: NavSectionItem = {
  path: '/acme',
  label: 'Acme',
  visibleWhen: runsAcme,
}

const context = (protocol: string, isAdmin = false): NavContext => ({
  radios: [
    { radio: 'subghz', protocol: 'off' },
    { radio: '2p4ghz', protocol },
  ],
  isAdmin,
})

const FILTER = { ownPaths: [], isDev: false }

const ids = (sections: readonly NavSection[]): string[] =>
  sections.flatMap(s => s.items.map(i => i.path))

beforeEach(clearModulePages)

describe('module page slots', () => {
  test('nothing registered: no routes, no sections, no mesh read', () => {
    expect(getModuleRoutes()).toEqual([])
    expect(visibleModuleNavSections(context('acme'), FILTER)).toEqual([])
    expect(hasConditionalModuleNavItems()).toBe(false)
  })

  test('an item with visibleWhen false is hidden, and shows when the context changes', () => {
    registerModuleNavSection({ id: 'acme', items: [ACME_PAGE] })
    expect(hasConditionalModuleNavItems()).toBe(true)

    expect(visibleModuleNavSections(context('beta'), FILTER)).toEqual([])
    expect(ids(visibleModuleNavSections(context('acme'), FILTER))).toEqual([
      '/acme',
    ])
    expect(visibleModuleNavSections(context('off'), FILTER)).toEqual([])
  })

  test('visibleWhen reads isAdmin', () => {
    registerModuleNavSection({
      id: 'acme',
      items: [{ path: '/acme-admin', label: 'A', visibleWhen: c => c.isAdmin }],
    })
    expect(visibleModuleNavSections(context('acme'), FILTER)).toEqual([])
    expect(
      ids(visibleModuleNavSections(context('acme', true), FILTER))
    ).toEqual(['/acme-admin'])
  })

  test('an item without visibleWhen always shows', () => {
    registerModuleNavSection({
      id: 'acme',
      items: [{ path: '/acme', label: 'Acme' }],
    })
    expect(ids(visibleModuleNavSections(context('beta'), FILTER))).toEqual([
      '/acme',
    ])
  })

  test("an item on one of the app's own paths is a decoration, not a page", () => {
    registerModuleNavSection({
      id: 'acme',
      items: [
        { path: '/own', label: 'Own' },
        { path: '/acme', label: 'Acme' },
      ],
    })
    expect(
      ids(
        visibleModuleNavSections(context('acme'), {
          ...FILTER,
          ownPaths: ['/own'],
        })
      )
    ).toEqual(['/acme'])
  })

  test('a section left with no visible item is dropped', () => {
    registerModuleNavSection({ id: 'acme', label: 'Acme', items: [ACME_PAGE] })
    expect(visibleModuleNavSections(context('beta'), FILTER)).toEqual([])
  })

  test('devOnly items show only in a development build', () => {
    registerModuleNavSection({
      id: 'acme',
      items: [{ path: '/acme-dev', label: 'Dev', devOnly: true }],
    })
    expect(visibleModuleNavSections(context('acme'), FILTER)).toEqual([])
    expect(
      ids(visibleModuleNavSections(context('acme'), { ...FILTER, isDev: true }))
    ).toEqual(['/acme-dev'])
  })

  test('sections sort by order, and keep registration order within a tie', () => {
    const page = (path: string): NavSectionItem => ({ path, label: path })
    registerModuleNavSection({ id: 'late', order: 10, items: [page('/late')] })
    registerModuleNavSection({
      id: 'tie-1',
      items: [page('/tie-1'), page('/tie-1b')],
    })
    registerModuleNavSection({ id: 'tie-2', items: [page('/tie-2')] })
    registerModuleNavSection({
      id: 'early',
      order: -1,
      items: [page('/early')],
    })

    expect(ids(visibleModuleNavSections(context('acme'), FILTER))).toEqual([
      '/early',
      '/tie-1',
      '/tie-1b',
      '/tie-2',
      '/late',
    ])
  })

  test('registering again replaces, by section id and by pack id', () => {
    registerModuleNavSection({ id: 'acme', items: [ACME_PAGE] })
    registerModuleNavSection({
      id: 'acme',
      items: [{ path: '/acme-2', label: 'Acme 2' }],
    })
    registerModuleRoutes('acme', [{ path: '/acme' }])
    registerModuleRoutes('acme', [{ path: '/acme-2' }])

    expect(ids(visibleModuleNavSections(context('acme'), FILTER))).toEqual([
      '/acme-2',
    ])
    expect(getModuleRoutes().map(r => r.path)).toEqual(['/acme-2'])
  })

  test('routes come back in pack registration order', () => {
    registerModuleRoutes('acme', [{ path: '/acme' }, { path: '/acme/more' }])
    registerModuleRoutes('beta', [{ path: '/beta' }])
    expect(getModuleRoutes().map(r => r.path)).toEqual([
      '/acme',
      '/acme/more',
      '/beta',
    ])
  })
})

describe('composeWebPack and module pages', () => {
  test("registers a pack's routes and nav sections", () => {
    composeWebPack({
      id: 'acme',
      routes: [{ path: '/acme', element: null }],
      navSections: [{ id: 'acme', label: 'Acme', items: [ACME_PAGE] }],
    })
    expect(getModuleRoutes().map(r => r.path)).toEqual(['/acme'])
    expect(ids(visibleModuleNavSections(context('acme'), FILTER))).toEqual([
      '/acme',
    ])
  })

  test('a pack with neither contributes nothing', () => {
    composeWebPack({ id: 'acme' })
    expect(getModuleRoutes()).toEqual([])
    expect(visibleModuleNavSections(context('acme'), FILTER)).toEqual([])
  })
})
