// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent docs (`docs/agents/`) against the code: the tools page names
 * every tool, operation and framework guide topic the core has, and nothing
 * else, so a verb added later must be documented. The facts API reference
 * (`docs/agents/facts-api.md`) is generated from the gateway's OpenAPI
 * snapshot: `pnpm exec vitest run -u src/docs.test.ts` rewrites it after the
 * snapshot changes. And no agent doc, guide topic or the plugin's skill uses
 * a word of a pack's domain: every `packs/<pack>/domain-words.txt` in this
 * tree, and in the parent folder's `packs/` when there is one (a repository
 * that includes this tree as a folder may keep its own packs beside it).
 * With no list anywhere, the check skips.
 */
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

import { frameworkTopics } from './guide/topics.js'
import { VERBS } from './server.js'
import { OPERATIONS } from './verbs/operations.js'

const ROOT = fileURLToPath(new URL('../../../../../', import.meta.url))
const DOCS = join(ROOT, 'docs', 'agents')

/** The backticked names in the first column of the table under `## <heading>`. */
export function tableNames(markdown: string, heading: string): string[] {
  const lines = markdown.split('\n')
  const start = lines.findIndex(l => l.trim() === `## ${heading}`)
  if (start < 0) return []
  const names: string[] = []
  for (const line of lines.slice(start + 1)) {
    if (line.startsWith('## ')) break
    const cell = /^\|\s*`([^`]+)`\s*\|/.exec(line)
    if (cell?.[1]) names.push(cell[1])
  }
  return names
}

/** A matcher for the listed words as whole words, with an s, es, ed or ing ending. */
export function domainMatcher(words: readonly string[]): RegExp {
  const escape = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const alternatives = words.map(w => w.split(' ').map(escape).join('\\s+'))
  return new RegExp(`\\b(?:${alternatives.join('|')})(?:s|es|ed|ing)?\\b`, 'i')
}

/** Every pack's domain-word list, in this tree and in an including repository's `packs/`. */
function domainWordFiles(): string[] {
  const parent = join(ROOT, '..')
  const roots = existsSync(join(parent, 'packs')) ? [ROOT, parent] : [ROOT]
  return roots.flatMap(root => {
    const packs = join(root, 'packs')
    if (!existsSync(packs)) return []
    return readdirSync(packs)
      .map(name => join(packs, name, 'domain-words.txt'))
      .filter(path => existsSync(path))
  })
}

function domainWords(): string[] {
  return domainWordFiles().flatMap(path =>
    readFileSync(path, 'utf8')
      .split('\n')
      .map(l => l.trim())
      .filter(l => l && !l.startsWith('#'))
  )
}

function markdownUnder(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return markdownUnder(path)
    return name.endsWith('.md') ? [path] : []
  })
}

const tools = readFileSync(join(DOCS, 'tools.md'), 'utf8')

type Schema = {
  readonly $ref?: string
  readonly type?: string
  readonly description?: string
  readonly enum?: readonly unknown[]
  readonly const?: unknown
  readonly format?: string
  readonly items?: Schema
  readonly anyOf?: readonly Schema[]
  readonly properties?: Record<string, Schema>
  readonly required?: readonly string[]
  readonly additionalProperties?: Schema | boolean
}
interface OpenApi {
  readonly paths: Record<
    string,
    Record<
      string,
      {
        readonly summary?: string
        readonly description?: string
        readonly parameters?: readonly {
          readonly name: string
          readonly in: string
          readonly required?: boolean
          readonly description?: string
          readonly schema?: Schema
        }[]
        readonly responses: Record<
          string,
          { readonly content?: Record<string, { readonly schema: Schema }> }
        >
      }
    >
  >
  readonly components: { readonly schemas: Record<string, Schema> }
}

const FACTS_PREFIX = '/api/v1/facts'

/** The markdown reference of the facts API, from an OpenAPI document. */
export function factsReference(api: OpenApi): string {
  const schemas = api.components.schemas
  const refName = (ref: string) => ref.split('/').pop() ?? ref
  const named: string[] = []
  const see = (name: string) => {
    if (!named.includes(name)) named.push(name)
  }
  const typeOf = (s: Schema | undefined): string => {
    if (!s) return 'any'
    if (s.$ref) {
      const name = refName(s.$ref)
      const target = schemas[name]
      if (target?.enum)
        return `${name} (one of ${target.enum.map(v => `\`${String(v)}\``).join(', ')})`
      see(name)
      return `[${name}](#${name.toLowerCase()})`
    }
    if (s.const !== undefined) return `\`${String(s.const)}\``
    if (s.anyOf) return s.anyOf.map(typeOf).join(' or ')
    if (s.enum)
      return `one of ${s.enum.map(v => `\`${String(v)}\``).join(', ')}`
    if (s.type === 'array') return `array of ${typeOf(s.items)}`
    if (s.type === 'object' && typeof s.additionalProperties === 'object') {
      return `map of name to ${typeOf(s.additionalProperties)}`
    }
    if (s.type === 'null') return 'null'
    return s.format ? `${s.type ?? 'any'} (${s.format})` : (s.type ?? 'any')
  }
  const cell = (text: string | undefined) =>
    (text ?? '').replace(/\s+/g, ' ').replace(/\|/g, '\\|').trim()

  const out: string[] = [
    '# The facts API',
    '',
    "<!-- Generated from the gateway's OpenAPI snapshot by the agent core's src/docs.test.ts; do not edit. -->",
    '',
    "What the agent tools read: one gateway's nodes, values, alarms and checklists, and the",
    'guide topics its packs ship. Each answer is `{"meta": ..., "data": ...}`; the tables',
    'describe `data`. A route needs a session of at least the viewer role.',
    '',
  ]
  const routes = Object.entries(api.paths)
    .filter(([path]) => path.startsWith(FACTS_PREFIX))
    .sort(([a], [b]) => a.localeCompare(b))
  for (const [path, methods] of routes) {
    for (const [method, op] of Object.entries(methods)) {
      out.push(`## ${method.toUpperCase()} \`${path}\``, '')
      if (op.description) out.push(op.description.trim(), '')
      const params = op.parameters ?? []
      if (params.length > 0) {
        out.push('| Parameter | In | Type | Description |', '|---|---|---|---|')
        for (const p of params) {
          out.push(
            `| \`${p.name}\`${p.required ? '' : ' (optional)'} | ${p.in} | ${typeOf(p.schema)} | ${cell(p.description)} |`
          )
        }
        out.push('')
      }
      const body = op.responses['200']?.content?.['application/json']?.schema
      const wrapper = body?.$ref ? schemas[refName(body.$ref)] : undefined
      out.push(`Returns: ${typeOf(wrapper?.properties?.['data'] ?? body)}`, '')
    }
  }
  out.push('## Types', '')
  for (let i = 0; i < named.length; i++) {
    const name = named[i] as string
    const s = schemas[name] ?? {}
    out.push(`### ${name}`, '')
    if (s.description) out.push(cell(s.description), '')
    const props = Object.entries(s.properties ?? {})
    if (props.length === 0) {
      out.push('An object whose fields are not described in the schema.', '')
      continue
    }
    out.push('| Field | Type | Description |', '|---|---|---|')
    for (const [field, f] of props) {
      const optional = s.required?.includes(field) ? '' : ' (optional)'
      out.push(
        `| \`${field}\`${optional} | ${typeOf(f)} | ${cell(f.description)} |`
      )
    }
    out.push('')
  }
  return out.join('\n')
}

describe('the facts API reference', () => {
  it('is generated from the OpenAPI snapshot', async () => {
    const api = JSON.parse(
      readFileSync(
        join(
          ROOT,
          'gateway',
          'gateway-server',
          'tests',
          'snapshots',
          'demo.openapi.json'
        ),
        'utf8'
      )
    ) as OpenApi
    await expect(factsReference(api)).toMatchFileSnapshot(
      join(DOCS, 'facts-api.md')
    )
  })
})

describe('the tools page', () => {
  it('names every tool the core registers, and no other', () => {
    expect([...tableNames(tools, 'Tools')].sort()).toEqual(
      VERBS.map(v => v.name).sort()
    )
  })

  it('names every operation invoke runs, and no other', () => {
    expect([...tableNames(tools, 'Operations')].sort()).toEqual(
      OPERATIONS.map(o => o.name).sort()
    )
  })

  it('names every framework guide topic, and no other', () => {
    expect([...tableNames(tools, 'Guide topics')].sort()).toEqual(
      frameworkTopics()
        .map(t => t.name)
        .sort()
    )
  })

  it('reads only the table under its own heading', () => {
    const md = '## A\n\n| `x` | 1 |\n\n## B\n\n| `y` | 2 |\n| z | 3 |\n'
    expect(tableNames(md, 'A')).toEqual(['x'])
    expect(tableNames(md, 'B')).toEqual(['y'])
    expect(tableNames(md, 'C')).toEqual([])
  })
})

describe("the agent docs, guide and plugin skill use the framework's words", () => {
  const words = domainWords()
  const match = domainMatcher(words)
  const files = [
    ...markdownUnder(DOCS),
    ...markdownUnder(
      join(ROOT, 'gateway', 'packages', 'core', 'agent', 'guide')
    ),
    ...markdownUnder(join(ROOT, 'agent-plugin')),
  ]

  it('covers the docs, the guide and the plugin', () => {
    expect(
      files.some(f => f.endsWith(join('docs', 'agents', 'hooks.md')))
    ).toBe(true)
    expect(files.some(f => f.endsWith('SKILL.md'))).toBe(true)
  })

  it
    .skipIf(words.length === 0)
    .each(files.map(f => [f.slice(ROOT.length)] as const))(
    '%s has no domain word',
    rel => {
      const text = readFileSync(join(ROOT, rel), 'utf8')
      expect(match.exec(text)?.[0] ?? null).toBeNull()
    }
  )

  it('matches whole words and their endings only', () => {
    const m = domainMatcher(['widget', 'gear box'])
    expect(m.test('two widgets')).toBe(true)
    expect(m.test('a gear  box')).toBe(true)
    expect(m.test('widgetry')).toBe(false)
  })
})
