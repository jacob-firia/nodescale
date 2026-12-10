// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The display invariant over this package's source: anywhere a writable value
 * is rendered, `desired != reported` is visible. The sweep and its reasoning
 * are in `shared/test-utils/sync-status-sweep.ts`; every package that renders
 * twin values runs it over its own source with its own exemptions.
 */

import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  describeSyncStatusSweep,
  IS_THE_PRIMITIVE,
} from '../test-utils/sync-status-sweep'

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', '..')

describeSyncStatusSweep(
  SRC,
  new Map([
    ['shared/lib/sync-status.derive.ts', IS_THE_PRIMITIVE],
    [
      'console/device/properties/properties.rules.ts',
      'renders nothing: the edit form starts from the reported value, else ' +
        'the target, whatever their sync state',
    ],
    [
      'console/device/properties/use-property-edit.ts',
      'renders nothing: formats the edit-form seed and the two values the ' +
        'row and card display',
    ],
    [
      'console/device/properties/PropertyRow.tsx',
      'shows the pair rather than a verdict on it: Reported beside Target, ' +
        'with no sync chip, rollup or undo to derive a state for',
    ],
    [
      'console/device/properties/PropertyCard.tsx',
      'the phone layout of the same row, and exempt for the same reason',
    ],
    [
      'console/device/properties/FeatureSetSection.tsx',
      'reads no value: `reported` there names the Reported column’s width',
    ],
    [
      'console/device/settings-tab/SettingsTab.tsx',
      'shows the pair: the node’s value, and beside it the value on its way ' +
        'while the two differ, with no verdict on their sync state',
    ],
  ])
)
