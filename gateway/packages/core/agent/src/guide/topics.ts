// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The framework's guide topics: the Markdown files in this package's `guide/`
 * folder, each with front matter naming it, summarising it in one line and
 * saying its kind. The pack checker holds pack topics to the same format.
 */

import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export interface Topic {
  readonly name: string
  readonly summary: string
  readonly kind: 'guide' | 'operation' | null
  readonly body: string
}

/** `guide/` beside `src/` and `dist/`: this file is `src/guide/topics.ts` or `dist/guide/topics.js`. */
export const FRAMEWORK_GUIDE_DIR = join(
  dirname(fileURLToPath(import.meta.url)),
  '..',
  '..',
  'guide'
)

const FRONT_MATTER = /^---\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)([\s\S]*)$/
// The licence header a topic carries after its front matter is for the file, not the reader.
const SPDX_COMMENTS = /^(?:\s*<!--\s*SPDX-[^\n]*?-->[ \t]*\r?\n)+/

function scalar(raw: string): string {
  const value = raw.trim()
  if (
    value.length >= 2 &&
    (value[0] === '"' || value[0] === "'") &&
    value.endsWith(value[0])
  ) {
    return value.slice(1, -1)
  }
  return value
}

/** One topic from its file text, or null when its front matter lacks a name or summary. */
export function parseTopic(text: string): Topic | null {
  const match = FRONT_MATTER.exec(text)
  if (!match) return null
  const meta: Record<string, string> = {}
  for (const line of (match[1] ?? '').split(/\r?\n/)) {
    const colon = line.indexOf(':')
    if (colon > 0)
      meta[line.slice(0, colon).trim()] = scalar(line.slice(colon + 1))
  }
  const name = meta['name']
  const summary = meta['summary']
  if (!name || !summary) return null
  const kind =
    meta['kind'] === 'guide' || meta['kind'] === 'operation'
      ? meta['kind']
      : null
  return {
    name,
    summary,
    kind,
    body: (match[2] ?? '')
      .replace(/^\n+/, '')
      .replace(SPDX_COMMENTS, '')
      .replace(/^(\r?\n)+/, ''),
  }
}

export function frameworkTopics(dir: string = FRAMEWORK_GUIDE_DIR): Topic[] {
  return readdirSync(dir)
    .filter(file => file.endsWith('.md'))
    .sort()
    .map(file => parseTopic(readFileSync(join(dir, file), 'utf8')))
    .filter((topic): topic is Topic => topic !== null)
}

/** The `## ` headings of a topic body, in order. */
export function sections(body: string): string[] {
  return body
    .split('\n')
    .filter(line => line.startsWith('## '))
    .map(line => line.slice(3).trim())
}

/** One `## ` section of a topic body, heading included, matched without case; null when there is none. */
export function section(body: string, heading: string): string | null {
  const lines = body.split('\n')
  const want = heading.trim().toLowerCase()
  const start = lines.findIndex(
    line =>
      line.startsWith('## ') && line.slice(3).trim().toLowerCase() === want
  )
  if (start < 0) return null
  const end = lines.findIndex((line, i) => i > start && /^#{1,2} /.test(line))
  return lines
    .slice(start, end < 0 ? undefined : end)
    .join('\n')
    .trim()
}
