# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The firmware images a product's nodes take, as its packs list them.

A node's board has one or more chips whose firmware the gateway updates. The
board's pack names each in ``PackRegistration.image_targets``: the id the
library files its images under (``<id>-v<major>_<minor>.gbl``) and a rollout
keys it by, its words, the ``node`` set's properties that carry its goal,
version, progress and state, the byte a multicast header names it by, and how
the node applies it. The rollout, the multicast update, the library and the
console read this table, and none of them names a chip. The node's firmware
keeps the same table beside its board's code; the values here must match it.

The application bundle (``app``) is the core's own and never in the table.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

from src.core.firmware.constants import APP_PROCESSOR

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = [
    "APP_MULTICAST_TARGET",
    "IMAGE_TARGETS",
    "ImageApply",
    "ImageTarget",
    "ImageTargetProperties",
    "ImageTargets",
    "firmware_versions",
    "image_processors",
    "processor_sequence",
    "rollout_processors",
]

_ID = re.compile(r"^[a-z][a-z0-9]*$")

#: The multicast header's byte for an application bundle: the core's own.
APP_MULTICAST_TARGET = 3


class ImageApply(str, Enum):
    """How a node applies a target's image once it holds it."""

    SELF = "self"
    """The chip the node's core runs on. The node downloads the image, holds it
    armed, and installs it when the gateway writes its version to the commit
    property; the install reboots the node."""
    FED = "fed"
    """Another chip. The node stages the image and feeds that chip at once; no
    commit word, no armed hold."""


@dataclass(frozen=True)
class ImageTargetProperties:
    """The ``node`` set's properties for one target, by name.

    ``armed`` and ``commit`` belong to a ``SELF`` target only.
    """

    goal: str = ""
    current: str = ""
    progress: str = ""
    state: str = ""
    error: str = ""
    armed: str | None = None
    commit: str | None = None


@dataclass(frozen=True)
class ImageTarget:
    """One chip a board's node takes firmware for.

    Every field has a default, as every field of the pack contract does, so a
    field added later breaks no pack.
    """

    id: str = ""
    """The library kind and rollout key, and the prefix of its files: lower-case
    letters and digits, starting with a letter."""
    label: str = ""
    """The chip as an operator reads it, such as its part name."""
    tag: str = ""
    """The short form a reason names its version by ("Main 7.1")."""
    description: str = ""
    """One sentence on what the chip does, for the console."""
    apply: ImageApply = ImageApply.FED
    multicast_target: int | None = None
    """The byte a multicast header names this target by; None when the board's
    receiver takes no image for it."""
    properties: ImageTargetProperties = field(default_factory=ImageTargetProperties)


class ImageTargets:
    """The installed targets, in the order their packs list them."""

    def __init__(self) -> None:
        self._targets: tuple[ImageTarget, ...] = ()
        self._lock = threading.Lock()

    def install(self, targets: Iterable[ImageTarget]) -> None:
        """Make these the targets, replacing any installed before.

        Two packs may list the same target, field for field; it is kept once.
        Raises ``ValueError`` naming every fault (a malformed id, the core's
        ``app``, one id given two ways, a property the ``node`` set lacks, an
        armed or commit property on a fed target or none on a self target,
        more than one self target, a multicast byte two targets share), and then
        leaves the installed ones as they were.
        """
        by_id: dict[str, ImageTarget] = {}
        faults: list[str] = []
        for target in targets:
            known = by_id.get(target.id)
            if known is not None:
                if known != target:
                    faults.append(f"{target.id!r} is listed twice, differently")
                continue
            by_id[target.id] = target
            faults.extend(_faults(target))
        selves = [t.id for t in by_id.values() if t.apply is ImageApply.SELF]
        if len(selves) > 1:
            faults.append(f"more than one self-applied target: {selves}")
        bytes_seen: dict[int, str] = {}
        for t in by_id.values():
            if t.multicast_target is None:
                continue
            other = bytes_seen.setdefault(t.multicast_target, t.id)
            if other != t.id:
                faults.append(f"{other!r} and {t.id!r} share multicast byte {t.multicast_target}")
        if faults:
            raise ValueError("image target(s): " + "; ".join(faults))
        with self._lock:
            self._targets = tuple(by_id.values())

    def reset(self) -> None:
        with self._lock:
            self._targets = ()

    def all(self) -> tuple[ImageTarget, ...]:
        with self._lock:
            return self._targets

    def ids(self) -> tuple[str, ...]:
        return tuple(t.id for t in self.all())

    def get(self, target_id: str) -> ImageTarget | None:
        return next((t for t in self.all() if t.id == target_id), None)

    def applies_self(self, target_id: str) -> bool:
        """Whether ``target_id`` is the chip the node's core runs on."""
        target = self.get(target_id)
        return target is not None and target.apply is ImageApply.SELF

    def applies_fed(self, target_id: str) -> bool:
        """Whether ``target_id`` is a chip the node feeds."""
        target = self.get(target_id)
        return target is not None and target.apply is ImageApply.FED

    def self_target(self) -> ImageTarget | None:
        """The chip the node's core runs on, or None when no pack lists one."""
        return next((t for t in self.all() if t.apply is ImageApply.SELF), None)

    def sequence(self) -> tuple[ImageTarget, ...]:
        """The targets in the order an update applies them: each fed chip first,
        then the core's own chip, whose install reboots the node and would
        break off a feed still running."""
        targets = self.all()
        return (
            *(t for t in targets if t.apply is ImageApply.FED),
            *(t for t in targets if t.apply is ImageApply.SELF),
        )


def _faults(target: ImageTarget) -> list[str]:
    name = repr(target.id)
    faults: list[str] = []
    if not _ID.match(target.id) or target.id == APP_PROCESSOR:
        faults.append(f"{name}: an id is [a-z][a-z0-9]* and not the core's {APP_PROCESSOR!r}")
    if not target.label:
        faults.append(f"{name} has no label")
    props = target.properties
    roles = ("goal", "current", "progress", "state", "error")
    faults.extend(f"{name} names no {role} property" for role in roles if not getattr(props, role))
    if target.apply is ImageApply.SELF and not (props.armed and props.commit):
        faults.append(f"{name} is self-applied and names no armed or commit property")
    if target.apply is ImageApply.FED and (props.armed or props.commit):
        faults.append(f"{name} is fed and names an armed or commit property")
    if target.multicast_target is not None and not 0 < target.multicast_target < 256:
        faults.append(f"{name}: multicast byte {target.multicast_target} is not 1-255")
    if target.multicast_target == APP_MULTICAST_TARGET:
        faults.append(f"{name}: multicast byte {APP_MULTICAST_TARGET} is the application bundle's")
    faults.extend(f"{name}: {fault}" for fault in _missing_properties(props))
    return faults


def _missing_properties(props: ImageTargetProperties) -> list[str]:
    """Each named property the ``node`` set lacks."""
    from src.mesh.features_desc import NODE_SET, get_registry

    registry = get_registry()
    names = (props.goal, props.current, props.progress, props.state, props.error, props.armed, props.commit)
    return [f"the {NODE_SET} set has no {name!r}" for name in names if name and not _has(registry, name)]


def _has(registry: Any, name: str) -> bool:
    from src.mesh.features_desc import NODE_SET

    try:
        registry.get_key(NODE_SET, name)
    except (KeyError, ValueError):
        return False
    return True


#: The targets of the product the process composed.
IMAGE_TARGETS = ImageTargets()


def image_processors() -> list[str]:
    """The image kinds a rollout targets, as the packs list them."""
    return list(IMAGE_TARGETS.ids())


def rollout_processors() -> list[str]:
    """Every kind a rollout targets: the images, then the application bundle."""
    return [*IMAGE_TARGETS.ids(), APP_PROCESSOR]


def processor_sequence() -> list[str]:
    """The order a node's kinds update in, in a rollout and a multicast update
    alike: the images (see :meth:`ImageTargets.sequence`), then the application,
    which comes after the core it runs on so an update of both installs it on the
    new core."""
    return [*(t.id for t in IMAGE_TARGETS.sequence()), APP_PROCESSOR]


def firmware_versions(node_data: Mapping[str, Any] | None) -> dict[str, float | None]:
    """Each image target's running version in a node's ``node`` set, by target id."""
    data = node_data or {}
    versions: dict[str, float | None] = {}
    for target in IMAGE_TARGETS.all():
        value = data.get(target.properties.current)
        versions[target.id] = float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None
    return versions
