// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * IdentifyToggleButton
 *
 * Shared toggle button for node identification mode (flash LEDs).
 * Two variants: 'default' (full button with text) and 'compact' (icon-only for tables).
 *
 * Three visual states per ISA-101 (color + icon + label):
 *   Off (online):  blue outline, IconBulb       — "ready to activate"
 *   Active:        yellow filled, IconBulb       — "currently flashing"
 *   Disabled:      gray subtle,  IconBulbOff     — "device offline"
 */

import { useCallback } from 'react'
import { ActionIcon, Button, Tooltip } from '@mantine/core'
import { IconBulb, IconBulbOff } from '@tabler/icons-react'
import { useAccentColor } from '@iot/ui/theme'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { mutateResource } from '../../../shared/lib/api-client'
import { zNodeIdentifyResponse } from '../../../shared/api/generated/zod.gen'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { useSyncStatus } from '../../../shared/hooks/use-sync-status'
import { ROLE_REFUSAL, useRoleMayDo } from '../../../shared/lib/roles'
import { NODE_SET } from '../../../shared/config'

const IDENTIFY_PROPERTY = [{ featureSet: NODE_SET, property: 'do_id' }]

interface IdentifyToggleButtonProps {
  /** Node ID to identify */
  readonly nodeId: string
  /** Current reported do_id value from node data */
  readonly doId: boolean | null | undefined
  /** Whether the device is online */
  readonly isOnline?: boolean
  /** 'default' = full button with text, 'compact' = icon-only for table rows */
  readonly variant?: 'default' | 'compact'
}

export function IdentifyToggleButton({
  nodeId,
  doId,
  isOnline = true,
  variant = 'default',
}: IdentifyToggleButtonProps) {
  const queryClient = useQueryClient()
  const reportedValue = doId ?? false

  const sync = useSyncStatus({
    nodeId,
    properties: IDENTIFY_PROPERTY,
    label: 'ID mode',
    // Long enough for the gateway to reach its own verdict first. A one-shot
    // write is failed after one missed poll, which costs a poll cycle (5 s)
    // plus the RPC timeout (10 s) plus this hook's 2 s observation poll. A
    // shorter timeout would beat the server to the punch and report a
    // client-side guess ("timed out") where the gateway is about to report the
    // truth ("Not delivered — try again").
    timeoutMs: 30_000,
  })

  const { value: displayValue } = sync.getDisplay<boolean>(NODE_SET, 'do_id')
  const isActive = displayValue ?? reportedValue

  const toggleMutation = useMutation({
    mutationFn: (active: boolean) =>
      mutateResource(
        `/nodes/${nodeId}/identify`,
        'POST',
        zNodeIdentifyResponse,
        { active }
      ),
    onSuccess: (_data, active) => {
      queryClient.invalidateQueries({
        queryKey: nodeKeys.detail(nodeId),
      })
      queryClient.invalidateQueries({ queryKey: nodeKeys.lists() })
      // Command copy, not write copy: "Saving ID mode…" claimed a setting was
      // being persisted, and the generic "confirmed" read as "the LED is
      // flashing" at a moment the gateway only knew the request was queued.
      // These verbs say exactly what is known when each toast fires — sent,
      // then echoed by the device.
      sync.startSync(
        { do_id: active },
        {
          saving: 'Identify sent — waiting for the device',
          confirmed: active ? 'Device is identifying' : 'Identify stopped',
        }
      )
    },
    onError: () => {
      // useSyncStatus handles error toasts via its own error detection
    },
  })

  const toggle = useCallback(() => {
    if (sync.isSyncing) return
    const desired = !isActive
    toggleMutation.mutate(desired)
  }, [isActive, toggleMutation, sync.isSyncing])

  // Identify is operator work. Gated here as well as where screens draw it, so
  // every screen that shows the button (some have no gate of their own) hides
  // it from a viewer.
  const allowed = useRoleMayDo('POST /api/v1/nodes/{node_id}/identify')

  if (!allowed) return null

  return (
    <IdentifyToggleView
      variant={variant}
      active={isActive}
      offline={!isOnline || sync.isOffline}
      syncing={sync.isSyncing}
      allowed={allowed}
      onToggle={toggle}
    />
  )
}

interface IdentifyToggleViewProps {
  readonly variant: 'default' | 'compact'
  /** The device is flashing its light. */
  readonly active: boolean
  readonly offline: boolean
  /** A request is out and the device has not answered yet. */
  readonly syncing: boolean
  /** The signed-in role may identify a device. */
  readonly allowed: boolean
  readonly onToggle: () => void
}

/**
 * How the Identify control is drawn in each state, with no request behind it: the button above
 * passes the device's state in, and a reference page draws each state on its own.
 */
export function IdentifyToggleView({ variant, active, offline, syncing, allowed, onToggle }: IdentifyToggleViewProps) {
  const accent = useAccentColor()
  const tooltipLabel = !allowed
    ? ROLE_REFUSAL
    : offline
      ? 'Device offline'
    : syncing
      ? 'Waiting for the device to answer'
      : active
        ? 'Click to stop identifying'
        : 'Click to identify device'

  const handleClick = (e: React.MouseEvent) => {
    e.stopPropagation()
    onToggle()
  }

  const buttonLabel = active ? 'Stop Identifying' : 'Identify Device'

  const ariaLabel = offline ? 'Identify device (offline)' : buttonLabel

  if (variant === 'compact') {
    return (
      <Tooltip label={tooltipLabel} withArrow>
        <ActionIcon
          variant={active ? 'filled' : offline ? 'subtle' : 'light'}
          color={active ? 'yellow' : offline ? 'gray' : accent}
          size="md"
          onClick={handleClick}
          loading={syncing}
          disabled={offline || !allowed}
          aria-label={ariaLabel}
          aria-pressed={active}
        >
          {offline && !active ? (
            <IconBulbOff size={16} />
          ) : (
            <IconBulb size={16} />
          )}
        </ActionIcon>
      </Tooltip>
    )
  }

  return (
    <Tooltip label={tooltipLabel} withArrow>
      <Button
        variant={active ? 'filled' : 'outline'}
        color={active ? 'yellow' : offline ? 'gray' : accent}
        leftSection={
          offline && !active ? (
            <IconBulbOff size={16} />
          ) : (
            <IconBulb size={16} />
          )
        }
        onClick={handleClick}
        loading={syncing}
        disabled={offline || !allowed}
        aria-label={ariaLabel}
        aria-pressed={active}
        miw={188}
        // Every surface using this variant — device overview, config actions,
        // and the mobile asset card — is one a tech drives from a phone in the
        // field, so it holds the 44px touch floor rather than Button's 36px.
        h={44}
      >
        {buttonLabel}
      </Button>
    </Tooltip>
  )
}
