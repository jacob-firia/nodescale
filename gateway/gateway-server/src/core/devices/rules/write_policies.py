# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a pack adds to, or refuses in, a write to one of its feature sets.

Some properties only make sense written together. Picking one may always mean
writing another as well, and a property that is part of a composed whole may
not be written alone across the fleet, where the job would set half of it on
every device. Which properties those are is the pack's knowledge, not the
core's, so each pack declares a :class:`WritePolicy` per feature set
(``PackRegistration.write_policies``, keyed by the set's name) and the core's write paths ask
:data:`WRITE_POLICIES`:

- the property writes (the batch, the single property) add each *rider* the
  policy names for a property in the write, unless the write names that
  property itself, since the caller is then stating its value;
- the fleet property job refuses each property the policy lists in
  ``fleet_refusals``, with the reason given there;
- the write observer rebuilds a device's view model the moment a property the
  policy lists in ``optimistic`` is written, so the next read shows the
  pending value instead of waiting for the device's next poll;
- the property writes refuse, to a node that reports no ``app`` feature set,
  each value the policy lists for its property in ``requires_app_set``, with
  the reason given there, and send the rest of the batch.

A feature set has at most one policy: two packs declaring one for the same set
stop startup, so no write silently follows whichever registered last.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["WRITE_POLICIES", "WritePolicies", "WritePolicy"]


@dataclass(frozen=True)
class WritePolicy:
    """One feature set's write rules (the set is the key it is registered under).

    ``riders`` maps a property to the properties written with it, each with
    its value. ``fleet_refusals`` maps a property to why a fleet job may not
    write it (the reason is shown to whoever asked for the job).
    ``optimistic`` names the properties whose write the device's view model
    shows at once, as pending, rather than after the device's next poll.
    ``requires_app_set`` maps a property to the values a node that reports no
    ``app`` feature set is not sent, each with the reason.
    """

    riders: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    fleet_refusals: Mapping[str, str] = field(default_factory=dict)
    optimistic: frozenset[str] = frozenset()
    requires_app_set: Mapping[str, Mapping[Any, str]] = field(default_factory=dict)


class WritePolicies:
    """The installed policies, by feature set."""

    def __init__(self) -> None:
        self._by_set: dict[str, WritePolicy] = {}
        self._lock = threading.Lock()

    def install(self, policies: Iterable[tuple[str, WritePolicy]]) -> None:
        """Make these ``(feature set, policy)`` pairs the policies, replacing any installed before.

        Raises ``ValueError`` naming each feature set given two policies, and
        then leaves the installed ones as they were.
        """
        by_set: dict[str, WritePolicy] = {}
        twice: list[str] = []
        for feature_set, policy in policies:
            if feature_set in by_set:
                twice.append(feature_set)
            by_set[feature_set] = policy
        if twice:
            raise ValueError(f"more than one write policy for feature set(s) {sorted(set(twice))}")
        with self._lock:
            self._by_set = by_set

    def reset(self) -> None:
        with self._lock:
            self._by_set = {}

    def _get(self, feature_set: str) -> WritePolicy | None:
        with self._lock:
            return self._by_set.get(feature_set)

    def riders(self, feature_set: str, prop_name: str) -> dict[str, Any]:
        """The properties a write of this one carries with it, with their values."""
        policy = self._get(feature_set)
        return dict(policy.riders.get(prop_name, {})) if policy is not None else {}

    def with_riders(self, properties: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
        """The batch with every rider its properties carry, never over a property it names."""
        out: dict[str, dict[str, Any]] = {}
        for feature_set, props in properties.items():
            merged = dict(props)
            for prop_name in props:
                for rider, value in self.riders(feature_set, prop_name).items():
                    merged.setdefault(rider, value)
            out[feature_set] = merged
        return out

    def fleet_refusal(self, feature_set: str, prop_name: str) -> str | None:
        """Why the pack that owns this set refuses a fleet write of the property, or None."""
        policy = self._get(feature_set)
        return policy.fleet_refusals.get(prop_name) if policy is not None else None

    def split_requires_app_set(
        self, properties: Mapping[str, Mapping[str, Any]], *, has_app_set: bool
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
        """The batch less each write its set's policy keeps from a node without an ``app`` set, and why.

        Returns ``(the rest, {feature set: {property: reason}})``. A node that reports the ``app`` set
        (``has_app_set``) is sent the whole batch.
        """
        rest = {feature_set: dict(props) for feature_set, props in properties.items()}
        if has_app_set:
            return rest, {}
        refused: dict[str, dict[str, str]] = {}
        for feature_set, props in properties.items():
            policy = self._get(feature_set)
            if policy is None:
                continue
            for prop_name, value in props.items():
                reasons = policy.requires_app_set.get(prop_name, {})
                reason = next((why for only, why in reasons.items() if only == value), None)
                if reason is not None:
                    refused.setdefault(feature_set, {})[prop_name] = reason
                    del rest[feature_set][prop_name]
            if not rest[feature_set] and feature_set in refused:
                del rest[feature_set]
        return rest, refused

    def optimistic_writes(self) -> frozenset[tuple[str, str]]:
        """Every ``(feature set, property)`` whose write rebuilds the device's view model at once."""
        with self._lock:
            return frozenset(
                (feature_set, prop_name)
                for feature_set, policy in self._by_set.items()
                for prop_name in policy.optimistic
            )


#: The policies of the product the process composed.
WRITE_POLICIES = WritePolicies()
