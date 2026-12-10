// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Re-export of the canonical RelativeTime from @iot/ui.
 *
 * The component lives in @iot/ui so atoms (e.g. AttributionLine) and the
 * consoles share one implementation and one Timestamp class identity. This
 * package's own files import it from here.
 */
export { RelativeTime } from '@iot/ui/shared/ui/relative-time'
