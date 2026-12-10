// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Material Symbols icons used in the console.
 *
 * Thin wrappers around raw SVG paths from Google Material Symbols Outlined.
 * Each component accepts the same {size} prop as @tabler/icons-react so it
 * can be used interchangeably in the rail, toolbars, etc.
 */

import type { IconProps } from '@tabler/icons-react'

function MaterialIcon({
  size = 24,
  stroke: _stroke,
  d,
  ...rest
}: IconProps & { d: string }) {
  const s = typeof size === 'string' ? parseInt(size, 10) || 24 : size
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      height={s}
      width={s}
      viewBox="0 -960 960 960"
      fill="currentColor"
      aria-hidden="true"
      {...rest}
    >
      <path d={d} />
    </svg>
  )
}

export function IconDeviceHub(props: IconProps) {
  return (
    <MaterialIcon
      d="M120-120v-200h160l160-160v-128q-36-13-58-43.5T360-720q0-50 35-85t85-35q50 0 85 35t35 85q0 38-22 68.5T520-608v128l160 160h160v200H640v-122L480-402 320-242v122H120Z"
      {...props}
    />
  )
}

export function IconDeployedCodeUpdate(props: IconProps) {
  return (
    <MaterialIcon
      d="m720-80 120-120-28-28-72 72v-164h-40v164l-72-72-28 28L720-80ZM480-800 243-663l237 137 237-137-237-137ZM120-321v-318q0-22 10.5-40t29.5-29l280-161q10-5 19.5-8t20.5-3q11 0 21 3t19 8l280 161q19 11 29.5 29t10.5 40v159h-80v-116L479-434 200-596v274l240 139v92L160-252q-19-11-29.5-29T120-321ZM578.5-58.5Q520-117 520-200t58.5-141.5Q637-400 720-400t141.5 58.5Q920-283 920-200T861.5-58.5Q803 0 720 0T578.5-58.5ZM480-491Z"
      {...props}
    />
  )
}
