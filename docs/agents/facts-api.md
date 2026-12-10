# The facts API

<!-- Generated from the gateway's OpenAPI snapshot by the agent core's src/docs.test.ts; do not edit. -->

What the agent tools read: one gateway's nodes, values, alarms and checklists, and the
guide topics its packs ship. Each answer is `{"meta": ..., "data": ...}`; the tables
describe `data`. A route needs a session of at least the viewer role.

## GET `/api/v1/facts/packs`

Each installed pack and the topics it ships for agents: name, one-line summary and kind.

Returns: array of [PackGuide](#packguide)

## GET `/api/v1/facts/packs/{pack_id}/topics/{name}`

One topic of an installed pack, in full. An unknown pack or topic is a 404.

| Parameter | In | Type | Description |
|---|---|---|---|
| `pack_id` | path | string |  |
| `name` | path | string |  |

Returns: [PackTopicResponse](#packtopicresponse)

## GET `/api/v1/facts/snapshot`

Every commissioned node's values, active alarms and commissioning checklist, read at one time.

A node's values are what its `/advanced/values` serves and its checklist what
`/commissioning/{nodeId}/checklist` serves; this reads them together.

Returns: [SiteSnapshotResponse](#sitesnapshotresponse)

## Types

### PackGuide

An installed pack and the topics it ships for agents.

| Field | Type | Description |
|---|---|---|
| `id` | string | The pack's id |
| `topics` | array of [PackTopicSummary](#packtopicsummary) | The pack's topics in name order; empty when it ships none |

### PackTopicResponse

One topic in full.

| Field | Type | Description |
|---|---|---|
| `body` | string | The topic's Markdown, after its front matter |
| `kind` | one of `guide`, `operation` or null | 'guide' for reading, 'operation' for a task with steps; null when unstated |
| `name` | string | The topic's name, which is its file's name |
| `packId` | string | The pack the topic belongs to |
| `summary` | string | One line saying what the topic covers |

### SiteSnapshotResponse

Every node on the site, read at one time.

| Field | Type | Description |
|---|---|---|
| `asOf` | string (date-time) | The server's time when the snapshot was read |
| `nodes` | array of [SnapshotNode](#snapshotnode) | Every commissioned node, ordered by node id |

### PackTopicSummary

One topic, without its body.

| Field | Type | Description |
|---|---|---|
| `kind` | one of `guide`, `operation` or null | 'guide' for reading, 'operation' for a task with steps; null when unstated |
| `name` | string | The topic's name, which is its file's name |
| `summary` | string | One line saying what the topic covers |

### SnapshotNode

One node: what `/advanced/values`, its active alarms and its checklist say, read together.

| Field | Type | Description |
|---|---|---|
| `alarms` | array of [SnapshotAlarm](#snapshotalarm) | The alarms on the node's list, newest first: each live one, and each returned to normal that no one has acknowledged yet |
| `checklist` | [NodeChecklistResponse](#nodechecklistresponse) | What the node still needs before it is in service |
| `deviceId` | string | The node's radio address |
| `name` | string | The node's name |
| `nodeId` | string | The node |
| `online` | boolean | Whether the node is online |
| `quality` | one of `good`, `stale`, `bad` | How fresh the node's values are, as `/advanced/values` states it |
| `values` | map of name to map of name to [SnapshotValue](#snapshotvalue) | Every property the node reports, by feature set then property |

### SnapshotAlarm

One alarm on a node's list: live, or returned to normal and waiting to be acknowledged.

| Field | Type | Description |
|---|---|---|
| `acknowledged` | boolean | True once an operator has acknowledged it |
| `alarmId` | integer | The alarm's id on its node (0-63) |
| `message` | string | The alarm in words |
| `returnedToNormal` | boolean | True once its cause has cleared; only then can it be acknowledged, which archives it |
| `severity` | one of `critical`, `warning`, `info` | The gateway's severity tier, the one its telemetry and dashboards use |
| `startedAt` | string (date-time) | When the alarm started |
| `type` | AlarmType (one of `app_alarm`, `app_failure`, `bus_fault`, `high_temperature`, `humidity`, `low_battery`, `offline`, `safety_switch`, `sensor_failure`, `sensor_offline`) | The alarm's type, which names it |

### NodeChecklistResponse

What a node still needs before it is in service: the one list every client reads.

| Field | Type | Description |
|---|---|---|
| `complete` | boolean | True when every item is done |
| `items` | array of [ChecklistItem](#checklistitem) | The name first, then each commission setting in schema order, then, for a kind that has a service state, whether the node is in service |
| `nodeId` | string | The node |

### SnapshotValue

An object whose fields are not described in the schema.

### ChecklistItem

One thing a node needs before it is in service.

| Field | Type | Description |
|---|---|---|
| `action` | `put-in-service` or null | What an agent may do to complete this item: 'put-in-service' only on the in-service item of a kind whose service state moves no hardware; none where a person must act |
| `featureSet` | string or null | The feature set of the property the item stands for: the setting's, or for 'in_service' the service-state property's, which only PATCH /nodes/{id}/commissioned writes; none for the name |
| `kind` | one of `name`, `setting`, `in_service` | 'name': the node has a name other than the one it was given on discovery; 'setting': a setting its spec marks commission; 'in_service': the node is put in service (only for a kind that has a service state) |
| `label` | string | What to show a person |
| `propertyName` | string or null | The name of that property: the setting's, or the service state's; none for the name |
| `state` | one of `missing`, `pending`, `done` | 'done' once a write of it has synced on the node (for a name, once it is renamed); 'pending' while a write waits for the node to report it back; 'missing' otherwise. A value the node only reported itself, such as its default, is missing. |
