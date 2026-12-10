# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build the advanced property schema response for a node.

Each feature set present on the device is described from the gateway's
compiled data model (features_desc.py), with the display hints of its
fragment's spec file, or, for a set the node's application bundle declares and
the gateway learned at upload, from that bundle: its schema, with the display
hints of its spec.cbor and its origin.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.core.devices.features.advanced.rules.advanced_business import (
    convert_access_to_enum,
    convert_prop_type_to_enum,
)
from src.core.devices.schemas.advanced_schemas import (
    AdvancedSchemaResponse,
    FeatureSetHints,
    FeatureSetOrigin,
    FeatureSetSchema,
    PropAccessEnum,
    PropertyHints,
    PropertySchema,
    PropTypeEnum,
)
from src.mesh import _NO_INIT, FEATURES, PropAccess
from src.mesh.compiled_specs import compiled_set_hints

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.devices.use_cases.queries.device_resolver import ResolvedDevice


@dataclass(frozen=True, slots=True)
class LearnedSetView:
    """A set the node's bundle declares: its shape (a FeatureSet), origin and spec.cbor hints."""

    feature_set: Any
    origin: FeatureSetOrigin
    hints: Mapping[str, Any] = field(default_factory=dict)


def learned_set_views(service: Any, resolved: ResolvedDevice) -> dict[str, LearnedSetView]:
    """The learned sets of the bundle the node runs, by name; empty without the learned-schema service."""
    if service is None:
        return {}
    app_state = resolved.raw_feature_sets.get("app") or {}
    return {
        s.feature_set.name: LearnedSetView(
            feature_set=s.feature_set,
            origin=FeatureSetOrigin(
                kind="learned", app=s.app, version=s.version, bundle_sha=s.bundle_sha, schema_sha=s.schema_sha
            ),
            hints=s.hints,
        )
        for s in service.node_sets(app_state)
    }


def _property(prop: Any, hints: Mapping[str, Any] | None) -> PropertySchema:
    init_value = None
    if hasattr(prop, "init_value") and prop.init_value is not _NO_INIT:
        init_value = prop.init_value
    writable = bool(prop.access & PropAccess.WRITE)
    if hints is not None and hints.get("writable") is False:
        writable = False  # an application may keep a writable property from operators
    return PropertySchema(
        name=prop.name,
        key=prop.key,
        prop_type=PropTypeEnum(convert_prop_type_to_enum(prop.prop_type)),
        access=PropAccessEnum(convert_access_to_enum(prop.access)),
        description=prop.description or "",
        is_writable=writable,
        init_value=init_value,
        hints=PropertyHints.model_validate(hints) if hints is not None else None,
    )


def _feature_set(fs: Any, origin: FeatureSetOrigin, hints: Mapping[str, Any] | None) -> FeatureSetSchema:
    props = (hints or {}).get("props", {})
    set_hints = {k: v for k, v in (hints or {}).items() if k != "props"}
    return FeatureSetSchema(
        name=fs.name,
        key=fs.key,
        description=fs.description or "",
        properties=[_property(p, props.get(str(p.key))) for p in fs.properties],
        origin=origin,
        hints=FeatureSetHints.model_validate(set_hints) if hints else None,
    )


def get_advanced_schema(
    resolved: ResolvedDevice, node_id: str, learned: Mapping[str, LearnedSetView] | None = None
) -> AdvancedSchemaResponse:
    """Build an AdvancedSchemaResponse from a ResolvedDevice.

    Parameters
    ----------
    resolved:
        The resolved device containing the feature set names present on the device.
    node_id:
        The node identifier, included in the response.
    learned:
        The learned sets of the bundle the node runs, by name. A compiled set
        always wins its name (an upload may not declare one).
    """
    feature_sets_response: dict[str, FeatureSetSchema] = {}
    compiled = FeatureSetOrigin(kind="compiled")
    compiled_hints = compiled_set_hints()
    for feature_name in resolved.feature_set_names:
        if feature_name in FEATURES:
            feature_sets_response[feature_name] = _feature_set(
                FEATURES[feature_name], compiled, compiled_hints.get(feature_name)
            )
        elif learned and feature_name in learned:
            view = learned[feature_name]
            feature_sets_response[feature_name] = _feature_set(view.feature_set, view.origin, view.hints)

    return AdvancedSchemaResponse(
        node_id=node_id,
        feature_sets=feature_sets_response,
        timestamp=datetime.now(UTC),
    )
