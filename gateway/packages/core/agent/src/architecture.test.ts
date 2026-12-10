// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The core imports no host. A host (the gateway's agent host, a cloud, a
 * developer's process) depends on the core, never the other way, so the core
 * runs the same under each and can be published alone.
 */

import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

const SRC = join(import.meta.dirname, '.')
const ALLOWED = [/^\.\.?\//, /^node:/, /^@modelcontextprotocol\/sdk\//, /^zod$/]

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name)
    if (statSync(path).isDirectory())
      return name === 'testing' ? [] : sources(path)
    return name.endsWith('.ts') && !name.endsWith('.test.ts') ? [path] : []
  })
}

describe('architecture', () => {
  it('imports only its own files, Node, the MCP SDK and zod', () => {
    const offending: string[] = []
    for (const file of sources(SRC)) {
      for (const match of readFileSync(file, 'utf8').matchAll(
        /^\s*(?:import|export)\b[^'"]*?from\s+['"]([^'"]+)['"]/gm
      )) {
        const spec = match[1] as string
        if (!ALLOWED.some(rule => rule.test(spec)))
          offending.push(`${relative(SRC, file)}: ${spec}`)
      }
    }
    expect(offending).toEqual([])
  })
})
