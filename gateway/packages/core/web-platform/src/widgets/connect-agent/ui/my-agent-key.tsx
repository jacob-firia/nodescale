// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useState, type ReactElement } from 'react'
import {
  Alert,
  Badge,
  Button,
  Divider,
  Group,
  Loader,
  Radio,
  Stack,
  Text,
  ThemeIcon,
  useMatches,
} from '@mantine/core'
import { IconAlertTriangle, IconKey } from '@tabler/icons-react'
import { DataField, InfoCard } from '@iot/ui/atoms'

import { selectRole, useAuthStore } from '../../../app/stores/auth-store'
import type { MyAgentKey, NewAgentKey } from '../../../shared/api/generated/types.gen'
import { lastUsedLabel } from '../../../shared/ui/key-status'
import { SecretOnce } from '../../../shared/ui/secret-once'
import {
  useMakeAgentKey,
  useMyAgentKey,
  useRotateAgentKey,
  useTurnOffAgentKey,
} from '../api/agent-key.queries'
import { useMcpEndpoint } from '../api/mcp-endpoint.queries'
import {
  ACTING_ROLE_LABEL,
  capChoices,
  capNote,
  DEFAULT_CAP,
  expiryReminder,
  isLiveKey,
  keyDate,
  noKeySentence,
  type AgentKeyCap,
} from '../model/agent-key.rules'
import { claudeAddLine, shellFor } from '../model/agent-token.rules'
import { failureWords } from '../model/failure-words'
import { ConfirmKeyChange } from './confirm-key-change'

const MAKE_FALLBACK = 'The gateway did not make your key.'

const STEPS = [
  'Open Terminal (on Windows, PowerShell).',
  'Paste the line and press Return.',
  'Start Claude. Ask it about this gateway.',
] as const

/** A phone draws a card's buttons full width, one per row, the main one first. */
function usePhone(): boolean {
  return useMatches({ base: true, sm: false })
}

interface CreatedProps {
  readonly made: NewAgentKey
  /** The key replaced an older one, which has stopped working. */
  readonly rotated: boolean
  readonly onDone: () => void
}

/**
 * The new key, shown this once, as the line that adds this gateway to Claude
 * Code on a computer: paste it on each computer the person uses.
 */
function Created({ made, rotated, onDone }: CreatedProps): ReactElement {
  const { url } = useMcpEndpoint()
  const phone = usePhone()
  const line = claudeAddLine(url, made.token, made.serverName, shellFor(navigator.userAgent))
  return (
    <Stack gap="md">
      <Alert
        variant="light"
        icon={<IconAlertTriangle size={18} aria-hidden="true" />}
        title={rotated ? 'Copy your new line now' : 'Copy this line now'}
      >
        {rotated
          ? 'Your old line stopped working. This one is shown once; paste it on each computer where you use Claude. Anyone with it can use this gateway as you.'
          : 'It is shown once. Anyone with it can use this gateway as you.'}
      </Alert>
      <SecretOnce variant="line" label="the line" value={line} />
      <Stack component="ol" gap="xs" m={0} p={0} style={{ listStyle: 'none' }}>
        {STEPS.map((step, i) => (
          <Group component="li" key={step} gap="sm" wrap="nowrap">
            <ThemeIcon variant="light" radius="xl" size={22} aria-hidden="true">
              <Text size="xs" fw={600} c="inherit">
                {i + 1}
              </Text>
            </ThemeIcon>
            <Text size="sm">{step}</Text>
          </Group>
        ))}
      </Stack>
      <Group justify="flex-end">
        <Button onClick={onDone} fullWidth={phone}>
          Done
        </Button>
      </Group>
    </Stack>
  )
}

interface NoKeyProps {
  readonly current: MyAgentKey | null
  readonly onMade: (made: NewAgentKey) => void
}

/**
 * No working key: what a key is, the one choice (what Claude may do), and
 * the button that makes it. A choice above the person's role is shown but
 * cannot be picked, with the reason beneath.
 */
function NoKey({ current, onMade }: NoKeyProps): ReactElement {
  const role = useAuthStore(selectRole)
  const make = useMakeAgentKey()
  const phone = usePhone()
  const { state } = useMcpEndpoint()
  const [cap, setCap] = useState<AgentKeyCap>(DEFAULT_CAP)
  const note = capNote(role)
  // Through a remote connection the console's address is not the gateway's,
  // so a line made here would send Claude somewhere that does not answer.
  const remote = state === 'remote'

  const create = (): void => {
    make.mutate({ cap }, { onSuccess: onMade })
  }

  return (
    <Stack gap="md">
      <Text size="sm">{noKeySentence(current)}</Text>
      <Radio.Group
        label="What may Claude do?"
        value={cap}
        onChange={v => setCap(v as AgentKeyCap)}
      >
        <Stack gap="xs" mt="xs">
          {capChoices(role).map(c => (
            <Radio
              key={c.value}
              value={c.value}
              label={c.label}
              description={c.description}
              disabled={c.disabled}
            />
          ))}
        </Stack>
      </Radio.Group>
      {note && (
        <Text size="xs" c="dimmed">
          {note}
        </Text>
      )}
      {remote && (
        <Text size="sm">
          Make your key from this console on the site network, so its line
          names this gateway&apos;s own address.
        </Text>
      )}
      {make.isError && (
        <Text size="sm" c="red" role="alert">
          {failureWords(make.error, MAKE_FALLBACK)}
        </Text>
      )}
      <Group justify="flex-end">
        <Button
          onClick={create}
          loading={make.isPending}
          disabled={remote}
          fullWidth={phone}
        >
          Create my key
        </Button>
      </Group>
    </Stack>
  )
}

/** A fact's name: small dimmed capitals, as the side panels label their rows. */
function FactLabel({ children }: { readonly children: string }): ReactElement {
  return (
    <Text size="xs" c="dimmed" tt="uppercase">
      {children}
    </Text>
  )
}

/**
 * When the key expires: its date, or, in its last KEY_WARNING_DAYS, the days
 * left in the warning colour, as the Users page shows them.
 */
function ExpiresValue({ agentKey }: { readonly agentKey: MyAgentKey }): ReactElement {
  const reminder = expiryReminder(agentKey)
  return reminder ? (
    <Text size="sm" fw={500} c="var(--mantine-color-yellow-text)" data-key-status="warning">
      {reminder}
    </Text>
  ) : (
    <Text size="sm" fw={500}>
      {keyDate(agentKey.expiresAt)}
    </Text>
  )
}

const ROTATE_BODY =
  'Your old key stops working now, on every computer that uses it. You will get one new line. Paste it on each computer where you use Claude with this gateway.'
const TURN_OFF_BODY =
  'Claude stops working with this gateway until you make a new key.'

interface ActiveKeyProps {
  readonly agentKey: MyAgentKey
  readonly onRotated: (made: NewAgentKey) => void
}

/**
 * A working key's facts, and what the person can do with it: rotate it (a
 * new line, the old one stops) or turn it off. Each asks first, and names the
 * key shown here, so one changed in another tab is refused, not replaced.
 */
function ActiveKey({ agentKey, onRotated }: ActiveKeyProps): ReactElement {
  const phone = usePhone()
  const rotateKey = useRotateAgentKey()
  const turnOffKey = useTurnOffAgentKey()
  const [asking, setAsking] = useState<'rotate' | 'turn-off' | null>(null)
  const close = (): void => {
    setAsking(null)
    rotateKey.reset()
    turnOffKey.reset()
  }
  const turnOff = (
    <Button
      variant="outline"
      color="red"
      fullWidth={phone}
      onClick={() => setAsking('turn-off')}
    >
      Turn off
    </Button>
  )
  const rotate = (
    <Button fullWidth={phone} onClick={() => setAsking('rotate')}>
      Rotate key
    </Button>
  )
  return (
    <Stack gap="md">
      <ConfirmKeyChange
        opened={asking === 'rotate'}
        title="Rotate your agent key?"
        body={ROTATE_BODY}
        confirmLabel="Rotate key"
        pending={rotateKey.isPending}
        error={rotateKey.error}
        fallback="The gateway did not rotate your key."
        onConfirm={() =>
          rotateKey.mutate(agentKey.jti, {
            onSuccess: made => {
              close()
              onRotated(made)
            },
          })
        }
        onClose={close}
      />
      <ConfirmKeyChange
        opened={asking === 'turn-off'}
        title="Turn off your agent key?"
        body={TURN_OFF_BODY}
        confirmLabel="Turn off"
        danger
        pending={turnOffKey.isPending}
        error={turnOffKey.error}
        fallback="The gateway did not turn off your key."
        onConfirm={() => turnOffKey.mutate(agentKey.jti, { onSuccess: close })}
        onClose={close}
      />
      <Stack gap="xs">
        <DataField label={<FactLabel>Acts as</FactLabel>} value={ACTING_ROLE_LABEL[agentKey.actingRole]} />
        <DataField label={<FactLabel>Created</FactLabel>} value={keyDate(agentKey.createdAt)} />
        <DataField label={<FactLabel>Expires</FactLabel>} value={<ExpiresValue agentKey={agentKey} />} />
        <DataField label={<FactLabel>Last used</FactLabel>} value={lastUsedLabel(agentKey.lastUsed)} />
      </Stack>
      <Divider />
      <Text size="sm">
        New computer, or lost the line? Rotate the key to get a new line. The
        old line stops working.
      </Text>
      {phone ? (
        <Stack gap="sm">
          {rotate}
          {turnOff}
        </Stack>
      ) : (
        <Group justify="flex-end" gap="md">
          {turnOff}
          {rotate}
        </Group>
      )}
    </Stack>
  )
}

/**
 * My Agent Key: the signed-in person's one key, which lets Claude use this
 * gateway as them, never above their role or above operator. With no working
 * key it offers to make one; a key just made is shown once as the line to
 * paste; a working key shows its facts.
 */
export function MyAgentKeyCard(): ReactElement {
  const mine = useMyAgentKey()
  const [made, setMade] = useState<{ key: NewAgentKey; rotated: boolean } | null>(null)
  const current = mine.data ?? null
  const live = !made && isLiveKey(current) ? current : null

  return (
    <InfoCard
      title="My Agent Key"
      icon={IconKey}
      iconAccent
      component="section"
      actions={
        live ? (
          <Badge color="green" variant="light">
            Active
          </Badge>
        ) : null
      }
    >
      {mine.isLoading ? (
        <Loader size="sm" aria-label="Loading your agent key" />
      ) : mine.isError ? (
        <Text size="sm" c="red" role="alert">
          {failureWords(mine.error, 'The gateway did not answer about your agent key.')}
        </Text>
      ) : made ? (
        <Created made={made.key} rotated={made.rotated} onDone={() => setMade(null)} />
      ) : live ? (
        <ActiveKey agentKey={live} onRotated={key => setMade({ key, rotated: true })} />
      ) : (
        <NoKey current={current} onMade={key => setMade({ key, rotated: false })} />
      )}
    </InfoCard>
  )
}
