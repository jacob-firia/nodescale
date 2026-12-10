// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SiteMapLegend — a small legend panel listing the commissioned tag types
 * plus "Uncommissioned", each with a color swatch. Mounted inside the Leaflet
 * map container via createPortal so that `position: absolute; bottom: 24px;
 * left: 12px` is relative to the map element, not the page.
 *
 * The types are the ones the product's packs describe
 * (`WebPack.assetTagTypes`), in their order, then any other type a tag on the
 * map carries, so every marker's colour is in the legend.
 *
 * The legend is shown only while a marker is hovered (`visible` prop) and
 * fades in/out via a CSS transition to keep the idle map uncluttered.
 */

import { createPortal } from 'react-dom'
import { useMap } from './site-map-viewer-leaflet'
import cx from 'clsx'

import { legendRows } from './site-map-viewer-site-map-legend.vm'

import styles from './site-map-viewer-site-map-legend.module.css'

interface SiteMapLegendProps {
  visible: boolean
  /** The type of each tag on the map, null for an uncommissioned one. */
  mapTypes?: readonly (string | null)[]
}

export function SiteMapLegend({
  visible,
  mapTypes,
}: SiteMapLegendProps): React.ReactPortal | null {
  const map = useMap()
  const container = map.getContainer()
  const rows = legendRows(mapTypes)

  return createPortal(
    <div
      className={cx(styles.legend, visible && styles.legendVisible)}
      aria-hidden={!visible}
    >
      <div className={styles.legendTitle}>Tag Types</div>
      {rows.map(row => (
        <div key={row.key} className={styles.legendRow}>
          <span
            className={styles.legendSwatch}
            style={{ background: row.color }}
          />
          <span className={styles.legendLabel}>{row.label}</span>
        </div>
      ))}
    </div>,
    container
  )
}
