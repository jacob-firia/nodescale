// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * version-signal — pure deploy-detection helpers. Runs in the node
 * `unit` project (`*.test.ts`): the functions are regex / DOM-read only, with the
 * document injected as a lightweight mock so no jsdom is needed.
 */

import { describe, it, expect } from 'vitest'
import {
  getRunningEntryHash,
  parseEntryHash,
  shouldShowUpdateNotice,
} from './version-signal'

const BUILT_INDEX_HTML = `<!doctype html><html><head>
  <link rel="stylesheet" crossorigin href="./assets/index-C0Kyr13R.css">
  <script type="module" crossorigin src="./assets/index-BlJywC9k.js"></script>
</head><body><div id="root"></div></body></html>`

const DEV_INDEX_HTML = `<!doctype html><html><head>
  <script type="module" src="/@vite/client"></script>
  <script type="module" src="/src/main.tsx"></script>
</head><body><div id="root"></div></body></html>`

// A future build could emit a modulepreload <link> for an async index-* chunk BEFORE the
// entry <script>. The src="-anchored matcher must still pick the entry script, not the link.
const HTML_WITH_MODULEPRELOAD = `<!doctype html><html><head>
  <link rel="modulepreload" crossorigin href="./assets/index-PRELOAD0.js">
  <link rel="stylesheet" crossorigin href="./assets/index-C0Kyr13R.css">
  <script type="module" crossorigin src="./assets/index-ENTRY99.js"></script>
</head><body><div id="root"></div></body></html>`

/** Minimal Document stand-in: only querySelectorAll is exercised. */
function mockDoc(scriptSrcs: string[]): Document {
  return {
    querySelectorAll: () =>
      scriptSrcs.map(src => ({
        getAttribute: (name: string) => (name === 'src' ? src : null),
      })),
  } as unknown as Document
}

describe('parseEntryHash', () => {
  it('extracts the entry-chunk hash from a built index.html', () => {
    expect(parseEntryHash(BUILT_INDEX_HTML)).toBe('BlJywC9k')
  })

  it('ignores the hashed CSS asset (only matches the .js entry)', () => {
    expect(
      parseEntryHash('<link href="./assets/index-C0Kyr13R.css">')
    ).toBeNull()
  })

  it('picks the entry <script src>, ignoring a modulepreload <link href> index-* hash', () => {
    expect(parseEntryHash(HTML_WITH_MODULEPRELOAD)).toBe('ENTRY99')
  })

  it('returns null for the dev index.html (no hashed entry)', () => {
    expect(parseEntryHash(DEV_INDEX_HTML)).toBeNull()
  })

  it('returns null for empty / garbage input', () => {
    expect(parseEntryHash('')).toBeNull()
    expect(parseEntryHash('<html></html>')).toBeNull()
  })
})

describe('getRunningEntryHash', () => {
  it('reads the entry hash from the module script in the document', () => {
    expect(getRunningEntryHash(mockDoc(['./assets/index-XYZ123_-.js']))).toBe(
      'XYZ123_-'
    )
  })

  it('returns null when no module script has a hashed entry (dev)', () => {
    expect(
      getRunningEntryHash(mockDoc(['/@vite/client', '/src/main.tsx']))
    ).toBeNull()
  })

  it('returns null when there are no module scripts', () => {
    expect(getRunningEntryHash(mockDoc([]))).toBeNull()
  })
})

describe('shouldShowUpdateNotice', () => {
  const base = {
    runningHash: 'AAA',
    latestHash: 'BBB',
    updateInProgress: false,
    dismissedHash: null,
  }

  it('shows when a different build is live', () => {
    expect(shouldShowUpdateNotice(base)).toBe(true)
  })

  it('stays hidden when the build is unchanged', () => {
    expect(shouldShowUpdateNotice({ ...base, latestHash: 'AAA' })).toBe(false)
  })

  it('stays hidden during an operator-initiated update on this tab', () => {
    expect(shouldShowUpdateNotice({ ...base, updateInProgress: true })).toBe(
      false
    )
  })

  it('stays hidden once the operator dismissed this version', () => {
    expect(shouldShowUpdateNotice({ ...base, dismissedHash: 'BBB' })).toBe(
      false
    )
  })

  it('reappears when a newer build supersedes the dismissed one', () => {
    expect(
      shouldShowUpdateNotice({
        ...base,
        latestHash: 'CCC',
        dismissedHash: 'BBB',
      })
    ).toBe(true)
  })

  it('stays hidden in dev (no running hash)', () => {
    expect(shouldShowUpdateNotice({ ...base, runningHash: null })).toBe(false)
  })

  it('stays hidden when there is no signal yet (latest null)', () => {
    expect(shouldShowUpdateNotice({ ...base, latestHash: null })).toBe(false)
  })
})
