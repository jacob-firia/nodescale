// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactElement,
} from 'react'
import { Button, Group, Stack, Text, Tooltip } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconTrash } from '@tabler/icons-react'
import { parseAnsiSegments } from '../../../shared/lib'

import { commandErrorLine, useSendCommand } from '../device-commands'
import styles from './terminal-view.module.css'
import {
  QUICK_COMMANDS,
  normalizeOutput,
  pushHistory,
  stepHistory,
  terminalBanner,
} from './terminal.rules'

const classes = styles as Readonly<
  Record<
    | 'terminal'
    | 'header'
    | 'headerLeft'
    | 'title'
    | 'dot'
    | 'online'
    | 'offline'
    | 'output'
    | 'command'
    | 'response'
    | 'highlight'
    | 'error'
    | 'duration'
    | 'inputArea'
    | 'prompt'
    | 'input',
    string
  >
>

type TerminalEntry =
  | { readonly kind: 'command'; readonly text: string }
  | {
      readonly kind: 'response'
      readonly text: string
      readonly durationMs: number
    }
  | { readonly kind: 'error'; readonly text: string }

export interface TerminalViewProps {
  readonly deviceId: string
  readonly deviceName: string
  readonly macAddress: string
  /** The gateway's online verdict; the input is off while it says offline. */
  readonly isOnline: boolean
  /** The gateway's hostname for the opening line, when known. */
  readonly gateway?: string | null
}

/**
 * The node's firmware command line, through the gateway. Follows the product
 * gateway web app's terminal view, with the connection in words in the title
 * bar, an opening banner that says what the terminal reaches and how to start,
 * and the commands this firmware is asked most, named in words.
 */
export function TerminalView({
  deviceId,
  deviceName,
  macAddress,
  isOnline,
  gateway = null,
}: TerminalViewProps): ReactElement {
  // A phone's title bar has room for the device's name, not its node id too.
  const phone = useMediaQuery('(max-width: 47.99em)') ?? false
  const [entries, setEntries] = useState<TerminalEntry[]>([])
  const [history, setHistory] = useState<string[]>([])
  const [historyIndex, setHistoryIndex] = useState(-1)
  const [input, setInput] = useState('')
  const outputRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const send = useSendCommand(deviceId)
  const busy = send.isPending

  // Keep the newest output in view.
  useEffect(() => {
    const el = outputRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [entries, busy])

  // Back to the prompt once a command finishes (and on mount).
  useEffect(() => {
    if (!busy) inputRef.current?.focus()
  }, [busy])

  const run = useCallback(
    (raw: string) => {
      const command = raw.trim()
      if (!command || busy) return
      setEntries(prev => [...prev, { kind: 'command', text: command }])
      setHistory(prev => pushHistory(prev, command))
      setHistoryIndex(-1)
      setInput('')
      send.mutate(command, {
        onSuccess: data =>
          setEntries(prev => [
            ...prev,
            data.output
              ? {
                  kind: 'response',
                  text: data.output,
                  durationMs: data.durationMs,
                }
              : { kind: 'error', text: '(no response from device)' },
          ]),
        onError: error =>
          setEntries(prev => [
            ...prev,
            { kind: 'error', text: commandErrorLine(error) },
          ]),
      })
    },
    [busy, send]
  )

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      run(input)
      return
    }
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
    e.preventDefault()
    const step = stepHistory(
      history,
      historyIndex,
      e.key === 'ArrowUp' ? 'up' : 'down'
    )
    if (step) {
      setHistoryIndex(step.index)
      setInput(step.input)
    }
  }

  // Clicking the output focuses the prompt, like a terminal; not after a drag
  // that selected text.
  const onOutputMouseUp = () => {
    if ((window.getSelection()?.toString().length ?? 0) > 0) return
    inputRef.current?.focus()
  }

  return (
    <Stack gap="sm">
      <Stack gap={6} role="group" aria-labelledby="quick-commands-label">
        <Text id="quick-commands-label" size="sm" c="dimmed">
          Quick commands
        </Text>
        <Group gap="xs" wrap="wrap">
          {QUICK_COMMANDS.map(q => (
            <Tooltip key={q.command} label={`${q.title} (${q.command})`}>
              <Button
                size="xs"
                variant="default"
                onClick={() => run(q.command)}
                disabled={!isOnline || busy}
                aria-label={`Run ${q.command}: ${q.title}`}
              >
                {q.label}
              </Button>
            </Tooltip>
          ))}
        </Group>
      </Stack>

      <div className={classes.terminal}>
        <div className={classes.header}>
          <div className={classes.headerLeft}>
            <span
              className={`${classes.dot} ${isOnline ? classes.online : classes.offline}`}
              aria-hidden="true"
            />
            <Text
              size="sm"
              ff="monospace"
              c={isOnline ? '#33ff33' : '#9ca3af'}
              style={{ whiteSpace: 'nowrap' }}
            >
              {isOnline ? 'Online' : 'Offline'}
            </Text>
            <Text size="sm" ff="monospace" className={classes.title}>
              · {deviceName}
              {phone ? '' : ` @ ${macAddress}`}
            </Text>
          </div>
          <Button
            variant="subtle"
            size="compact-xs"
            leftSection={<IconTrash size={14} aria-hidden="true" />}
            onClick={() => setEntries([])}
            style={{
              flexShrink: 0,
              '--button-color': '#d1d5db',
              '--button-hover': 'rgba(255, 255, 255, 0.08)',
            }}
          >
            Clear
          </Button>
        </div>

        {/* A log the operator reads; clicking it only moves focus to the
            prompt, which the keyboard reaches directly. */}
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
        <div
          ref={outputRef}
          className={classes.output}
          role="log"
          aria-label="Terminal output"
          onMouseUp={onOutputMouseUp}
        >
          <div>
            {terminalBanner({
              deviceName,
              deviceId: macAddress,
              gateway,
              isOnline,
            }).map(line => (
              <div key={line} className={classes.highlight}>
                <KeepWhole text={line} />
              </div>
            ))}
            {isOnline && (
              <div className={classes.response} style={{ wordBreak: 'normal' }}>
                Type <span className={classes.command}>?</span> for help, or
                pick a quick command above.
              </div>
            )}
          </div>
          {entries.map((entry, i) => (
            <TerminalLine key={i} entry={entry} />
          ))}
          {busy && <div className={classes.response}>...</div>}
        </div>

        <div className={classes.inputArea}>
          <span className={classes.prompt}>&gt;</span>
          <input
            ref={inputRef}
            className={classes.input}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={isOnline ? 'Type a command...' : 'Device offline'}
            disabled={!isOnline || busy}
            autoComplete="off"
            spellCheck={false}
            aria-label="Command"
          />
        </div>
      </div>
    </Stack>
  )
}

/**
 * A banner line that wraps between words but never inside an id or a
 * hostname, whose hyphens would otherwise offer a break.
 */
function KeepWhole({ text }: { readonly text: string }): ReactElement {
  const words = text.split(' ')
  return (
    <>
      {words.map((word, i) => {
        const sep = i < words.length - 1 ? ' ' : ''
        return word.includes('-') ? (
          <span key={i}>
            <span style={{ whiteSpace: 'nowrap' }}>{word}</span>
            {sep}
          </span>
        ) : (
          <span key={i}>
            {word}
            {sep}
          </span>
        )
      })}
    </>
  )
}

function TerminalLine({
  entry,
}: {
  readonly entry: TerminalEntry
}): ReactElement {
  switch (entry.kind) {
    case 'command':
      return <div className={classes.command}>&gt; {entry.text}</div>
    case 'error':
      return <div className={classes.error}>{entry.text}</div>
    case 'response':
      return (
        <div className={classes.response}>
          {parseAnsiSegments(normalizeOutput(entry.text)).map((seg, i) => (
            <span
              key={i}
              {...(seg.highlight ? { className: classes.highlight } : {})}
            >
              {seg.text}
            </span>
          ))}
          <span className={classes.duration}> ({entry.durationMs} ms)</span>
        </div>
      )
  }
}
