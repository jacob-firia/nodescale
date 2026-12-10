#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The open console makes no request off the gateway unless its owner sets one.
 *
 * Fails on a hard-coded external font or map tile in the framework's web code
 * (gateway/apps/, gateway/packages/core/ and the packs' web code under
 * packs/): a font host (Google Fonts and the like), a tile URL template (`{z}`)
 * or a known tile host, or a CSS `url()` that fetches from another host. Each
 * one is a request every console page makes to the internet, which fails on
 * a site with no route out. A font is bundled instead; a map's base layer is
 * the product's setting
 * (`MapTileLayersProvider` in @iot/web-platform's site-map viewer).
 *
 *   node gateway/scripts/check-external-assets.mjs [--self-test]
 *
 * Tests are not scanned, and hosts under `.example`, `.test` and `localhost`
 * (reserved, RFC 2606 and RFC 6761) are allowed anywhere. A link a person
 * follows (documentation in a comment, an "open in maps" anchor) is not a
 * fetch and is not flagged. Exit 0 when clean; otherwise each finding is
 * printed with its file and line. --self-test runs the rules on built-in
 * examples, so a rule that stops firing is caught too.
 */
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

// The framework's root: gateway/scripts/ is two levels below it.
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')
const SCANNED = ['gateway/apps/', 'gateway/packages/core/', 'packs/']
const CODE = /\.(?:[cm]?[jt]sx?|css|scss|html)$/
const NOT_SHIPPED = [/\.test\.[cm]?[jt]sx?$/, /\/__tests__\//, /\/e2e\//, /\/test-utils\//, /\.stories\.[jt]sx?$/]

const FONT_HOSTS = [
  'fonts.googleapis.com',
  'fonts.gstatic.com',
  'use.typekit.net',
  'fonts.bunny.net',
  'fast.fonts.net',
]
const TILE_HOSTS = [
  'tile.openstreetmap.org',
  'arcgisonline.com',
  'basemaps.cartocdn.com',
  'api.mapbox.com',
  'tiles.stadiamaps.com',
  'tile.thunderforest.com',
]
const URL = /https?:\/\/([^/\s'"`)<>]+)[^\s'"`)<>]*/g
const CSS_URL = /url\(\s*['"]?(https?:\/\/[^'")\s]+)/g

function hostOf(text) {
  return text.replace(/^https?:\/\//, '').split(/[/:?#]/, 1)[0].replace(/^\{s\}\./, '').toLowerCase()
}

function reserved(host) {
  return host === 'localhost' || host.endsWith('.example') || host.endsWith('.test') || host.endsWith('.localhost')
}

function matches(host, list) {
  return list.some(h => host === h || host.endsWith(`.${h}`))
}

/** Findings in one file's text, as `[line, reason]`. */
export function findings(path, text) {
  if (NOT_SHIPPED.some(re => re.test(path))) return []
  const out = []
  text.split('\n').forEach((line, i) => {
    for (const m of line.matchAll(URL)) {
      const host = hostOf(m[0])
      if (reserved(host)) continue
      if (matches(host, FONT_HOSTS)) out.push([i + 1, `a font from ${host}: bundle it`])
      else if (m[0].includes('{z}') || matches(host, TILE_HOSTS))
        out.push([i + 1, `a map tile from ${host}: base layers are the product's setting`])
    }
    if (/\.s?css$/.test(path)) {
      for (const m of line.matchAll(CSS_URL)) {
        const host = hostOf(m[1])
        if (!reserved(host) && !matches(host, FONT_HOSTS))
          out.push([i + 1, `a stylesheet fetch from ${host}: bundle it`])
      }
    }
  })
  return out
}

function scan() {
  const files = execFileSync('git', ['-C', ROOT, 'ls-files', '--', ...SCANNED], { encoding: 'utf8' })
    .split('\n')
    .filter(f => CODE.test(f))
  const bad = []
  for (const f of files) {
    let text
    try {
      text = readFileSync(join(ROOT, f), 'utf8')
    } catch {
      continue // listed but not on disk (a deleted file not yet committed)
    }
    for (const [line, why] of findings(f, text)) bad.push(`${f}:${line}: ${why}`)
  }
  return bad
}

function selfTest() {
  const cases = [
    ['Google Fonts link', 'gateway/apps/x/index.html', '<link href="https://fonts.googleapis.com/css2?family=Inter" />', 1],
    ['font file', 'gateway/apps/x/src/a.css', "src: url('https://fonts.gstatic.com/s/inter.woff2')", 1],
    ['OSM tile template', 'gateway/packages/core/w/src/m.ts', "url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'", 1],
    ['Esri tile host', 'gateway/packages/core/w/src/m.ts', "const E = 'https://server.arcgisonline.com/ArcGIS/rest/services'", 1],
    ['any tile template', 'gateway/apps/x/src/m.ts', "'https://maps.acme.com/{z}/{x}/{y}.png'", 1],
    ['CSS fetch', 'gateway/apps/x/src/a.css', "@import url('https://cdn.acme.com/x.css');", 1],
    ['reserved host', 'gateway/packages/core/w/src/m.ts', "'https://tiles.example/{z}/{x}/{y}.png'", 0],
    ['a test', 'gateway/packages/core/w/src/m.test.tsx', "'https://tile.openstreetmap.org/{z}/{x}/{y}.png'", 0],
    ['documentation link', 'gateway/apps/x/src/a.ts', '// see https://github.com/chrysn/aiocoap/issues/212', 0],
    ['bundled font', 'gateway/apps/x/src/index.css', "src: url('../fonts/rajdhani600.woff2')", 0],
  ]
  let failed = 0
  for (const [name, path, text, want] of cases) {
    const got = findings(path, text).length
    if (got !== want) {
      console.error(`self-test: ${name}: ${got} finding(s), expected ${want}`)
      failed++
    }
  }
  if (failed) process.exit(1)
  console.log(`check-external-assets: self-test ok (${cases.length} cases)`)
}

if (process.argv.includes('--self-test')) {
  selfTest()
} else {
  const bad = scan()
  if (bad.length) {
    console.error(`check-external-assets: ${bad.length} request(s) off the gateway in the console's code:`)
    for (const b of bad) console.error(`  ${b}`)
    process.exit(1)
  }
  console.log(`check-external-assets: ok, nothing in ${SCANNED.join(' or ')} fetches from another host`)
}
