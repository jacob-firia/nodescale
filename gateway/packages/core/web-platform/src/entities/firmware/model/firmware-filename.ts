// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware Filename Parsing
 *
 * Mirrors the backend patterns exactly so the UI can validate filenames at
 * file-pick time, before any upload bytes leave the browser.
 *
 * Backend source of truth:
 *   `gateway-server/src/core/firmware/constants/firmware_constants.py`
 *   FIRMWARE_FILENAME_PATTERN = r"^(?P<processor>[a-z0-9]+)-v(?P<major>\d+)_(?P<minor>\d+)\.gbl$"
 *   BUNDLE_FILENAME_PATTERN   = r"^(?P<app>[a-z0-9_]{1,23})-(?P<version>[A-Za-z0-9.+-]{1,15})\.fpk$"
 *   and a kind a pack registers, `<kind>-v<major>_<minor>.bin`
 *   (`src/core/firmware/rules/library_kinds.py`)
 *
 * Examples (a board whose packs list the image target `mainchip`):
 *   mainchip-v1_2.gbl      -> { processor: 'mainchip', version: '1.2' }
 *   mainchip-v10_0.gbl     -> { processor: 'mainchip', version: '10.0' }
 *   myapp-1.0.0.fpk        -> { processor: 'app', version: 'myapp@1.0.0' }
 *   board-v1_4.bin         -> { processor: 'board', version: '1.4' }
 *   Mainchip-v1_2.gbl      -> null (uppercase rejected)
 *   mainchip-v1.gbl        -> null (missing minor)
 *   mainchip-v1_4.bin      -> null (a served image target takes a .gbl)
 *
 * An application name is [a-z0-9_] (no '-'), so the first '-' separates it
 * from the version, which may itself carry '-'. The library names a bundle
 * "<app>@<version>", so that is the version this returns for one. A `.bin`
 * names a kind a pack registers, never a served target; the gateway refuses a
 * kind no pack registered.
 */

import {
  APP_PROCESSOR,
  imageTargets,
  isLibraryOnlyProcessor,
  type ServedTargets,
} from './firmware-processor'

const FIRMWARE_FILENAME_REGEX = /^([a-z0-9]+)-v(\d+)_(\d+)\.gbl$/
const BUNDLE_FILENAME_REGEX = /^([a-z0-9_]{1,23})-([A-Za-z0-9.+-]{1,15})\.fpk$/
const LIBRARY_FILENAME_REGEX = /^([a-z][a-z0-9]*)-v(\d+)_(\d+)\.bin$/

/**
 * The bundle file name the screens show as an example when the product names
 * none of its own. Neutral on purpose: the framework names no application, so
 * a product that ships bundles supplies its own (`FirmwareApiProvider`'s
 * `bundleExample` on the platform's screens).
 */
export const NEUTRAL_BUNDLE_EXAMPLE = 'myapp-1.0.0.fpk'

/** The image file name the screens show before they know the product's chips. */
export const NEUTRAL_IMAGE_EXAMPLE = 'chip-v1_0.gbl'

/** An image file name for the first image target served ("mainchip-v1_0.gbl"). */
export function imageFilenameExample(targets: ServedTargets): string {
  const first = imageTargets(targets)[0]
  return first ? `${first.id}-v1_0.gbl` : NEUTRAL_IMAGE_EXAMPLE
}

export type ParsedFirmwareFilename = {
  readonly processor: string
  readonly version: string
}

/**
 * A file name as the library files it. Given the served list, a `.bin` naming
 * one of its targets is refused (a target takes a `.gbl`); without it, only
 * one naming the bundles is.
 */
export function parseFirmwareFilename(
  filename: string,
  targets: ServedTargets = []
): ParsedFirmwareFilename | null {
  const gbl = FIRMWARE_FILENAME_REGEX.exec(filename)
  if (gbl) {
    return {
      processor: gbl[1]!,
      version: `${gbl[2]}.${gbl[3]}`,
    }
  }
  const bundle = BUNDLE_FILENAME_REGEX.exec(filename)
  if (bundle) {
    return {
      processor: APP_PROCESSOR,
      version: `${bundle[1]}@${bundle[2]}`,
    }
  }
  const library = LIBRARY_FILENAME_REGEX.exec(filename)
  if (library && isLibraryOnlyProcessor(library[1]!, targets)) {
    return {
      processor: library[1]!,
      version: `${library[2]}.${library[3]}`,
    }
  }
  return null
}

/**
 * Human-readable explanation when a filename fails the pattern, with the
 * product's example bundle name when it has one and an image name for its
 * first chip (`imageFilenameExample`) when the screen knows its chips.
 * Surfaced inline in the intake UI before any upload attempt — matches
 * the error the backend would otherwise return after a wasted round trip.
 */
export function describeFilenameError(
  filename: string,
  bundleExample: string = NEUTRAL_BUNDLE_EXAMPLE,
  imageExample: string = NEUTRAL_IMAGE_EXAMPLE
): string {
  const lower = filename.toLowerCase()
  if (lower.endsWith('.fpk')) {
    return `Bundle filename must be <app>-<version>.fpk, e.g. ${bundleExample} (an app name of a-z, 0-9 and _, up to 23; a version of up to 15 letters, digits and . + -). Got "${filename}".`
  }
  if (lower.endsWith('.bin')) {
    return `A .bin image must be named <kind>-v<major>_<minor>.bin, for a kind a pack adds to the library. Got "${filename}".`
  }
  if (!lower.endsWith('.gbl')) {
    const ext = filename.includes('.')
      ? filename.split('.').pop()
      : 'no extension'
    return `Expected a .gbl firmware image, a .fpk application bundle or a .bin image a pack adds (got ${ext}).`
  }
  return `Filename must match e.g. ${imageExample}. Got "${filename}".`
}
