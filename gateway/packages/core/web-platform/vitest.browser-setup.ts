// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Browser mode runs in real Chromium — no jsdom mocks needed.
// Mantine CSS is injected for real rendering.
import '@mantine/core/styles.css'

// Disable all CSS animations/transitions so screenshot tests produce stable images.
// Mantine Skeleton uses a CSS @keyframes pulse that otherwise prevents screenshot stability.
const style = document.createElement('style')
style.textContent = `*, *::before, *::after {
  animation-duration: 0s !important;
  animation-delay: 0s !important;
  transition-duration: 0s !important;
  transition-delay: 0s !important;
}`
document.head.appendChild(style)
