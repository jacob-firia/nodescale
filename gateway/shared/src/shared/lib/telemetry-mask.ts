// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The attribute that marks an element's content as sensitive, for an app's
 * session recorder to mask.
 *
 * The console records nothing itself. An app that adds a session recorder
 * selects this attribute in its masking options, so every surface that shows a
 * token, credential or join string tags it once, here, whichever recorder the
 * app chooses.
 */
export const TELEMETRY_MASK_ATTR = 'data-ph-mask'

/** CSS selector form of {@link TELEMETRY_MASK_ATTR}, for a recorder's masking options. */
export const TELEMETRY_MASK_SELECTOR = `[${TELEMETRY_MASK_ATTR}]`
