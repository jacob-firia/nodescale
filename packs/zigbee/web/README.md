<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# @iot/zigbee-web, the Zigbee page

The console's Zigbee page, as a `WebPack` a gateway console composes: one route, `/zigbee`, and
one rail entry, Zigbee, shown while the gateway's 2.4 GHz radio runs Zigbee
(`NavContext.radios` has `2p4ghz` running `zigbee`). Its API is the Zigbee pack's, in the gateway
server ([`../README.md`](../README.md)). The reference console composes it
(`packs/demo/web/src/app/register-packs.ts`).

```ts
import { zigbeeWebPack } from '@iot/zigbee-web'

composeWebPack(
  zigbeeWebPack({
    apiBase: () => `${prefix}/api`, // the gateway's /api, with any proxy prefix
    useRole: () => roleFromUser(useCurrentUser().data), // a hook
  })
)
```

Each console knows where its API is and who is signed in its own way, so it passes both in.

## The page

- **Devices**: a table of the paired devices: name, IEEE address, model and vendor, power source
  and battery, link quality, last seen, availability. Polled every 5 s (15 s while Zigbee is
  unavailable).
- **Device detail**: a drawer with the device's latest state as raw JSON and its features as
  Zigbee2MQTT exposes them. Nothing is specific to a kind of device.
- **Network**: Zigbee2MQTT online or offline and its version, the channel, PAN ID and extended PAN
  ID, the coordinator's stack, firmware and address (hidden from a viewer). Never the network key,
  which the API never sends.
- **Actions**, drawn only for a role the gateway's route roles allow (an operator or the owner;
  the API refuses them for anyone else too): permit join for 120 s with a countdown, rename,
  re-interview, reconfigure, remove and force remove, each remove confirmed first.

When Zigbee is unavailable (no broker, or Zigbee2MQTT not running) the page says so in the
gateway's words.

| File | What it is |
|---|---|
| `src/index.ts` | `zigbeeWebPack(options)`, `zigbeeRunning(context)`, `ZIGBEE_PATH` |
| `src/api.ts` | `createZigbeeApi(apiBase)`: the typed calls, validated with the generated Zod schemas |
| `src/zigbee.queries.ts` | The React Query reads and writes |
| `src/zigbee.page.tsx` | The page |

The page's code is lazy: it loads the first time `/zigbee` is visited. The API client is its own
fetch rather than the console's, so a 503 from Zigbee is not counted as the gateway being down.

## Types

`pnpm generate:api` (also run on install) generates `src/generated/` from the reference
application's committed OpenAPI snapshot (`gateway/gateway-server/tests/snapshots/demo.openapi.json`),
filtered to the operations under `/api/v1/zigbee`. After changing the pack's routes, refresh the
snapshot, then run `pnpm generate:api` here.

```bash
pnpm typecheck && pnpm lint && pnpm test
```
