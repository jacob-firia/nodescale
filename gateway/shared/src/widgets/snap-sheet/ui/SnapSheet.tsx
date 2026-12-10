// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SnapSheet Component
 *
 * A mobile bottom sheet with Google Maps-style snap points.
 * Uses react-modal-sheet for smooth, physics-based animations.
 *
 * Features:
 * - Multiple snap points (peek, half, full)
 * - Smooth spring animations via motion library
 * - Map/content remains interactive in peek and half states
 * - Drag handle for intuitive interaction
 * - Mantine theme integration
 */

import { useEffect } from 'react'
import { Sheet } from 'react-modal-sheet'
import { Box, Text } from '@mantine/core'
import { IconGripHorizontal } from '@tabler/icons-react'

export interface SnapSheetProps {
  /** Whether the sheet is open */
  open: boolean
  /** Callback when sheet should close */
  onClose: () => void
  /**
   * @deprecated Ignored. react-modal-sheet v5 takes snap points as ascending
   * `[0..1]` fractions (0 = closed, 1 = fully open) with `initialSnap` as an
   * index, so a descending array (e.g. `[0.8, 0]`, `initialSnap: 0`) resolves
   * to the *closed* snap and opens the sheet off-screen below the viewport. The
   * sheet sizes via `detent` (content-height) and dismisses on drag / backdrop
   * tap; these props are accepted only so callers that pass them compile.
   */
  snapPoints?: number[]
  /** @deprecated Ignored — see `snapPoints`. */
  initialSnap?: number
  /** @deprecated Ignored — see `snapPoints`. */
  onSnap?: (index: number) => void
  /** Header content (title, etc.) */
  header?: React.ReactNode
  /**
   * Sheet title. Drawn when there is no `header`, and always the sheet's name:
   * with a title the sheet is a modal dialog (`role="dialog"`, `aria-modal`)
   * labelled by it, so a screen reader hears which panel opened.
   */
  title?: string
  /** Height constraint: 'full' (default) or 'content' (cap at content size) */
  detent?: 'full' | 'content'
  /** Footer content (pinned below scrollable area, always visible) */
  footer?: React.ReactNode
  /** Main content */
  children: React.ReactNode
}

export function SnapSheet({
  open,
  onClose,
  detent = 'content',
  header,
  title,
  footer,
  children,
}: SnapSheetProps): React.ReactElement {
  // react-modal-sheet v5: size the sheet via `detent` (content-height by default,
  // capped at the viewport) rather than snap points. The sheet opens to that
  // height and dismisses on drag-past-threshold or backdrop tap (onClose). The
  // snapPoints/initialSnap props are intentionally not forwarded — a
  // descending array opens the sheet at the closed snap (off-screen) under v5.
  // Escape closes the open sheet, as it closes any modal dialog; react-modal-sheet
  // dismisses only by drag or backdrop tap, which a keyboard cannot reach.
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <Sheet
      isOpen={open}
      onClose={onClose}
      detent={detent}
      style={{ zIndex: 9999 }}
    >
      <Sheet.Container
        {...(title
          ? { role: 'dialog', 'aria-modal': true, 'aria-label': title }
          : {})}
        style={{
          backgroundColor: 'var(--ct-color-surface-panel)',
          borderTopLeftRadius: 'var(--mantine-radius-lg)',
          borderTopRightRadius: 'var(--mantine-radius-lg)',
          boxShadow: '0 -4px 20px rgba(0, 0, 0, 0.3)',
        }}
      >
        <Sheet.Header
          style={{
            backgroundColor: 'var(--ct-color-surface-panel)',
            borderTopLeftRadius: 'var(--mantine-radius-lg)',
            borderTopRightRadius: 'var(--mantine-radius-lg)',
            paddingTop: 12,
            paddingBottom: 8,
          }}
        >
          {/* Drag handle */}
          <Box
            style={{
              display: 'flex',
              justifyContent: 'center',
              marginBottom: 8,
            }}
          >
            <IconGripHorizontal
              size={24}
              style={{
                color:
                  'light-dark(var(--mantine-color-gray-5), var(--mantine-color-dark-3))',
              }}
            />
          </Box>

          {/* Header content or title */}
          {header ??
            (title && (
              <Text
                fw={600}
                size="lg"
                style={{
                  padding: '0 16px',
                  color: 'var(--mantine-color-text)',
                }}
              >
                {title}
              </Text>
            ))}
        </Sheet.Header>

        <Sheet.Content
          style={{
            backgroundColor: 'var(--ct-color-surface-panel)',
            paddingBottom: footer
              ? 0
              : 'calc(16px + env(safe-area-inset-bottom, 0px))',
          }}
        >
          <Box p="md" style={{ overflow: 'auto', flex: 1 }}>
            {children}
          </Box>
          {footer && (
            <Box
              style={{
                flexShrink: 0,
                padding:
                  '12px 16px calc(12px + env(safe-area-inset-bottom, 0px))',
                backgroundColor: 'var(--ct-color-surface-panel)',
              }}
            >
              {footer}
            </Box>
          )}
        </Sheet.Content>
      </Sheet.Container>

      {/* With onTap react-modal-sheet draws the backdrop as a <button>, so it needs a name;
          tapping it closes the sheet, so it is named for that. */}
      <Sheet.Backdrop
        onTap={onClose}
        aria-label="Close"
        style={{
          backgroundColor: 'rgba(0, 0, 0, 0.4)',
        }}
      />
    </Sheet>
  )
}
