# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway-side state that enriches a pack's per-device state resolver.

``GatewayContext`` is the context the core's view-model cache and context
service (``GatewayContextService``) hand each pack view-model builder. The
core fills the fields declared here; the pack that composes the product's
``ViewContextSource`` adds its own, declared by its own subclass of this
TypedDict. Every field is optional, so a resolver keeps working in minimal
tests and in a product whose packs add nothing.
"""

from __future__ import annotations

from typing import Any, TypedDict


class GatewayContext(TypedDict, total=False):
    """The fields of the gateway context the core fills for every device.

    All fields are optional — a resolver works without them.
    """

    # ISO-8601 timestamp of the last successful poll for offline-chain hint.
    last_seen_iso: str

    # Per-property sync state map produced by
    # ``PropertySyncManager.get_all_property_sync_states()``:
    # ``{feature_set: {prop_name: PropertySyncState}}``. Typed ``Any`` so a
    # caller holding either that nested map or a flat
    # ``dict[tuple[str, str], str]`` can build the TypedDict.
    sync_states: Any
