// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * LocationSection Component
 *
 * Inline form for gateway location and site information:
 * - Site Name
 * - Gateway Latitude
 * - Gateway Longitude
 * - Timezone
 *
 * Declarative controls with explicit Save button (Primer pattern).
 *
 * A site whose location was never set has no coordinates, and the card says
 * "Location not set" with empty boxes. It never prefills a place: a filled-in
 * 0, 0 would be saved as the site the next time anyone saved the site name.
 */

import { useEffect, useCallback } from 'react'
import {
  TextInput,
  NumberInput,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Button,
  Alert,
  Group,
  Text,
} from '@mantine/core'
import { IconAlertCircle, IconMapPinOff } from '@tabler/icons-react'
import { useForm, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'

import { useGatewaySettings } from '@iot/web-platform/entities/settings'
import { useRoleMayDo } from '../../../shared/lib/roles'
import { LOCATION_NOT_SET } from '../../../shared/lib/site-location'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import { RestrictionNotice } from '../../../shared/ui/restriction-notice'
import {
  useUpdateLocation,
  useUpdateSiteName,
  useUpdateTimezone,
} from '../api/site-settings.mutations'
import { TIMEZONE_OPTIONS } from '../model/timezones'

const COLS_1_SM_2 = { base: 1, sm: 2 } as const
const SKELETON_W_FULL_XS_320 = { base: '100%', xs: 320 } as const
const SELECT_W_XS_320 = { xs: 320 } as const

/** An empty number box is no coordinate, not zero. */
const emptyAsNull = (value: unknown): unknown =>
  value === '' || value === undefined ? null : value

const BOTH_COORDINATES = 'Enter both latitude and longitude'

const locationFormSchema = z
  .object({
    siteName: z.string().min(1, 'Site name is required').max(100),
    gatewayLat: z.preprocess(
      emptyAsNull,
      z
        .number({ invalid_type_error: 'Latitude must be a number' })
        .min(-90, 'Latitude must be between -90 and 90')
        .max(90, 'Latitude must be between -90 and 90')
        .nullable()
    ),
    gatewayLng: z.preprocess(
      emptyAsNull,
      z
        .number({ invalid_type_error: 'Longitude must be a number' })
        .min(-180, 'Longitude must be between -180 and 180')
        .max(180, 'Longitude must be between -180 and 180')
        .nullable()
    ),
    timezone: z.string().min(1, 'Timezone is required'),
  })
  .superRefine((data, ctx) => {
    // Half a location is not a location: position-derived values need both.
    if (data.gatewayLat === null && data.gatewayLng !== null) {
      ctx.addIssue({
        code: 'custom',
        path: ['gatewayLat'],
        message: BOTH_COORDINATES,
      })
    }
    if (data.gatewayLng === null && data.gatewayLat !== null) {
      ctx.addIssue({
        code: 'custom',
        path: ['gatewayLng'],
        message: BOTH_COORDINATES,
      })
    }
  })

type LocationFormData = z.infer<typeof locationFormSchema>

export function LocationSection(): React.ReactElement {
  const { data: rawSettings, isLoading, error, refetch } = useGatewaySettings()
  const updateSiteNameMutation = useUpdateSiteName()
  const updateLocationMutation = useUpdateLocation()
  const updateTimezoneMutation = useUpdateTimezone()
  // Saving writes all three; a role that may not write one changes none.
  const mayEditSiteName = useRoleMayDo('PUT /api/v1/gateway/site-name')
  const mayEditLocation = useRoleMayDo('PUT /api/v1/gateway/location')
  const mayEditTimezone = useRoleMayDo('PUT /api/v1/gateway/timezone')
  const readOnly = !(mayEditSiteName && mayEditLocation && mayEditTimezone)

  const {
    register,
    control,
    handleSubmit,
    formState: { errors, isSubmitting, isDirty },
    reset,
  } = useForm<LocationFormData>({
    resolver: zodResolver(locationFormSchema),
    mode: 'onSubmit',
  })

  // Sync form with API data on load
  useEffect(() => {
    if (rawSettings) {
      reset({
        siteName: rawSettings.siteName ?? '',
        gatewayLat: rawSettings.gatewayLat ?? null,
        gatewayLng: rawSettings.gatewayLng ?? null,
        timezone: rawSettings.gatewayTimezone ?? 'UTC',
      })
    }
  }, [rawSettings, reset])

  // Combined error from any mutation for display
  const mutationError =
    updateSiteNameMutation.error ||
    updateLocationMutation.error ||
    updateTimezoneMutation.error

  const clearMutationErrors = useCallback(() => {
    updateSiteNameMutation.reset()
    updateLocationMutation.reset()
    updateTimezoneMutation.reset()
  }, [updateSiteNameMutation, updateLocationMutation, updateTimezoneMutation])

  const handleRefetch = useCallback(() => refetch(), [refetch])

  const onSubmit = useCallback(
    async (data: LocationFormData) => {
      await updateSiteNameMutation.mutateAsync(data.siteName)
      // Both empty: the location stays unset. The schema has already refused
      // one without the other.
      if (data.gatewayLat !== null && data.gatewayLng !== null) {
        await updateLocationMutation.mutateAsync({
          gatewayLat: data.gatewayLat,
          gatewayLng: data.gatewayLng,
        })
      }
      await updateTimezoneMutation.mutateAsync(data.timezone)
      reset(data)
    },
    [
      updateSiteNameMutation,
      updateLocationMutation,
      updateTimezoneMutation,
      reset,
    ]
  )

  const renderGatewayLat = useCallback(
    ({ field }: { field: { value: number | null } }) => (
      <NumberInput
        {...(field as Record<string, unknown>)}
        value={field.value ?? ''}
        label="Latitude"
        description="Between -90 and 90"
        min={-90}
        max={90}
        decimalScale={4}
        error={errors.gatewayLat?.message}
        disabled={readOnly}
      />
    ),
    [errors.gatewayLat?.message, readOnly]
  )

  const renderGatewayLng = useCallback(
    ({ field }: { field: { value: number | null } }) => (
      <NumberInput
        {...(field as Record<string, unknown>)}
        value={field.value ?? ''}
        label="Longitude"
        description="Between -180 and 180"
        min={-180}
        max={180}
        decimalScale={4}
        error={errors.gatewayLng?.message}
        disabled={readOnly}
      />
    ),
    [errors.gatewayLng?.message, readOnly]
  )

  const renderTimezone = useCallback(
    ({ field }: { field: object }) => (
      <Select
        {...(field as Record<string, unknown>)}
        label="Site Timezone"
        description="All users of this gateway see timestamps in this timezone."
        data={TIMEZONE_OPTIONS}
        error={errors.timezone?.message}
        searchable
        w={SELECT_W_XS_320}
        disabled={readOnly}
      />
    ),
    [errors.timezone?.message, readOnly]
  )

  if (error && !isLoading) {
    return (
      <Alert
        color="red"
        title="Unable to load location settings"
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
    )
  }

  if (isLoading) {
    return (
      <Stack gap="md">
        <Skeleton height={36} />
        <SimpleGrid cols={COLS_1_SM_2}>
          <Skeleton height={60} />
          <Skeleton height={60} />
        </SimpleGrid>
        <Skeleton height={36} w={SKELETON_W_FULL_XS_320} />
        <Skeleton height={36} width={130} />
      </Stack>
    )
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)}>
      <Stack gap="md">
        <RestrictionNotice operation="PUT /api/v1/gateway/site-name" />
        {mutationError && (
          <Alert
            color="red"
            icon={<IconAlertCircle size={16} aria-hidden="true" />}
            withCloseButton
            onClose={clearMutationErrors}
          >
            Failed to update location: {mutationError.message}
          </Alert>
        )}

        <TextInput
          label="Site name"
          error={errors.siteName?.message}
          disabled={readOnly}
          {...register('siteName')}
        />

        {!rawSettings?.locationSet && (
          <Alert
            color="yellow"
            variant="light"
            title={LOCATION_NOT_SET}
            icon={<IconMapPinOff size={16} aria-hidden="true" />}
          >
            The site map and the positions new devices start at both come
            from the site&apos;s coordinates. Until they are saved
            the gateway is not on the map and new devices have no position.
          </Alert>
        )}

        <SimpleGrid cols={COLS_1_SM_2}>
          <Controller
            name="gatewayLat"
            control={control}
            render={renderGatewayLat}
          />

          <Controller
            name="gatewayLng"
            control={control}
            render={renderGatewayLng}
          />
        </SimpleGrid>

        <Controller name="timezone" control={control} render={renderTimezone} />

        <Group justify="flex-end">
          <DisabledReason operation="PUT /api/v1/gateway/site-name">
            {refused => (
              <Button
                type="submit"
                loading={isSubmitting}
                disabled={refused || readOnly}
                variant={isDirty ? 'filled' : 'default'}
              >
                Save location
              </Button>
            )}
          </DisabledReason>
        </Group>
      </Stack>
    </form>
  )
}
