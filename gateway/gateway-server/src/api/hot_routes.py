# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every route a gateway-web screen polls, and what one request may cost.

Every screen reads by polling, so a route listed here is paid for once per open
tab per interval, on the event loop that also runs the mesh poller. A small
gateway host has roughly one core for all of it. The rule for every entry:
per-request cost must not grow with the number of devices. A whole-fleet answer
comes from a read model whose change token moves only when an input of the
answer changes -- a device merely being polled, or the clock ticking, must not
invalidate it, or a polling tab never hits the memo and every request rebuilds
every view model.

The core's list is ``hot_routes.json`` beside this module, and each pack that
serves polled routes keeps its own beside its code, in the same form, named by
its registration's ``hot_routes``. A product's hot routes are the core's
followed by its packs' (``manifest_paths``). Several readers share these files:
this loader, used by the read-path cost tests; a web app's polled-route check,
which fails when a screen polls a route missing from the lists or when a listed
route is no longer polled by anything; and the soak driver
(``tests/load/polling_soak.py``), which builds its per-screen load from them.

The read-path cost tests prove each entry by counting builds, never by timing.
``known_walk`` entries are debts: their number may only fall.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from src.composition.contract import PackRegistration

MANIFEST_PATH = Path(__file__).with_name("hot_routes.json")


class CostClass(StrEnum):
    """What one request to a hot route is allowed to cost."""

    FLEET_READ_MODEL = "fleet_read_model"
    """A reduction over the whole fleet, memoized on a change token. A read
    after a poll sweep in which nothing changed does no per-device work."""

    CACHE_PAGE = "cache_page"
    """A slice of a maintained per-device cache or read model. No per-device
    build on the request path."""

    PER_ENTITY = "per_entity"
    """One device, job, rollout or command. Cost independent of fleet size."""

    BOUNDED_HISTORY = "bounded_history"
    """A page or time window of history. Cost bounded by the page or window,
    not by how many devices or how much history exists."""

    CONSTANT = "constant"
    """Settings, status, one singleton's state. No fleet dependence."""

    KNOWN_WALK = "known_walk"
    """Walks the fleet per request. A recorded debt: exempt from the
    flat-cost test, and the number of such entries may only fall."""


@dataclass(frozen=True)
class HotRoute:
    """One polled route and the cost its request is allowed."""

    method: str
    path: str
    """The FastAPI path template, e.g. ``/api/v1/nodes/{node_id}/log``."""
    cost: CostClass
    served_by: str
    """What produces the answer, e.g. ``FleetAggregateService.kpi``."""
    cadence_s: float | None
    """The fastest steady cadence any screen polls this route at, in seconds.
    None when every polling site's cadence is computed at run time."""
    reason: str
    """One sentence: why the cost class is true."""
    query: str
    """Query string the cost tests read the route with, as a screen sends it."""
    request_time_fields: tuple[str, ...]
    """Dotted response fields computed per request (a clock reading, host CPU),
    left out when a served answer is compared with a from-scratch one."""
    soak_profiles: tuple[str, ...]
    """The soak driver's screen profiles that poll this route."""
    soak_paged: bool
    """The screen walks every page of the list, so the soak driver does too."""

    @property
    def key(self) -> str:
        return f"{self.method} {self.path}"


def _route(raw: dict[str, Any]) -> HotRoute:
    return HotRoute(
        method=raw["method"],
        path=raw["path"],
        cost=CostClass(raw["cost"]),
        served_by=raw["servedBy"],
        cadence_s=raw.get("cadenceS"),
        reason=raw["reason"],
        query=raw.get("query", ""),
        request_time_fields=tuple(raw.get("requestTimeFields", ())),
        soak_profiles=tuple(raw.get("soakProfiles", ())),
        soak_paged=bool(raw.get("soakPaged", False)),
    )


def manifest_paths(packs: Sequence[PackRegistration] = ()) -> tuple[Path, ...]:
    """A product's hot-route manifests: the core's, then each of ``packs``' that has one."""
    return (MANIFEST_PATH, *(pack.hot_routes for pack in packs if pack.hot_routes is not None))


def load_hot_routes(paths: Iterable[Path] = (MANIFEST_PATH,)) -> tuple[HotRoute, ...]:
    """Every hot route of ``paths``, in manifest order, the core's alone by default."""
    return tuple(_route(raw) for path in paths for raw in json.loads(path.read_text())["routes"])
