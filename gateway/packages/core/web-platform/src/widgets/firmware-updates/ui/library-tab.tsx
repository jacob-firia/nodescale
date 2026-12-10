// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The firmware library: what the gateway can send, and the place to add to it.
 *
 * Drop or pick `.gbl` images (`<chip>-v1_0.gbl`, the example named for the
 * first chip the gateway serves), `.fpk` application bundles
 * (`myapp-1.0.0.fpk`, or the product's own example) and the `.bin` images of
 * a kind a pack adds (`<kind>-v1_4.bin`). Each file's name is checked before it is sent, so a
 * misnamed file is refused with the expected form at once; each upload leaves
 * a receipt, the gateway's refusal in its own words when it refuses. Below,
 * the library by kind, newest first, each with its delete.
 */

import { useCallback, useMemo, useState, type DragEvent, type ReactElement } from 'react'
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Card,
  CloseButton,
  FileButton,
  Group,
  Loader,
  Paper,
  Skeleton,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core'
import { modals } from '@mantine/modals'
import {
  IconCircleCheck,
  IconCircleX,
  IconTrash,
  IconUpload,
} from '@tabler/icons-react'

import {
  compareVersions,
  describeFilenameError,
  formatTargetLabel,
  formatVersionLabel,
  imageFilenameExample,
  parseFirmwareFilename,
  toGroupedLibraryViewModel,
  type ServedTargets,
} from '../../../entities/firmware'
import { formatBytes } from '../../../shared/lib/format-bytes'
import { useRoleMayDo, type RoleOperation } from '../../../shared/lib/roles'
import { RestrictionNotice } from '../../../shared/ui/restriction-notice'
import { errorWords, useBundleExample } from '../api/firmware-api'
import {
  useDeleteFirmware,
  useUploadFirmware,
} from '../api/firmware-updates.mutations'
import { useFirmwareLibrary } from '../api/firmware-updates.queries'
import { ErrorNote } from './firmware-parts'

type Receipt = {
  readonly key: string
  readonly filename: string
  readonly label: string | null
  readonly state: 'uploading' | 'done' | 'refused'
  readonly message: string | null
}

const ACCEPT = '.gbl,.fpk,.bin'

const UPLOAD: RoleOperation = 'POST /api/v1/firmware/upload'
const DELETE: RoleOperation = 'DELETE /api/v1/firmware/{processor}/{version}'

function ReceiptRow({
  receipt,
  onDismiss,
}: {
  readonly receipt: Receipt
  readonly onDismiss: () => void
}): ReactElement {
  const icon =
    receipt.state === 'uploading' ? (
      <Loader size={16} />
    ) : receipt.state === 'done' ? (
      <IconCircleCheck size={18} color="var(--mantine-color-green-6)" aria-hidden="true" />
    ) : (
      <IconCircleX size={18} color="var(--mantine-color-red-6)" aria-hidden="true" />
    )
  return (
    <Group gap="sm" wrap="nowrap" align="flex-start">
      <Box pt={2}>{icon}</Box>
      <Stack gap={0} style={{ flex: 1, minWidth: 0 }}>
        <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
          {receipt.label ?? receipt.filename}
        </Text>
        <Text size="xs" c={receipt.state === 'refused' ? 'red' : 'dimmed'}>
          {receipt.state === 'uploading'
            ? `Uploading ${receipt.filename}…`
            : receipt.state === 'done'
              ? `Added from ${receipt.filename}`
              : receipt.message}
        </Text>
      </Stack>
      {receipt.state !== 'uploading' && (
        <CloseButton
          size="sm"
          aria-label={`Dismiss ${receipt.filename}`}
          onClick={onDismiss}
        />
      )}
    </Group>
  )
}

function UploadCard({
  served,
}: {
  readonly served: ServedTargets
}): ReactElement {
  const upload = useUploadFirmware()
  const bundleExample = useBundleExample()
  const imageExample = imageFilenameExample(served)
  const [receipts, setReceipts] = useState<readonly Receipt[]>([])
  const [dragging, setDragging] = useState(false)

  const update = useCallback((key: string, patch: Partial<Receipt>) => {
    setReceipts(rs => rs.map(r => (r.key === key ? { ...r, ...patch } : r)))
  }, [])

  const take = useCallback(
    async (files: readonly File[]) => {
      const batch = files.map((file, i) => {
        const parsed = parseFirmwareFilename(file.name, served)
        const receipt: Receipt = {
          key: `${Date.now()}-${i}-${file.name}`,
          filename: file.name,
          label: parsed ? formatTargetLabel(parsed.processor, parsed.version, served) : null,
          state: parsed ? 'uploading' : 'refused',
          message: parsed
            ? null
            : describeFilenameError(file.name, bundleExample, imageExample),
        }
        return { file, receipt }
      })
      setReceipts(rs => [...batch.map(b => b.receipt), ...rs])
      // One at a time: the gateway checks each file as it lands.
      for (const { file, receipt } of batch) {
        if (receipt.state !== 'uploading') continue
        try {
          await upload.mutateAsync(file)
          update(receipt.key, { state: 'done' })
        } catch (error) {
          update(receipt.key, { state: 'refused', message: errorWords(error) })
        }
      }
    },
    [upload, update, bundleExample, imageExample, served]
  )

  const onDrop = (event: DragEvent<HTMLDivElement>): void => {
    event.preventDefault()
    setDragging(false)
    void take(Array.from(event.dataTransfer.files))
  }

  return (
    <Card withBorder radius="sm" p="md">
      <Stack gap="sm">
        {/* A drop target beside the "Choose files" button, which is the
            keyboard's way in: dropping is a mouse convenience only. */}
        {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions */}
        <Paper
          withBorder
          radius="sm"
          p="lg"
          style={{
            borderStyle: 'dashed',
            background: dragging ? 'var(--mantine-color-default-hover)' : undefined,
          }}
          onDragOver={event => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <Stack align="center" gap={6}>
            <IconUpload size={28} aria-hidden="true" />
            <Text size="sm" ta="center">
              Drop firmware images (<code>.gbl</code>), application bundles
              (<code>.fpk</code>) and the images a pack adds (<code>.bin</code>) here
            </Text>
            <Text size="xs" c="dimmed" ta="center">
              Named like <code>{imageExample}</code> or{' '}
              <code>{bundleExample}</code>. A file of the same name
              replaces the one in the library.
            </Text>
            <FileButton onChange={files => void take(files)} accept={ACCEPT} multiple>
              {props => (
                <Button {...props} variant="default" size="xs">
                  Choose files
                </Button>
              )}
            </FileButton>
          </Stack>
        </Paper>
        {receipts.length > 0 && (
          <Stack gap="xs" aria-label="Uploads">
            {receipts.map(r => (
              <ReceiptRow
                key={r.key}
                receipt={r}
                onDismiss={() =>
                  setReceipts(rs => rs.filter(x => x.key !== r.key))
                }
              />
            ))}
          </Stack>
        )}
      </Stack>
    </Card>
  )
}

/** The Library tab: upload, and every image and bundle the gateway holds. */
export function LibraryTab({
  served,
}: {
  readonly served: ServedTargets
}): ReactElement {
  const library = useFirmwareLibrary()
  const remove = useDeleteFirmware()
  const mayUpload = useRoleMayDo(UPLOAD)
  const mayDelete = useRoleMayDo(DELETE)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const groups = useMemo(
    () => toGroupedLibraryViewModel(library.data ?? [], compareVersions, served),
    [library.data, served]
  )

  const confirmDelete = (processor: string, version: string): void => {
    const label = formatTargetLabel(processor, version, served)
    modals.openConfirmModal({
      title: `Delete ${label}?`,
      children: (
        <Text size="sm">
          It leaves the library. Nodes running it keep it; the gateway refuses
          while an update is sending it.
        </Text>
      ),
      labels: { confirm: 'Delete', cancel: 'Keep it' },
      confirmProps: { color: 'red' },
      onConfirm: () => {
        setDeleteError(null)
        remove.mutate(
          { processor, version },
          { onError: error => setDeleteError(`${label}: ${errorWords(error)}`) }
        )
      },
    })
  }

  return (
    <Stack gap="md">
      <RestrictionNotice operation={UPLOAD} />
      {mayUpload && <UploadCard served={served} />}
      {deleteError && (
        <ErrorNote title="Not deleted">{deleteError}</ErrorNote>
      )}
      {library.error ? (
        <ErrorNote title="The gateway could not list its library">
          {errorWords(library.error)}
        </ErrorNote>
      ) : library.isPending ? (
        <Skeleton h={160} radius="sm" />
      ) : groups.length === 0 ? (
        <Text size="sm" c="dimmed">
          The library is empty. Add an image or a bundle above.
        </Text>
      ) : (
        groups.map(group => (
          <Stack key={group.processor} gap="xs">
            <Title order={3} fz="lg">
              {group.title}
            </Title>
            <Table.ScrollContainer minWidth={420}>
              <Table verticalSpacing="xs">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Version</Table.Th>
                    <Table.Th>Size</Table.Th>
                    <Table.Th>Added</Table.Th>
                    {mayDelete && <Table.Th aria-label="Delete" />}
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {group.entries.map(entry => (
                    <Table.Tr key={entry.version}>
                      <Table.Td>
                        <Group gap="xs">
                          <Text size="sm">
                            {formatVersionLabel(entry.processor, entry.version)}
                          </Text>
                          {group.latestVersions.includes(entry.version) && (
                            <Badge size="xs" variant="light" color="green">
                              Latest
                            </Badge>
                          )}
                        </Group>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm">{formatBytes(entry.sizeBytes)}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm" c="dimmed">
                          {entry.uploadedAt ? entry.uploadedAt.relative() : '—'}
                        </Text>
                      </Table.Td>
                      {mayDelete && (
                        <Table.Td w={40}>
                          <ActionIcon
                            variant="subtle"
                            color="red"
                            aria-label={`Delete ${formatTargetLabel(entry.processor, entry.version, served)}`}
                            onClick={() =>
                              confirmDelete(entry.processor, entry.version)
                            }
                          >
                            <IconTrash size={16} aria-hidden="true" />
                          </ActionIcon>
                        </Table.Td>
                      )}
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </Stack>
        ))
      )}
    </Stack>
  )
}
