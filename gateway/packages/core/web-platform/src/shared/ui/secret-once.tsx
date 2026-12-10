// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Fragment, useEffect, useRef, useState, type ReactElement, type ReactNode, type RefObject } from 'react'
import { ActionIcon, Code, Group, Stack, Text, Tooltip, useMatches } from '@mantine/core'
import { IconCheck, IconCopy } from '@tabler/icons-react'

export type CopyOutcome = 'copied' | 'manual'

/** What the copy button says after a copy that could not reach the clipboard. */
export const MANUAL_COPY_HINT = 'Press Ctrl+C (⌘C on a Mac) to copy'

function selectContents(el: HTMLElement): void {
  const selection = window.getSelection()
  if (!selection) return
  const range = document.createRange()
  range.selectNodeContents(el)
  selection.removeAllRanges()
  selection.addRange(range)
}

/**
 * Copy `text`, shown in `el`. A gateway's console is served over plain http on the LAN, where
 * the browser offers no clipboard API (it needs a secure context), so this falls back to
 * selecting the shown text and asking the browser to copy the selection. When that is refused
 * too, the text is left selected and the caller tells the person to press the copy keys.
 */
export async function copySecret(text: string, el: HTMLElement | null): Promise<CopyOutcome> {
  // A browser offers the clipboard API only in a secure context, so its presence is the test.
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return 'copied'
    } catch {
      // Refused (no permission, document not focused): fall through to the selection.
    }
  }
  if (!el) return 'manual'
  selectContents(el)
  let ok = false
  try {
    ok = typeof document.execCommand === 'function' && document.execCommand('copy')
  } catch {
    ok = false
  }
  if (ok) {
    window.getSelection()?.removeAllRanges()
    return 'copied'
  }
  selectContents(el)
  return 'manual'
}

/**
 * The words of a pasted line: short ones never break; a long one (a token) breaks anywhere. The
 * space between two words stays outside both, since a space inside a no-wrap word is no place to
 * break and the line would run past its box.
 */
function LineWords({ value }: { readonly value: string }): ReactElement {
  const words = value.split(' ')
  return (
    <>
      {words.map((w, i) => (
        <Fragment key={i}>
          {i > 0 && ' '}
          <span style={w.length > 40 ? { wordBreak: 'break-all' } : { whiteSpace: 'nowrap' }}>{w}</span>
        </Fragment>
      ))}
    </>
  )
}

interface SecretOnceProps {
  readonly value: string
  /** What is copied, for the button's name: "Copy <label>". */
  readonly label: string
  /**
   * `code`: a one-time code, large, in a box. `line`: a command line to paste, small, wrapping.
   * `field`: a value under a visible label (`title`), plain mono text.
   */
  readonly variant: 'code' | 'line' | 'field'
  /** The visible heading above a `field`. */
  readonly title?: ReactNode
  /** The "shown only now" sentence under the secret, when the screen has one. */
  readonly note?: ReactNode
}

/**
 * A secret the gateway shows once: a one-time code or a line to paste. It wraps rather than
 * scrolling the page sideways, and its Copy works on a plain-http LAN address too.
 */
export function SecretOnce({ value, label, variant, note, title }: SecretOnceProps): ReactElement {
  const textRef = useRef<HTMLElement>(null)
  const [outcome, setOutcome] = useState<CopyOutcome | null>(null)
  useEffect(() => {
    if (outcome !== 'copied') return
    const t = setTimeout(() => setOutcome(null), 2000)
    return () => clearTimeout(t)
  }, [outcome])

  // A one-time code is read aloud or typed from the screen, so it never wraps; it steps down a
  // size on a phone to fit there.
  const codeSize = useMatches({ base: 22, sm: 26 })
  const copied = outcome === 'copied'
  const button = (
    <Tooltip label={copied ? 'Copied' : 'Copy'} withArrow>
      <ActionIcon
        variant="subtle"
        color={copied ? 'teal' : 'gray'}
        size="lg"
        aria-label={`Copy ${label}`}
        onClick={() => void copySecret(value, textRef.current).then(setOutcome)}
      >
        {copied ? <IconCheck size={18} /> : <IconCopy size={18} />}
      </ActionIcon>
    </Tooltip>
  )

  return (
    <Stack gap={variant === 'field' ? 4 : 'xs'} data-secret-once={variant}>
      {variant === 'code' ? (
        <Group
          gap="xs"
          wrap="nowrap"
          style={{
            padding: 'var(--mantine-spacing-sm) var(--mantine-spacing-xs) var(--mantine-spacing-sm) var(--mantine-spacing-md)',
            border: '1px solid var(--ct-color-border-panel)',
            borderRadius: 'var(--mantine-radius-sm)',
            backgroundColor: 'var(--ct-color-surface-app)',
          }}
        >
          <Text
            ref={textRef as RefObject<HTMLParagraphElement>}
            size="xl"
            data-ph-mask
            style={{
              fontFamily: 'var(--mantine-font-family-monospace)',
              flex: 1,
              minWidth: 0,
              fontWeight: 600,
              letterSpacing: '0.06em',
              whiteSpace: 'nowrap',
              fontSize: codeSize,
            }}
          >
            {value}
          </Text>
          {button}
        </Group>
      ) : variant === 'field' ? (
        <Stack gap={4}>
          {title && (
            <Text size="sm" fw={500}>
              {title}
            </Text>
          )}
          {/* Centred on the value: the button is taller than one line of it, so a top-aligned
              button sits low against a one-line address. */}
          <Group gap="xs" wrap="nowrap" align="center">
            <Text
              ref={textRef as RefObject<HTMLParagraphElement>}
              ff="monospace"
              size="sm"
              style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}
              data-ph-mask
            >
              {value}
            </Text>
            {button}
          </Group>
        </Stack>
      ) : (
        <Group gap="xs" wrap="nowrap" align="flex-start">
          <Code
            ref={textRef as RefObject<HTMLPreElement>}
            block
            data-ph-mask
            style={{ flex: 1, minWidth: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', overflow: 'hidden', fontSize: 'var(--mantine-font-size-xs)' }}
          >
            <LineWords value={value} />
          </Code>
          {button}
        </Group>
      )}
      {outcome === 'manual' && (
        <Text size="sm" role="status">
          {MANUAL_COPY_HINT}
        </Text>
      )}
      {note && (
        <Text size="sm" c="dimmed">
          {note}
        </Text>
      )}
    </Stack>
  )
}
