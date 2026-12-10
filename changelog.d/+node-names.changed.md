A mesh device the gateway keeps a record of is a node everywhere: "waypoint" is gone from the API, the pack contract, the connector's payload and the code. `nodeId` (`node_id`) is the gateway's id for a node's record, and `deviceId` (`device_id`) is the device's mesh identity, its MAC address. This is a breaking change for anything that reads or writes these names: API clients, receivers of the connector, pack code, scenarios and scripts. An SDK from this release deploys only to a gateway from this release. Old name -> new name, by where you meet it:

  - **Ids and names a gateway gives:**
    - A newly commissioned node's id `WP-AUTO-<device_id>` -> `node-<device_id>`. An id is opaque: an existing node keeps the id it has, and nothing reads meaning into its prefix.
    - A node's default name `WP-<n>` -> `N-<n>`.
  - **Gateway API routes:**
    - `/api/v1/waypoints` and everything under it -> `/api/v1/nodes`, with the path parameter `{waypoint_id}` -> `{node_id}` (for example `GET /api/v1/waypoints/{waypoint_id}/advanced/schema` -> `GET /api/v1/nodes/{node_id}/advanced/schema`, `POST /api/v1/waypoints/bulk/properties` -> `POST /api/v1/nodes/bulk/properties`).
    - `GET /api/v1/commissioning/{waypoint_id}/checklist` -> `GET /api/v1/commissioning/{node_id}/checklist`.
    - Each operationId follows its new path, and the OpenAPI tags `Waypoints`, `Waypoints - Bulk Operations` -> `Nodes`, `Nodes - Bulk Operations`.
    - The query parameters `waypointId`, `waypointStatus` -> `nodeId`, `nodeStatus`.
  - **Gateway API JSON fields** (and the console's API client):
    - `waypointId`, `waypointIds`, `waypointName`, `waypointStatus` -> `nodeId`, `nodeIds`, `nodeName`, `nodeStatus`, in every request and response that carries them (for example a rollout's or a multicast update's `nodeIds`, an alarm's `nodeId` and `nodeName`, a list row's `nodeStatus`, the facts snapshot's `nodeId`).
    - `totalWaypoints`, `onlineWaypoints`, `offlineWaypoints`, `outOfServiceWaypoints`, `expectedDownWaypoints` -> `totalNodes`, `onlineNodes`, `offlineNodes`, `outOfServiceNodes`, `expectedDownNodes`.
    - `rollbackWaypointIds` -> `rollbackNodeIds`; `observingWaypointCount` -> `observingNodeCount`.
    - The diagnostics' `waypoint_id` -> `node_id`.
    - Schema names: `Waypoint<X>` -> `Node<X>` (for example `WaypointDetail` -> `NodeDetail`, `WaypointSummaryFlat` -> `NodeSummaryFlat`, `GenericWaypointViewModel` -> `GenericNodeViewModel`), except `WaypointStatus` -> `NodeLiveStatus`.
    - Problem types `urn:problem-type:waypoint-not-found`, `waypoint-offline`, `waypoint-conflict`, `waypoint-decommissioning-error`, `unknown-waypoint` -> `urn:problem-type:node-not-found`, `node-offline`, `node-conflict`, `node-decommissioning-error`, `unknown-node`.
    - The audit log's actions `auto_commission_waypoint`, `commission_waypoint`, `decommission_waypoint`, `delete_waypoint`, `rename_waypoint`, `update_waypoint_name`, `update_waypoint_detached` -> `auto_commission_node`, `commission_node`, `decommission_node`, `delete_node`, `rename_node`, `update_node_name`, `update_node_detached`.
  - **The connector's payload**, whose schema `nodescale.connector/0` -> `nodescale.connector/1`:
    - An `alarm` event's `waypoint_id` -> `node_id`.
    - Events queued by an earlier build are dropped when the gateway upgrades, so a receiver never gets an event with the old key.
  - **The mock network and its scenarios**, where an id holds a device's MAC address:
    - `/api/v1/dev/mocknet/nodes/{node_id}` and the routes under it -> `/api/v1/dev/mocknet/nodes/{device_id}`.
    - The JSON field `nodeId` -> `deviceId` in the mock network's replies and in `WaitForRequest`, `StuckNodeStatus` and `FgetPayloadNodeEntry`; the schemas `CommissionNodeRequest`, `CommissionNodeResponse` -> `MockNetCommissionRequest`, `MockNetCommissionResponse`.
    - A scenario node's `node_id:` -> `device_id:`.
    - The console's label "Node ID" for this identity -> "Device ID".
  - **The pack contract:**
    - The response-model slots `waypoint_summary`, `waypoint_detail`, `commission_waypoint` -> `node_summary`, `node_detail`, `commission_node`.
    - A store record's scope `per_waypoint` -> `per_node`.
    - The context's `waypoint_view_models` -> `node_view_models`; `mark_dirty_by_waypoint` -> `mark_dirty_by_node`; an alarm-threshold source's `set_thresholds_for_waypoint`, `clear_waypoint` -> `set_thresholds_for_node`, `clear_node`.
    - In the gateway's Python modules, classes and functions, `waypoint` -> `node` (for example `src.core.devices.schemas.waypoint` -> `src.core.devices.schemas.node`, `WaypointConfig` -> `NodeConfig`, `WaypointDetail` -> `NodeDetail`, `WaypointViewModel` -> `NodeViewModel`), except `WaypointStatus` -> `NodeLiveStatus` (the model) and `NodeStatusVariant` (the union of a node's statuses), and `WaypointStatusEnum` -> `NodeStatusEnum`.
    - Names that `node` would collide with: the mesh's `NodeStatus` -> `ConnectionStatus`; the mock scenario's `NodeConfig`, `NodeSummary` -> `ScenarioNodeConfig`, `MockNodeSummary`.
  - **A pack's console pages:**
    - The web platform's modules `entities/waypoint` -> `entities/node` and `features/identify-waypoint` -> `features/identify-node`; hooks and types named `...Waypoint...` -> `...Node...`. The type alias `Waypoint` is removed: use `NodeDetail`.
    - CSS classes `waypoint-icon`, `custom-waypoint-marker` -> `node-icon`, `custom-node-marker`.

A 0.7.0 gateway starts with a fresh database. The database revisions in this release rename the node table and its columns in place, turn default names `WP-<n>` into `N-<n>` and rename the audit actions above, keeping every id; no other stored data is migrated.
