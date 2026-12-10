# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The response fields a pack fills from its own feature sets.

The core builds a device's list row and its detail from what every node
reports. A field read from one pack's feature set is that pack's knowledge, so the pack
declares a :class:`FeatureSetFields` for the set
(``PackRegistration.feature_set_fields``, keyed by the set's name) and the
core's builders ask :data:`FEATURE_SET_FIELDS`: each declared set the device
has reported fills its fields, which the builder lays over the ones it built
itself. A set may so decide a core field too (a lamp the set drives). One
declaration given for several sets (a kind whose readings span two) runs once,
for a device that reported any of them.

The fields a pack fills must be fields of the response model the product
serves (``PackRegistration.response_models``), which is installed here with the
declarations (``summary_model``, ``detail_model``) so the core builds each
response from the model that declares them; a field the model does not declare
is not served.

A feature set has at most one declaration: two packs declaring one for the
same set stop startup, and two sets of one device filling the same field is
refused at the build, naming both, so no field silently follows whichever set
came last.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

__all__ = [
    "FEATURE_SET_FIELDS",
    "DetailContext",
    "DetailFields",
    "FeatureSetFields",
    "FeatureSetFieldsRegistry",
    "SummaryFields",
]

#: (the node or None, every feature set the device reported) -> the list-row fields.
SummaryFields = Callable[[Any, Mapping[str, dict[str, Any]]], Mapping[str, Any]]


@dataclass(frozen=True)
class DetailContext:
    """What a detail declaration may read beyond the node: the device's own records."""

    #: The node the detail is for.
    node_id: str
    #: The node's alarm manager, or None when it has none.
    alarm_manager: Any
    #: The database session the request holds, for a pack's own tables.
    session: Any


#: (the node or None, every feature set the device reported, the context) -> the detail fields.
DetailFields = Callable[[Any, Mapping[str, dict[str, Any]], DetailContext], Mapping[str, Any]]


@dataclass(frozen=True)
class FeatureSetFields:
    """What one feature set fills in the core's responses (the set is the key it is registered under).

    ``summary`` gives the fields of a device's list row (``GET /api/v1/nodes``)
    from the node, which is None for a device never polled, and the feature sets
    the device reported. It runs only for a device that reported the set, and
    once however many of the sets it is registered under the device reported.

    ``detail`` gives the fields of the device's detail
    (``GET /api/v1/nodes/{node_id}``) the same way, with the device's
    records in a :class:`DetailContext`.
    """

    summary: SummaryFields | None = None
    detail: DetailFields | None = None


class FeatureSetFieldsRegistry:
    """The installed declarations, by feature set."""

    def __init__(self) -> None:
        self._by_set: dict[str, FeatureSetFields] = {}
        self._summary_model: type[Any] | None = None
        self._detail_model: type[Any] | None = None
        self._lock = threading.Lock()

    @property
    def summary_model(self) -> type[Any] | None:
        """The list-row model the product serves, or None when none is installed (the core's)."""
        return self._summary_model

    @property
    def detail_model(self) -> type[Any] | None:
        """The detail model the product serves, or None when none is installed (the core's)."""
        return self._detail_model

    def install(
        self,
        declarations: Iterable[tuple[str, FeatureSetFields]],
        *,
        summary_model: type[Any] | None = None,
        detail_model: type[Any] | None = None,
    ) -> None:
        """Make these ``(feature set, fields)`` pairs the declarations, replacing any installed before.

        ``summary_model`` and ``detail_model`` are the list-row and detail models
        the product serves, None for the core's.

        Raises ``ValueError`` naming each feature set declared twice, and then
        leaves the installed ones as they were.
        """
        by_set: dict[str, FeatureSetFields] = {}
        twice: list[str] = []
        for feature_set, declaration in declarations:
            if feature_set in by_set:
                twice.append(feature_set)
            by_set[feature_set] = declaration
        if twice:
            raise ValueError(f"more than one feature set fields declaration for feature set(s) {sorted(set(twice))}")
        with self._lock:
            self._by_set = by_set
            self._summary_model = summary_model
            self._detail_model = detail_model

    def reset(self) -> None:
        with self._lock:
            self._by_set = {}
            self._summary_model = None
            self._detail_model = None

    def summary(self, node: Any, feature_sets: Mapping[str, dict[str, Any]]) -> dict[str, Any]:
        """The list-row fields every reported set with a declaration fills.

        Raises ``ValueError`` when two of the device's sets fill one field.
        """
        return self._fill(
            feature_sets,
            lambda declaration: declaration.summary,
            lambda summary: summary(node, feature_sets),
        )

    def detail(
        self, node: Any, feature_sets: Mapping[str, dict[str, Any]], context: DetailContext
    ) -> dict[str, Any]:
        """The detail fields every reported set with a declaration fills.

        Raises ``ValueError`` when two of the device's sets fill one field.
        """
        return self._fill(
            feature_sets,
            lambda declaration: declaration.detail,
            lambda detail: detail(node, feature_sets, context),
        )

    def _fill(
        self,
        feature_sets: Mapping[str, dict[str, Any]],
        part: Callable[[FeatureSetFields], Any],
        call: Callable[[Any], Mapping[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            by_set = dict(self._by_set)
        # Each declaration once, under the first of its sets the device reported.
        runs: dict[int, tuple[str, Any]] = {}
        for feature_set, declaration in by_set.items():
            fill = part(declaration)
            if fill is not None and feature_set in feature_sets:
                runs.setdefault(id(declaration), (feature_set, fill))
        fields: dict[str, Any] = {}
        filled_by: dict[str, str] = {}
        for feature_set, fill in runs.values():
            for name, value in call(fill).items():
                if name in filled_by:
                    raise ValueError(
                        f"feature sets {filled_by[name]!r} and {feature_set!r} both fill the field {name!r}"
                    )
                filled_by[name] = feature_set
                fields[name] = value
        return fields


#: The declarations of the product the process composed.
FEATURE_SET_FIELDS = FeatureSetFieldsRegistry()
