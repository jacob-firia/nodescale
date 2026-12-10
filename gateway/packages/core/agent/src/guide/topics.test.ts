// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { frameworkTopics, parseTopic, section, sections } from './topics.js'

describe('framework topics', () => {
  it("loads every topic in the package's guide folder", () => {
    const topics = frameworkTopics()
    expect(topics.map(t => t.name)).toEqual([
      'alarms',
      'commissioning',
      'firmware-updates',
      'fresh-values',
      'mesh-health',
      'reading-a-site',
      'working-with-an-operator',
      'writing-and-landing',
    ])
    for (const topic of topics) {
      expect(topic.summary.length, topic.name).toBeGreaterThan(20)
      expect(topic.body.startsWith('---'), topic.name).toBe(false)
      expect(topic.body.startsWith('<!--'), topic.name).toBe(false)
    }
  })

  it('reads front matter with quoted values and a missing kind', () => {
    expect(parseTopic('---\nname: x\nsummary: "a: b"\n---\n\nBody\n')).toEqual({
      name: 'x',
      summary: 'a: b',
      kind: null,
      body: 'Body\n',
    })
    expect(
      parseTopic(
        '---\nname: x\nsummary: y\n---\n<!-- SPDX-FileCopyrightText: A -->\n<!-- SPDX-License-Identifier: Apache-2.0 -->\n\n# Body\n'
      )?.body
    ).toBe('# Body\n')
    expect(parseTopic('no front matter')).toBeNull()
    expect(parseTopic('---\nname: x\n---\nbody')).toBeNull()
  })

  it('cuts one section out of a body', () => {
    const body = '# T\n\n## One\n\na\n\n## Two\n\nb\n### deeper\nc\n'
    expect(sections(body)).toEqual(['One', 'Two'])
    expect(section(body, 'two')).toBe('## Two\n\nb\n### deeper\nc')
    expect(section(body, 'three')).toBeNull()
  })
})
