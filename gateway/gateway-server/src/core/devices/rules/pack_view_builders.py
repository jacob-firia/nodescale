# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""View-model builders packs contribute for their own device kinds.

The node view-model builder knows the kinds the platform builds itself
(:data:`CORE_BUILT_KINDS`). A pack that adds a device kind adds its variant to
the response union (``PackRegistration.view_model_variants``) and, through
``PackRegistration.view_model_builders``, the function that builds it. The
composition root installs those here; the builder asks before it falls back
to the generic variant.

A pack builder takes the node, the fields every variant shares (already
built), and what the caller had beyond the node (:class:`PackViewInputs`), and
returns its variant::

    def build(node, base: dict[str, Any], inputs: PackViewInputs) -> MyKindViewModel:
        return MyKindViewModel(**base, my_kind=summarize(node.get_feature_data("myset")))

A builder may override a shared field its kind decides itself (one built from
the kind's own feature data), by building its variant from an amended copy.

Composition refuses a builder for a core-built kind, a kind two packs both
build, and a kind whose variant the product does not compose
(``src.composition.conflicts``).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime

    from src.core.devices.rules.node_view_model_base import NodeViewModelBase

__all__ = ["CORE_BUILT_KINDS", "PACK_VIEW_BUILDERS", "PackViewBuilder", "PackViewBuilders", "PackViewInputs"]


@dataclass(frozen=True, slots=True)
class PackViewInputs:
    """What the view-model builder was given beyond the node.

    ``now`` is the build time; ``sync_states`` the device's property sync
    states by feature set and property (``None`` when the caller has none);
    ``context`` the gateway context the caller passed for the device (the
    core's per-device fields and what the product's view context adds, as one
    mapping), or ``None``.
    """

    now: datetime
    sync_states: Mapping[str, Mapping[str, Any]] | None = None
    context: Mapping[str, Any] | None = None


#: (node, the fields every variant shares, the caller's inputs) -> the kind's variant.
PackViewBuilder = Callable[[Any, dict[str, Any], PackViewInputs], "NodeViewModelBase"]

#: The kinds ``build_node_view_model`` builds itself; no pack may build one.
#: An architecture test holds the builder to this list, so a new kind comes
#: through a pack.
CORE_BUILT_KINDS: frozenset[str] = frozenset({"unknown"})


class PackViewBuilders:
    """The installed pack builders, by device kind."""

    def __init__(self) -> None:
        self._by_kind: dict[str, PackViewBuilder] = {}
        self._lock = threading.Lock()

    def install(self, builders: Iterable[tuple[str, PackViewBuilder]]) -> None:
        """Make these the builders, replacing any a previous composition installed."""
        by_kind = dict(builders)
        with self._lock:
            self._by_kind = by_kind

    def get(self, kind: str) -> PackViewBuilder | None:
        with self._lock:
            return self._by_kind.get(kind)

    def kinds(self) -> Mapping[str, PackViewBuilder]:
        with self._lock:
            return dict(self._by_kind)

    def reset(self) -> None:
        with self._lock:
            self._by_kind = {}


#: The builders of the product the process composed.
PACK_VIEW_BUILDERS = PackViewBuilders()
