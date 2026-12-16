<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Adding a property

A property is one value in a feature set: a reading a node reports, or a setting the gateway
writes. This page lists every file a new property touches, in order, for any pack. The rules for
changing a feature set (permanent keys, tombstones, deadband modes, what fits in NV) are in
[`AppGuide.md` §3.7](../firmware/python/docs/AppGuide.md#37-rules-for-changing-a-feature-set),
and this page does not repeat them. [`architecture.md`](architecture.md) is the map of the parts
named here.

The core need not know the new property: a node builds each feature set from the schema its
application registers, so no change here needs a core release.

## Where the feature set lives

The steps depend on where the feature set is declared:

- **In the application**, as `sets/<set>.json` in the application's folder. The change is the
  application's alone: no change to `shared/` and no gateway release, since the gateway learns
  the set from the bundle when the bundle is uploaded to it.
- **In the pack's data-model fragment**, the Python file that `spec.dataModel.fragment` names in
  the pack's `pack.yaml`. The gateway compiles the fragment in, so the change also ships in a
  gateway image.

## A set the application declares

1. **The declaration.** Add the property to `sets/<set>.json` at the next free key (1 to 255).
   The format is [`shared/spec/set_v1.py`](../shared/spec/set_v1.py), and
   [`AppGuide.md` §3.6](../firmware/python/docs/AppGuide.md#36-how-an-applications-feature-sets-reach-a-node)
   has an example.
2. **Its display facts.** Add its label, unit and range under the set's `props` in the
   application's `spec.json`, keyed by the property's key.
3. **The application.** Set it from `main.py` with `dm.set(<set>, <set>.<NAME>, value)`, and add
   a test in the application's `tests/`.
4. **An alarm, if it has one.** Give its bit a label and severity in the alarm block of the
   application's `spec.json`. That block is the only source of the set's alarms: the gateway's
   alarm catalog is for compiled sets.
5. **Check and ship.** `nodescale app test`, `nodescale app check` and `nodescale app build`
   (the [SDK README](../firmware/python/sdk/README.md)), then upload the bundle on the gateway's
   firmware page and send it to the nodes.

## A set in the pack's fragment

1. **The model.** Append a `PropDescriptor` to the set's `FeatureSet` in the pack's fragment, at
   the next free key. Its name and key go under the set in the `property_inventory` of the
   pack's allocation lock, `packs/<pack>/feature_allocation.lock.yaml`: from
   `gateway/gateway-server`, run
   `UPDATE_ALLOCATION_LOCK=1 uv run pytest tests/unit/architecture/test_allocation_lock.py`,
   which rewrites the inventory, and commit the diff. Without the variable the same test fails
   while a lock and the fragments disagree. A product's own pack runs the same check from the
   product's test, which subclasses `AllocationLockChecks`
   ([`tests/_allocation_lock.py`](../gateway/gateway-server/tests/_allocation_lock.py)). The
   generated modules of the core's sets and the reference pack's are committed under
   [`firmware/python/gen/nodescale_features/`](../firmware/python/gen/nodescale_features/); regenerate
   them with
   `python3 shared/features_desc.py --generate-mpy --output-dir firmware/python/gen/nodescale_features`.
   Any other pack's module is written into the bundle when it is built (step 6).
2. **Its display facts.** Add its label, unit and range, keyed by the property's key, in the
   application's `spec.json` and in the spec file the fragment names (the `spec=` argument of its
   `Fragment`, such as `shared/spec/sets/<pack>.spec.json`). The gateway refuses to start when a
   spec names a key its fragment does not have, so the model comes first.
3. **The application.** Read the value and `dm.set` it in `main.py`, and add a host test for it.
4. **The mock node**, if the pack has one under
   [`gateway/gateway-server/src/simulation/mock/nodes/`](../gateway/gateway-server/src/simulation/mock/nodes/):
   give it a value for the property, so the mock fleet and the gateway's tests see it.
5. **An alarm, if it has one.** Append its bit to the set's alarm enum in the fragment, give the
   bit a label and severity under `alarms` in both spec files, and add an entry for it to the
   alarm catalog the pack's `PackRegistration` returns (`alarm_catalogs`, in
   [`src/composition/contract.py`](../gateway/gateway-server/src/composition/contract.py)).
   The catalog's completeness check fails on a bit it does not map.
6. **Check and ship.** `make test` runs every suite. `git grep` the set's name under `gateway/`
   for any copy kept by hand (scenarios, fixtures, a golden corpus). Build the bundle with
   `python3 firmware/python/tools/bundle.py build <app>` (add `--fragment <path>` for a pack whose
   module is not committed), send a gateway image to the gateways, and then the bundle to the
   nodes.

## The console

The console needs no change for the property to appear on a node's settings and values page: it
reads each set's properties and display facts from
`GET /api/v1/nodes/{id}/advanced/schema`. A card of its own is a change in the pack's console
pages, in its web side (the reference application's is [`packs/demo/web/`](../packs/demo/web/)).

## Examples

The reference application's walkthrough,
[`packs/demo/docs/walkthrough.md`](../packs/demo/docs/walkthrough.md), names the files these
steps touch for its `envsns` set, which its pack's fragment holds. The actuator application
declares its set itself: [`sets/actuator.json`](../packs/actuator/apps/actuator/sets/actuator.json)
and [`spec.json`](../packs/actuator/apps/actuator/spec.json) beside its `main.py`
([`Actuator.md`](../firmware/python/docs/Actuator.md) section 6).
