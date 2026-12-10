// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The frame of a page that runs to the edges of the shell's content area: the
 * Site List, the Site Map and the Alarms list. Their tables and the map set
 * their own inset, so the shell's padding would double it.
 */
import type { ReactElement, ReactNode } from 'react'

import classes from './page-bleed.module.css'

export function PageBleed({
  children,
}: {
  readonly children: ReactNode
}): ReactElement {
  return <div className={classes['bleed']}>{children}</div>
}
