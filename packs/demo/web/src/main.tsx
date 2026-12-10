// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { registerAppName } from '@iot/web-platform/shared/hooks'
import { App } from './app/app'
import { demoBrand } from './app/brand'
// Side-effect import: registers the composed packs' contributions (their pages
// among them) before the first render, when the router is built.
import './app/register-packs'

// Mantine v8 layered styles + the shared @iot/ui semantic tokens the theme
// factory (createIotTheme) consumes. tokens.css MUST load at/above the
// MantineProvider or themed AppShell/Card/Table surfaces fall back transparent.
import '@mantine/core/styles.layer.css'
import '@iot/ui/tokens.css'
// The site map (Devices → Site map): Leaflet's stylesheet and the platform's
// marker and control styles.
import '@iot/web-platform/widgets/site-map-viewer/ui/styles/leaflet.css'
import '@iot/web-platform/widgets/site-map-viewer/ui/styles/map-styles.css'
// The console's own font faces (all self-hosted: the console loads no font
// from the internet).
import './index.css'

// The product's name on the browser tab: "Page | NodeScale".
registerAppName(demoBrand.appName)

const root = document.getElementById('root')
if (!root) throw new Error('Root element not found')

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>
)
