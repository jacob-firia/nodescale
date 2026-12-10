// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The module pages to list in an app's rail, for this gateway as it is now.
 *
 * The console rail calls this beside its own entries. The context it builds
 * is the one every `visibleWhen` reads, so a module page appears and goes as
 * the gateway changes (a radio switched to another protocol, say) with no
 * reload.
 */
import { useMemo } from 'react'

import type { NavContext, NavSection } from '../../device-registry/contract'
import { isDevBuild } from '../config/dev-build'
import { useMeshes } from '../../entities/mesh/api/use-meshes'
import {
  hasConditionalModuleNavItems,
  visibleModuleNavSections,
} from './module-page-slots'

/**
 * The gateway state `visibleWhen` predicates read. Each app knows its user its
 * own way, so it passes `isAdmin`; the radios come from the mesh
 * configuration, read only while some registered item has a predicate.
 */
export function useNavContext(isAdmin: boolean): NavContext {
  const { data } = useMeshes({ enabled: hasConditionalModuleNavItems() })
  return useMemo(
    () => ({
      radios: (data?.meshes ?? []).map(m => ({
        radio: m.radio,
        protocol: m.protocol,
      })),
      isAdmin,
    }),
    [data, isAdmin]
  )
}

/**
 * The visible module sections, each with only its visible items. `ownPaths`
 * are the app's own rail entries: a module item on one of them decorates it
 * and is not listed again.
 */
export function useModuleNavSections({
  ownPaths,
  isAdmin,
}: {
  readonly ownPaths: readonly string[]
  readonly isAdmin: boolean
}): readonly NavSection[] {
  const context = useNavContext(isAdmin)
  return visibleModuleNavSections(context, {
    ownPaths,
    isDev: isDevBuild,
  })
}
