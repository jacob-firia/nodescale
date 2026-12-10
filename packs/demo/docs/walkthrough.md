<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Walkthrough: one reading, from the sensor to the console

This follows one temperature reading through the reference application, the `envsensor` node
app and its `demo` pack, and then names the files a new `envsns` property touches.
[`architecture.md`](../../../docs/architecture.md) is the map of the parts named here, and
[`adding-a-property.md`](../../../docs/adding-a-property.md) the steps for a property in any pack.

## 1. The node reads the sensor

The app is [`apps/envsensor/`](../apps/envsensor/). On a node
with a Sensirion SHT40 board, [`main.py`](../apps/envsensor/main.py) reads the
sensor every `sample_interval` seconds (10 by default) through the driver
[`firmware/python/lib/sht4x.py`](../../../firmware/python/lib/sht4x.py), and sets three
properties of the `envsns` feature set:

```python
dm.set(envsns, envsns.AIR_TEMP, t)
dm.set(envsns, envsns.HUMIDITY, rh)
dm.set(envsns, envsns.SENSOR_OK, ok)
```

It then works out which alarms are active
([`envalarms.py`](../apps/envsensor/envalarms.py)): too hot, too cold, too
humid, too dry, each against a threshold with hysteresis, and the sensor board missing.
[`firmware/python/docs/EnvSensor.md`](../../../firmware/python/docs/EnvSensor.md) is the app's full
description.

## 2. The data model says what `envsns` is

`envsns` is declared once, in [`features_demo.py`](../features_demo.py), at
feature key 64 in the demo pack's key range. Its properties include:

| Key | Property | Access | Default |
|---|---|---|---|
| 1 | `air_temp` | read-only, reported when it moves by 1.0 | NaN |
| 2 | `humidity` | read-only, reported when it moves by 1.0 | NaN |
| 3 | `sensor_ok` | read-only | false |
| 4 | `sample_interval` | written by the gateway, kept in flash | 10 s |
| 6 | `temp_high` | written by the gateway, kept in flash | 60.0 |
| 21 | `alarms_active` | read-only | |

How the console shows each one (label, unit, range, the alarm labels and severities) is in the
pack's spec file [`demo.spec.json`](../demo.spec.json): one file, which the fragment beside it
reads, and which the app's `spec.json` and the spec vector
`shared/spec/vectors/envsns.spec.json` link to. The app
imports the generated module `nodescale_features.envsns`, so its names cannot drift from the model.

## 3. The node reports it over the mesh

The node's C core holds the property values. The gateway polls each node with a CoAP `get`
request on port 5683; the reply is a CBOR map of what changed since the last reply, so a new
`air_temp` travels only when it has moved past its deadband. The same request carries any writes
the gateway wants applied.
[`firmware/docs/GatewayProtocol.md`](../../../firmware/docs/GatewayProtocol.md) has the exact
framing.

## 4. The gateway takes it in

In the gateway server, the poll loop (`src/mesh/gateway.py`) decodes the reply with the decoder
built from the same data model and updates the node's **twin**: the values it reported, beside the
values the gateway wants it to hold. The demo pack
([`gateway/gateway-server/src/packs/demo/registration.py`](../../../gateway/gateway-server/src/packs/demo/registration.py))
tells the platform what an environment sensor is: its device kind (`env_sensor`), its alarm
catalog (which `alarms_active` bit is which alarm, in
[`src/packs/demo/alarms.py`](../../../gateway/gateway-server/src/packs/demo/alarms.py), each
bit's severity read from the spec), its
view model, and the trend series it keeps from each poll with a route for its chart,
`GET /api/v1/devices/{id}/environment-trends`.
[`packs/demo/pack.yaml`](../pack.yaml) names every piece of the pack.

With no radio, the gateway runs mock nodes instead, in the same process:
[`src/simulation/mock/nodes/envsensor.py`](../../../gateway/gateway-server/src/simulation/mock/nodes/envsensor.py)
answers the same requests with readings that drift, and the scenario
[`demo.yaml`](../../../gateway/gateway-server/src/simulation/mock/scenarios/builtin/demo.yaml)
places ten of them (cold rooms, a dock, aisles, a server room, an office).

## 5. The console and agents read it

The gateway serves each node's values and schema over HTTP:

- `GET /api/v1/nodes/{id}/advanced/values`: every property's reported and wanted value;
- `GET /api/v1/nodes/{id}/advanced/schema`: each set's properties and display facts;
- `GET /api/v1/facts/snapshot`: every node's values, active alarms and commissioning checklist in
  one read, for a dashboard or an agent.

The reference console,
[`packs/demo/web/`](../web/), shows an
environment sensor's page from
[`EnvSensorCards.tsx`](../web/src/env-sensor/EnvSensorCards.tsx)
and its trend chart from
[`src/env-sensor/trend-card/`](../web/src/env-sensor/trend-card/).
An agent reads the pack's own topics,
[`environment-sensor.md`](../agent/environment-sensor.md) and
[`change-an-alarm-threshold.md`](../agent/change-an-alarm-threshold.md).

## Try it

From the repository root, `make setup`, `make build` and `make demo` (the
[README](../../../README.md)) start the gateway with the mock fleet at `http://localhost:8000`.
Claim it with a setup code (`cd gateway/gateway-server && uv run gw-setup-code new`) and open a
sensor in the console. To read the API with `curl` on a machine nobody else can reach, start it
with sign-in turned off instead (`DEV_DISABLE_AUTH=true make demo`; every request then acts as
an owner):

```bash
curl -s localhost:8000/api/v1/nodes                           # the nodes and their ids
curl -s localhost:8000/api/v1/nodes/<id>/advanced/values      # one node's envsns values
curl -s -X PATCH localhost:8000/api/v1/nodes/<id>/advanced/properties/envsns/temp_high \
     -H 'content-type: application/json' -d '{"value": 15}'       # a threshold below the reading
```

After the node's next poll the write is reported back, and since the reading is above the new
threshold, the too-hot alarm's bit appears in `alarms_active` and the alarm in the console.

## Add a property to `envsns`

`envsns` is a set in the demo pack's fragment, so a new property follows the steps for a
fragment's set in [`adding-a-property.md`](../../../docs/adding-a-property.md). For this pack the
files are:

| Step | File |
|---|---|
| The model | [`features_demo.py`](../features_demo.py), the `envsns` inventory in [`feature_allocation.lock.yaml`](../feature_allocation.lock.yaml), and the committed module [`nodescale_features/envsns.py`](../gen/nodescale_features/envsns.py), which the generator writes through its link in `firmware/python/gen/nodescale_features/` |
| Display facts | the pack's [`demo.spec.json`](../demo.spec.json), which the fragment beside it reads and the app's `spec.json` links to |
| The app | [`main.py`](../apps/envsensor/main.py), with a host test beside `firmware/python/tests/test_envalarms.py` |
| The mock node | [`envsensor.py`](../../../gateway/gateway-server/src/simulation/mock/nodes/envsensor.py) |
| An alarm | `ENVSNS_ALARM_ENUM` in the fragment, its label and severity in both spec files, and `ENVSNS_ALARM_TYPE_MAP` in the pack's alarm catalog [`src/packs/demo/alarms.py`](../../../gateway/gateway-server/src/packs/demo/alarms.py) |
| The bundle | `python3 firmware/python/tools/bundle.py build envsensor` |

[`EnvSensor.md` §3.2](../../../firmware/python/docs/EnvSensor.md#32-how-the-feature-set-may-change)
works one such change, a pressure reading at key 11. A card of its own for the new property goes
in the demo console's `src/pages/device-detail/`.
