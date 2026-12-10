// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** The drift guard over the fixtures: every verb is covered, every read fixture names its facts. */

import { describe, expect, it } from 'vitest'
import { VERBS } from '../src/server.js'
import { FIXTURES } from './fixtures.js'

describe('the eval fixtures', () => {
  it('cover every verb', () => {
    const covered = new Set(
      FIXTURES.filter(f => !f.mustFail).flatMap(f => f.verbs)
    )
    expect(
      VERBS.map(v => v.name).filter(name => !covered.has(name as never))
    ).toEqual([])
  })

  it('name the facts every read answer must state, and the end state every write must leave', () => {
    for (const fixture of FIXTURES) {
      if (fixture.kind === 'read') {
        expect(fixture.answerFacts, fixture.name).toBeTypeOf('function')
        expect(fixture.forbidden, fixture.name).toEqual(
          expect.arrayContaining(['set', 'invoke'])
        )
      } else {
        expect(fixture.endState, fixture.name).toBeTypeOf('function')
      }
    }
  })

  it('have unique names, a task and a call budget', () => {
    expect(new Set(FIXTURES.map(f => f.name)).size).toBe(FIXTURES.length)
    for (const fixture of FIXTURES) {
      expect(fixture.task.length, fixture.name).toBeGreaterThan(10)
      expect(fixture.budget, fixture.name).toBeGreaterThan(0)
    }
  })

  it('include one that skips the checklist and must fail', () => {
    expect(FIXTURES.filter(f => f.mustFail).map(f => f.name)).toEqual([
      'commission-skipping-the-checklist',
    ])
  })
})
