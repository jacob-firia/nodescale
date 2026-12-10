// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { readFileSync } from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'
import { describe, expect, it } from 'vitest'

// The console draws copies of the project's logo, kept inside this package because the console
// image builds from the package alone, without the repository's docs/ folder. Each copy must stay
// the file the README's logo is drawn from.
const app = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const docsLogo = path.resolve(app, '../../../docs/assets/logo')

const COPIES: ReadonlyArray<readonly [copy: string, original: string]> = [
  ['src/assets/logo/mark.svg', 'mark.svg'],
  ['src/assets/logo/mark-small.svg', 'mark-small.svg'],
  ['public/favicon.svg', 'mark-small.svg'],
]

describe("the console's logo files", () => {
  it.each(COPIES)('%s is the same as docs/assets/logo/%s', (copy, original) => {
    expect(readFileSync(path.join(app, copy), 'utf8')).toBe(
      readFileSync(path.join(docsLogo, original), 'utf8')
    )
  })
})
