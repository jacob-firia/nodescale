// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SiteNotesSection — one editable note for the whole site.
 *
 * The ask was explicit about what this is *not*: no timestamps, no log
 * look, no per-entry authorship. Just an easy-to-read, easy-to-edit box for the
 * things a person needs before they drive out — site manager's number, the gate
 * code, which access road floods.
 *
 * Read mode is the normal state, so the card is optimised for being read at a
 * glance rather than for editing; the pencil is the only affordance. Last write
 * wins, because there is nothing to merge in one shared paragraph and a
 * conflict dialog would be worse than the rare overwrite.
 *
 * It draws its own card, so the pencil sits at the heading's far end beside
 * the title rather than on a row of its own above the note; the page mounts
 * it in a bare settings section.
 */

import { useCallback, useEffect, useState } from 'react'
import {
  ActionIcon,
  Alert,
  Button,
  Group,
  Skeleton,
  Stack,
  Text,
  Textarea,
} from '@mantine/core'
import { IconAlertCircle, IconNotes, IconPencil } from '@tabler/icons-react'
import { SettingsCard } from '@iot/ui/layouts'

import { useGatewaySettings } from '@iot/web-platform/entities/settings'
import { linkifyNote } from '../../../shared/lib/linkify-note'
import { isRedacted } from '../../../shared/lib/redacted'
import { useRoleMayDo } from '../../../shared/lib/roles'
import { useUpdateSiteNotes } from '../api/site-settings.mutations'

function NotesCard({
  action,
  children,
}: {
  readonly action?: React.ReactNode
  readonly children: React.ReactNode
}): React.ReactElement {
  return (
    <SettingsCard
      label="Site Notes"
      icon={IconNotes}
      description="Everyone who opens this gateway sees this."
      status={action}
    >
      {children}
    </SettingsCard>
  )
}

const EMPTY_HINT =
  'No site notes yet. Contacts, gate codes, access warnings — anything the next person on site needs.'

export function SiteNotesSection(): React.ReactElement {
  const { data: settings, isLoading, error, refetch } = useGatewaySettings()
  const updateSiteNotes = useUpdateSiteNotes()
  const mayEdit = useRoleMayDo('PUT /api/v1/gateway/site-notes')

  const [isEditing, setIsEditing] = useState(false)
  const [draft, setDraft] = useState('')

  const stored = settings?.siteNotes ?? ''

  // Re-seed the draft whenever the stored note changes while not editing.
  // Guarded on isEditing so a refetch mid-edit cannot overwrite what somebody
  // is in the middle of typing.
  useEffect(() => {
    if (!isEditing) setDraft(stored)
  }, [stored, isEditing])

  const handleEdit = useCallback(() => {
    setDraft(stored)
    setIsEditing(true)
  }, [stored])

  const handleCancel = useCallback(() => {
    setDraft(stored)
    setIsEditing(false)
    updateSiteNotes.reset()
  }, [stored, updateSiteNotes])

  const handleSave = useCallback(async () => {
    // Blank is sent as null, not "": the API stores it as absent so the card
    // shows the empty hint rather than an emptied-out box.
    await updateSiteNotes.mutateAsync(draft.trim() || null)
    setIsEditing(false)
  }, [draft, updateSiteNotes])

  const handleDraftChange = useCallback(
    (event: React.ChangeEvent<HTMLTextAreaElement>) =>
      setDraft(event.currentTarget.value),
    []
  )

  const handleRefetch = useCallback(() => refetch(), [refetch])

  if (error && !isLoading) {
    return (
      <NotesCard>
        <Alert
          color="red"
          title="Unable to load site notes"
          icon={<IconAlertCircle size={16} aria-hidden="true" />}
        >
          <Stack gap="sm">
            <Text size="sm">{error.message || 'Something went wrong.'}</Text>
            <Button
              size="sm"
              variant="adaptive"
              color="red"
              onClick={handleRefetch}
            >
              Try again
            </Button>
          </Stack>
        </Alert>
      </NotesCard>
    )
  }

  if (isLoading) {
    return (
      <NotesCard>
        <Skeleton height={110} radius="sm" />
      </NotesCard>
    )
  }

  if (isEditing && mayEdit) {
    return (
      <NotesCard>
        <Stack gap="sm">
          <Textarea
            aria-label="Site notes"
            value={draft}
            onChange={handleDraftChange}
            autosize
            minRows={5}
            maxRows={14}
            maxLength={4000}
            autoFocus
          />
          {updateSiteNotes.error && (
            <Text size="sm" c="red">
              {updateSiteNotes.error.message || 'Could not save site notes.'}
            </Text>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={handleCancel}>
              Cancel
            </Button>
            <Button onClick={handleSave} loading={updateSiteNotes.isPending}>
              Save
            </Button>
          </Group>
        </Stack>
      </NotesCard>
    )
  }

  const pencil = mayEdit ? (
    <ActionIcon
      variant="subtle"
      color="gray"
      onClick={handleEdit}
      aria-label="Edit site notes"
    >
      <IconPencil size={16} aria-hidden="true" />
    </ActionIcon>
  ) : undefined

  return (
    <NotesCard action={pencil}>
      {isRedacted(stored) ? (
        // Hidden from this role: the marker as plain dimmed text, no links.
        <Text size="sm" c="dimmed" data-redacted="">
          {stored}
        </Text>
      ) : stored ? (
        // pre-line: the shape the operator typed is the shape the next person
        // reads. Contact lists are lists because somebody laid them out.
        <Text size="sm" style={{ whiteSpace: 'pre-line' }}>
          {linkifyNote(stored)}
        </Text>
      ) : (
        <Text size="sm" c="dimmed">
          {EMPTY_HINT}
        </Text>
      )}
    </NotesCard>
  )
}
