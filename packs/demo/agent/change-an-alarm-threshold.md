---
name: change-an-alarm-threshold
summary: Set a temperature or humidity alarm threshold on an environment sensor node and confirm the node took it.
kind: operation
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Change an alarm threshold

1. Find the node and read its current values:
   `GET /api/v1/nodes/{id}/advanced/values`. Note `envsns.air_temp` (or `humidity`) and the
   threshold you will change.
2. Check the new value against the range the schema gives
   (`GET /api/v1/nodes/{id}/advanced/schema`, set `envsns`). A value outside it is refused
   by the node and would stay pending.
3. Write it: `PATCH /api/v1/nodes/{id}/advanced/properties/envsns/temp_high` with
   `{"value": 30}` (or `temp_low`, `hum_high`, `hum_low`).
4. Read the values again after the node's next poll. The property's sync state is `synced` when
   the node reported the new value; `pending` means it has not yet.
5. A threshold the current reading is already past trips its alarm on the next reading: the
   alarm's bit appears in `envsns.alarms_active`. Say so to the operator, since they may not
   expect it.

To undo, write the old value back the same way.
