// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useMemo, useState } from 'react'
import { Box, Group, HoverCard, Loader, Stack, Text } from '@mantine/core'
import {
  FreshnessStateContext,
  computeFleetPollColor,
  formatNextPoll,
  serverClockSkewMs,
  useFreshness,
} from '../../lib/freshness'
import { meshLabel } from '../../lib/mesh-protocol'
import { usePollSchedule } from '../../../entities/node/api/use-poll-schedule'
import { useFleetPollSchedule } from '../../../entities/mesh/api/use-fleet-poll-schedule'
import { resolveMeshContactLines } from './mesh-contact-panel.rules'
import { resolveFleetPollLines } from './fleet-poll-panel.rules'
import type { FreshnessColor, FreshnessEntry } from '../../lib/freshness'
import {
  DEVICE_CONTACT_KEY,
  computeDotState,
  freshnessLabel,
} from './freshness-dot.rules'

// Re-export contexts for story decorators (avoids deep imports from story files)
export { FreshnessStateContext }

// ---------------------------------------------------------------------------
// Visual constants
// ---------------------------------------------------------------------------

const DOT_SIZE = 10 // px — visible but not dominant
const DOT_GAP = 4 // px — between one mesh's dot and the next
const LABEL_GAP = 6 // px — between the last dot and its label
const HIT_TARGET_SIZE = 24 // px — WCAG 2.5.5 minimum touch/click target

const COLOR_VARS: Record<FreshnessColor, string> = {
  green: 'var(--mantine-color-green-6)',
  yellow: 'var(--mantine-color-yellow-6)',
  red: 'var(--mantine-color-red-6)',
  gray: 'var(--mantine-color-gray-6)',
}

/** Mantine text colors — 'gray' reads as dimmed rather than as a state. */
const TEXT_COLORS: Record<FreshnessColor, string> = {
  green: 'green',
  yellow: 'yellow',
  red: 'red',
  gray: 'dimmed',
}

/**
 * Ticks once a second so the countdowns move.
 *
 * Only mounted inside the HoverCard dropdown, which Mantine renders lazily —
 * so the interval exists while an operator is actually reading the number and
 * not for the whole time the page is open.
 */
function useSecondTick(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])
  return now
}

/**
 * When this page last became visible (or first mounted).
 *
 * Chrome pauses a hidden or occluded page's timers and refetches by design,
 * so on every tab-return the live reads are legitimately behind for the beat
 * it takes the catch-up read to land. The staleness caption measures from
 * this stamp as well as from the payload's own receipt stamp, so a routine
 * window-switch gets a quiet catch-up instead of an alarm: a gap the browser
 * made is not a gap in the data. Mounting counts as becoming visible, which also covers opening
 * the popover onto the header dot's slower idle-cadence payload.
 */
function useVisibleSince(): number {
  const [visibleSince, setVisibleSince] = useState(() => Date.now())
  useEffect(() => {
    const onChange = () => {
      if (document.visibilityState === 'visible') setVisibleSince(Date.now())
    }
    document.addEventListener('visibilitychange', onChange)
    return () => document.removeEventListener('visibilitychange', onChange)
  }, [])
  return visibleSince
}

/** One label/value row, shared by both panels so they read as one component
 *  in two scopes rather than two components that happen to sit together. */
function PanelRow({
  label,
  value,
  color,
  loading,
}: {
  label: string
  value: string
  color?: string
  /** Render a small spinner beside the value — marking it as still filling.
   *  Decorative: the value itself carries the information, so the spinner is
   *  hidden from assistive tech. `--mantine-color-dimmed` rather than a gray
   *  shade, so it matches the row label's weight in both colour schemes — a
   *  fixed gray reads near-black on the dark theme. */
  loading?: boolean
}) {
  return (
    <Group justify="space-between" gap="md" wrap="nowrap">
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Group gap={7} wrap="nowrap">
        {loading === true && (
          <Loader
            aria-hidden
            data-testid="panel-row-loader"
            size={DOT_SIZE}
            color="var(--mantine-color-dimmed)"
          />
        )}
        <Text size="sm" fw={500} ff="monospace" c={color}>
          {value}
        </Text>
      </Group>
    </Group>
  )
}

// ---------------------------------------------------------------------------
// MeshContactPanel — the device-page popover
// ---------------------------------------------------------------------------

/**
 * Mesh connectivity for the device on screen, and nothing else.
 *
 * Three lines, in the order an operator asks for them: when the gateway last
 * heard from this device, when it will try again, and whether it is currently
 * missing replies. The "when" is absolute rather than relative because the
 * question behind it is usually a comparison — against a log line, a device
 * clock, or the moment something else happened.
 *
 * The numbers come from a live read of the gateway's poll loop rather than from
 * the cached device payload. The payload's anchor is deliberately left out of
 * the view-model diff (it advances every cycle, and pushing it would mean a
 * patch per device per cycle for a fleet that has not changed), so a display
 * built on it can only extrapolate — and extrapolation drifts, because the real
 * cadence is the configured interval plus the last sweep's duration plus a wait
 * for a concurrency slot. Asking directly, once a second, for as long as this
 * panel is open, costs one small request per hovering operator and removes the
 * guesswork.
 */
function MeshContactPanel({ entry }: { entry: FreshnessEntry }) {
  const now = useSecondTick()
  const visibleSince = useVisibleSince()
  const {
    data: live,
    dataUpdatedAt,
    isError,
  } = usePollSchedule(entry.nodeId ?? undefined)

  // Measured against the server's own clock, so a skewed laptop cannot change
  // what this panel says. Latency lands in here too, and should: the payload
  // describes the instant it left the gateway.
  const skewMs = live
    ? serverClockSkewMs(live.serverNow.valueOf(), dataUpdatedAt)
    : 0

  const {
    updatedLabel,
    secondsToNextPoll,
    missedLine,
    staleAgeLabel,
    countdownStale,
    countdownPending,
    liveErrorLabel,
  } = resolveMeshContactLines({
    entry,
    live,
    skewMs,
    now,
    dataUpdatedAt,
    visibleSince,
    liveFailed: isError,
  })

  const nextPoll = formatNextPoll(secondsToNextPoll)

  return (
    <Stack gap={6}>
      <PanelRow label="Updated" value={updatedLabel} />

      {/* The number is never replaced by a word: the countdown runs through an
          in-flight attempt, so the row only ever carries seconds. */}
      {(nextPoll !== null || countdownStale || countdownPending) && (
        <PanelRow
          label="Next poll"
          value={nextPoll !== null ? nextPoll.replace('Next poll: ', '') : '—'}
        />
      )}

      {missedLine !== null && (
        <Text size="sm" fw={600} c={TEXT_COLORS[entry.color]}>
          {missedLine}
        </Text>
      )}

      {/* The live read behind the countdown has stalled; see FleetPollPanel. */}
      {staleAgeLabel !== null && (
        <Text size="xs" c="dimmed">
          {staleAgeLabel}
        </Text>
      )}

      {liveErrorLabel !== null && (
        <Text size="xs" c="dimmed">
          {liveErrorLabel}
        </Text>
      )}
    </Stack>
  )
}

// ---------------------------------------------------------------------------
// FleetPollPanel — everywhere there is no single device in view
// ---------------------------------------------------------------------------

/**
 * How the site's current poll cycle is going.
 *
 * The question a fleet page's dot can actually answer. The browser's
 * connection to the gateway is not it: a bad connection is already obvious
 * from the page. Nor is the oldest contact time on the page, which reports the
 * worst straggler rather than anything about now. A count of who answered
 * this cycle says more, and cannot be dragged to a false alarm by one device
 * that has been off for a week.
 *
 * Any non-device observation feed the page registered is listed under it,
 * because it is a different fact rather than a worse-phrased version of this
 * one: how old the reading driving a pack's safety decisions is, which the poll
 * cycle says nothing about.
 */
function FleetPollPanel() {
  const now = useSecondTick()
  const visibleSince = useVisibleSince()
  const { data: live, dataUpdatedAt } = useFleetPollSchedule({ ticking: true })

  const skewMs = live
    ? serverClockSkewMs(live.serverNow.valueOf(), dataUpdatedAt)
    : 0
  const meshes = live?.meshes ?? []
  const named = meshes.length > 1

  const panels = meshes.map(mesh => ({
    mesh,
    lines: resolveFleetPollLines({
      live: mesh,
      skewMs,
      now,
      dataUpdatedAt,
      visibleSince,
    }),
  }))
  const hasCycle = panels.some(
    ({ lines }) => lines.repliesLabel !== null || lines.nextCycleLabel !== null
  )
  // One read behind every mesh's numbers, so one caption for all of them.
  const staleAgeLabel = panels[0]?.lines.staleAgeLabel ?? null

  if (!hasCycle) {
    return (
      <Text size="sm" c="dimmed">
        No poll cycle yet
      </Text>
    )
  }

  return (
    <Stack gap={6}>
      {/* Mid-sweep the spinner marks the count as still filling — the reader
          knows not to grade it. Between sweeps the count stands alone: the
          header dot two pixels away already carries the verdict colour. With
          two meshes each is named, because each is polled by itself and its
          numbers say nothing about the other's. */}
      {panels.map(({ mesh, lines }) => (
        <Stack key={mesh.mesh} gap={6}>
          {named && (
            <Text size="xs" fw={600}>
              {meshLabel(mesh.mesh, mesh.protocol)}
            </Text>
          )}
          {lines.repliesLabel !== null && (
            <PanelRow
              label="Poll replies"
              value={lines.repliesLabel}
              loading={lines.sweepInProgress}
            />
          )}
          {lines.nextCycleLabel !== null && (
            <PanelRow label="Next poll cycle" value={lines.nextCycleLabel} />
          )}
        </Stack>
      ))}

      {/* The read behind these numbers has stalled — a backgrounded tab or a
          quietly dead request path. Saying so beats ticking a countdown off a
          frozen anchor, which is how this popover once reached -120s in the
          field while the gateway's real countdown never passed -6s. */}
      {staleAgeLabel !== null && (
        <Text size="xs" c="dimmed">
          {staleAgeLabel}
        </Text>
      )}
    </Stack>
  )
}

// ---------------------------------------------------------------------------
// FreshnessDot — main export
// ---------------------------------------------------------------------------

export interface FreshnessDotProps {
  /** Show the dot's state in a word beside it (see `freshnessLabel`). */
  readonly label?: boolean
  /**
   * Speak for the device on the page and nothing else. Until the page
   * registers its device-contact source the dot draws nothing and asks the
   * gateway nothing, rather than showing the fleet's dot for the moment before
   * the device's own replaces it. For a device page's header; off by default.
   */
  readonly deviceOnly?: boolean
}

export function FreshnessDot({
  label = false,
  deviceOnly = false,
}: FreshnessDotProps = {}) {
  const { entries } = useFreshness()

  const contact = useMemo(
    () => entries.find(e => e.key === DEVICE_CONTACT_KEY) ?? null,
    [entries]
  )

  // Only asked for when there is no device in view — on a device page the dot
  // is about that device, and a fleet read would be a request whose answer is
  // never displayed.
  const { data: fleet } = useFleetPollSchedule({
    enabled: contact === null && !deviceOnly,
  })

  const { dots, isDeviceScoped } = useMemo(
    () =>
      computeDotState({
        contact,
        // Graded on each mesh's last *finished* cycle, never the one in
        // flight. The live count starts each cycle at zero and fills over the
        // sweep, so coloring it would put the dot in red for the first third
        // of every cycle on a mesh with nothing wrong with it.
        meshes: (fleet?.meshes ?? []).map(mesh => ({
          label: meshLabel(mesh.mesh, mesh.protocol),
          color: computeFleetPollColor(
            mesh.completedReplies,
            mesh.completedTargets
          ),
          replies: mesh.completedReplies,
          targets: mesh.completedTargets,
        })),
      }),
    [contact, fleet]
  )
  const word = label ? freshnessLabel(dots) : null
  const summary = dots.map(dot => dot.ariaLabel).join('; ')

  if (deviceOnly && contact === null) return null

  return (
    <HoverCard
      position="bottom-end"
      shadow="md"
      width={260}
      openDelay={200}
      closeDelay={100}
    >
      <HoverCard.Target>
        <Box
          component="button"
          type="button"
          // The visible word leads the name, so a voice user can say it.
          aria-label={word ? `${word}: ${summary}` : summary}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: DOT_GAP,
            minWidth: HIT_TARGET_SIZE,
            height: HIT_TARGET_SIZE,
            padding: 0,
            background: 'transparent',
            border: 'none',
            cursor: 'default',
          }}
        >
          {dots.map((dot, i) => (
            <Box
              key={i}
              aria-hidden="true"
              data-dot-color={dot.color}
              style={{
                width: DOT_SIZE,
                height: DOT_SIZE,
                borderRadius: '50%',
                background: COLOR_VARS[dot.color],
                flexShrink: 0,
              }}
            />
          ))}
          {word && (
            <Text
              component="span"
              size="xs"
              c="dimmed"
              lh={1}
              ml={LABEL_GAP - DOT_GAP}
              aria-hidden="true"
            >
              {word}
            </Text>
          )}
        </Box>
      </HoverCard.Target>

      <HoverCard.Dropdown p="sm">
        {isDeviceScoped && contact ? (
          <MeshContactPanel entry={contact} />
        ) : (
          <FleetPollPanel />
        )}
      </HoverCard.Dropdown>
    </HoverCard>
  )
}
