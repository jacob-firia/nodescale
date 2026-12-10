// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ComponentType,
  type CSSProperties,
  type ReactElement,
  type ReactNode,
} from 'react'
import { Tabs, type MantineSpacing } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'

export interface PageTab<V extends string> {
  readonly value: V
  readonly label: string
  readonly icon?: ComponentType<{ size?: number }>
}

interface PageTabsProps<V extends string> {
  readonly tabs: readonly PageTab<V>[]
  readonly value: V
  readonly onChange: (value: V) => void
  /** The active tab's content. */
  readonly children: ReactNode
  /** Space between the tab row and the content. */
  readonly gap?: MantineSpacing
  /**
   * Draw the tabs' icons on a phone too. A row whose labels only fit a phone without their icons
   * (four tabs) passes false, so every tab stays in view rather than one scrolling off the edge;
   * the tabs then share the row's width.
   */
  readonly iconsOnPhone?: boolean
}

/** The edge a scrolled row hides tabs past fades out, so a hidden tab reads as there to scroll to. */
const FADE = 32

/**
 * One row: the tabs stay on a line and scroll sideways when a phone is too narrow for them. The
 * scroll padding keeps a tab the browser scrolls to (one focused from the keyboard) clear of the
 * fades.
 */
const LIST_STYLE: CSSProperties = {
  flexWrap: 'nowrap',
  overflowX: 'auto',
  overflowY: 'hidden',
  scrollbarWidth: 'none',
  scrollPaddingInline: FADE,
}

function fadeMask(start: boolean, end: boolean): CSSProperties {
  if (!start && !end) return {}
  const mask = `linear-gradient(to right, ${start ? `transparent, black ${FADE}px` : 'black'}, ${end ? `black calc(100% - ${FADE}px), transparent` : 'black'})`
  return { maskImage: mask, WebkitMaskImage: mask }
}

const SELECTED = '[role="tab"][aria-selected="true"]'

/**
 * Which ends of a scrollable row have tabs past them; the active tab is kept clear of the fades.
 * The active tab is measured on screen, and again whenever it or the row changes size (a web
 * font arriving after the first paint widens every tab), so its underline never runs under a fade.
 */
function useHiddenEdges(
  active: string
): [(el: HTMLDivElement | null) => void, { start: boolean; end: boolean }] {
  const [edges, setEdges] = useState({ start: false, end: false })
  const node = useRef<HTMLDivElement | null>(null)
  const measure = useCallback(() => {
    const el = node.current
    if (!el) return
    const start = el.scrollLeft > 1
    const end = el.scrollLeft + el.clientWidth < el.scrollWidth - 1
    setEdges(was =>
      was.start === start && was.end === end ? was : { start, end }
    )
  }, [])
  const keepActiveClear = useCallback(() => {
    const el = node.current
    const tab = el?.querySelector<HTMLElement>(SELECTED)
    if (el && tab && el.scrollWidth > el.clientWidth) {
      const left =
        tab.getBoundingClientRect().left -
        el.getBoundingClientRect().left -
        el.clientLeft +
        el.scrollLeft
      const right = left + tab.getBoundingClientRect().width
      if (right > el.scrollLeft + el.clientWidth - FADE)
        el.scrollLeft = right - el.clientWidth + FADE
      else if (left < el.scrollLeft + FADE)
        el.scrollLeft = Math.max(0, left - FADE)
    }
    measure()
  }, [measure])
  const ref = useCallback(
    (el: HTMLDivElement | null) => {
      node.current?.removeEventListener('scroll', measure)
      node.current = el
      el?.addEventListener('scroll', measure, { passive: true })
      measure()
    },
    [measure]
  )
  useEffect(() => {
    keepActiveClear()
    const el = node.current
    if (typeof ResizeObserver === 'undefined' || !el) return
    const observer = new ResizeObserver(keepActiveClear)
    observer.observe(el)
    const tab = el.querySelector<HTMLElement>(SELECTED)
    if (tab) observer.observe(tab)
    return () => observer.disconnect()
  }, [active, keepActiveClear])
  return [ref, edges]
}
const TAB_STYLE: CSSProperties = { flexShrink: 0 }

/**
 * A page's tabs, each with its panel mounted, the active one holding the content.
 *
 * Mantine's tab always names its panel in `aria-controls`; a page that renders its content beside
 * the tabs leaves every tab pointing at a panel that does not exist, which assistive technology
 * reports as broken. Here each tab has its panel, so the reference is real. The row never wraps:
 * at phone width a wrapped row puts the active underline between the two lines. When the row is
 * wider than the screen it scrolls, and the edge with tabs past it fades out.
 */
export function PageTabs<V extends string>({
  tabs,
  value,
  onChange,
  children,
  gap = 'md',
  iconsOnPhone = true,
}: PageTabsProps<V>): ReactElement {
  const [listRef, edges] = useHiddenEdges(value)
  const phone = useMediaQuery('(max-width: 47.99em)') ?? false
  const withIcons = iconsOnPhone || !phone
  return (
    <Tabs
      value={value}
      onChange={next => {
        if (next) onChange(next as V)
      }}
    >
      <Tabs.List
        ref={listRef}
        grow={!withIcons}
        style={{ ...LIST_STYLE, ...fadeMask(edges.start, edges.end) }}
        data-hidden-start={edges.start || undefined}
        data-hidden-end={edges.end || undefined}
      >
        {tabs.map(t => (
          <Tabs.Tab
            key={t.value}
            value={t.value}
            leftSection={t.icon && withIcons ? <t.icon size={16} /> : undefined}
            style={TAB_STYLE}
          >
            {t.label}
          </Tabs.Tab>
        ))}
      </Tabs.List>
      {tabs.map(t => (
        <Tabs.Panel key={t.value} value={t.value} pt={gap}>
          {t.value === value ? children : null}
        </Tabs.Panel>
      ))}
    </Tabs>
  )
}
