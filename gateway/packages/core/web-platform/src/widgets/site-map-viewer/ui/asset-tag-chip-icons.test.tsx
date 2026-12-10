// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  getSingleAnchorTagDivIcon,
  getTriangulatedTagDivIcon,
} from './asset-tag-chip-icons'

describe('getTriangulatedTagDivIcon — cache', () => {
  it('returns the same DivIcon instance for repeated calls with the same type', () => {
    const a = getTriangulatedTagDivIcon('survey')
    const b = getTriangulatedTagDivIcon('survey')
    expect(a).toBe(b)
  })

  it('returns different DivIcon instances for different types', () => {
    const survey = getTriangulatedTagDivIcon('survey')
    const inspection = getTriangulatedTagDivIcon('inspection')
    expect(survey).not.toBe(inspection)
  })

  it('treats null (uncommissioned) as its own cache key', () => {
    const uncommissioned = getTriangulatedTagDivIcon(null)
    const survey = getTriangulatedTagDivIcon('survey')
    expect(uncommissioned).not.toBe(survey)
  })

  it('returns the same uncommissioned icon for undefined and null', () => {
    const implicit = getTriangulatedTagDivIcon()
    const explicit = getTriangulatedTagDivIcon(null)
    expect(implicit).toBe(explicit)
  })
})

describe('getSingleAnchorTagDivIcon — cache', () => {
  it('returns the same DivIcon instance for repeated calls with the same type', () => {
    const a = getSingleAnchorTagDivIcon('locate')
    const b = getSingleAnchorTagDivIcon('locate')
    expect(a).toBe(b)
  })

  it('returns different DivIcon instances for different types', () => {
    const locate = getSingleAnchorTagDivIcon('locate')
    const inspection = getSingleAnchorTagDivIcon('inspection')
    expect(locate).not.toBe(inspection)
  })

  it('single-anchor and triangulated are separate caches for the same type', () => {
    const single = getSingleAnchorTagDivIcon('survey')
    const tri = getTriangulatedTagDivIcon('survey')
    expect(single).not.toBe(tri)
  })
})
