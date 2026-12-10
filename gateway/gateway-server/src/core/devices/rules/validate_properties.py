# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure validation and coercion of device properties against the FEATURES registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from src.core.devices.features.advanced.rules.advanced_business import (
    validate_property_value_type,
)
from src.core.devices.rules.hinted_range import hint_refusal, prop_hints
from src.core.devices.rules.unit_sign import UNIT_SIGN_MESSAGE, is_unit_sign, is_unit_sign_property
from src.mesh import FEATURES, PropAccess
from src.mesh.codec import coerce_domain_properties, text_capacity

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.mesh.feature_encoder import FeatureSet


@dataclass
class PropertyValidationResult:
    """Result of validating and coercing a set of device properties."""

    valid_properties: dict[str, dict[str, Any]] = field(default_factory=dict)
    failed_properties: dict[str, list[str]] = field(default_factory=dict)


def validate_and_coerce_properties(
    properties: dict[str, dict[str, Any]],
    features_registry: Mapping[str, Any] | None = None,
    learned: Mapping[str, FeatureSet] | None = None,
    hints: Mapping[str, Mapping[str, Any]] | None = None,
) -> PropertyValidationResult:
    """Validate and coerce device properties against the FEATURES registry.

    Pure function -- no I/O, no side effects. Validates feature-set existence,
    property existence and writability, type correctness, and that a
    direction a pack registered (``unit_sign``) is +1 or -1. Values that pass
    validation are coerced to their canonical domain type via MeshCodec
    (int<->float canonicalization). Float32 quantization does not
    happen here -- it's deferred to the wire-egress boundary inside
    encode_outbound, so desired retains full float64 precision in
    the domain layer.

    Args:
        properties: ``{feature_set_name: {property_name: value}}`` to validate.
        features_registry: FEATURES dict to validate against. If *None*, uses
            the default ``FEATURES`` from ``src.mesh``.
        learned: The node's sets learned from its bundle, by name, for a set
            the registry does not compile (``MeshServicePort.node_learned_sets``).
        hints: Each set's spec hints, by set name; a number outside its
            property's hinted range or choices is refused, naming them
            (``hinted_range``).

    Returns:
        PropertyValidationResult with valid (coerced) and failed properties.
    """
    if features_registry is None:
        features_registry = FEATURES

    result = PropertyValidationResult()
    to_coerce: dict[str, dict[str, Any]] = {}

    for feature_set, props in properties.items():
        fs_def = features_registry.get(feature_set) or (learned or {}).get(feature_set)
        if fs_def is None:
            result.failed_properties[feature_set] = [f"Unknown feature set: {feature_set}"]
            continue

        accepted: dict[str, Any] = {}
        failed: list[str] = []
        for prop_name, prop_value in props.items():
            prop_desc = fs_def.get_prop_by_name(prop_name)
            if prop_desc is None:
                failed.append(f"Unknown property: {prop_name}")
                continue
            refusal = _refusal(feature_set, prop_name, prop_value, prop_desc, learned, hints)
            if refusal is not None:
                failed.append(refusal)
                continue
            accepted[prop_name] = prop_value

        if accepted:
            to_coerce[feature_set] = accepted
        if failed:
            result.failed_properties[feature_set] = failed

    if to_coerce:
        result.valid_properties = coerce_domain_properties(to_coerce, learned)

    return result


def _refusal(
    feature_set: str,
    prop_name: str,
    value: Any,
    prop_desc: Any,
    learned: Mapping[str, FeatureSet] | None,
    hints: Mapping[str, Mapping[str, Any]] | None,
) -> str | None:
    """Why one known property may not take ``value``, or None when it may."""
    if not (prop_desc.access & PropAccess.WRITE):
        return f"Property is read-only: {prop_name}"
    # The hinted range first: it is narrower than the wire type's, and names what to enter.
    out_of_range = hint_refusal(value, prop_desc.prop_type, prop_hints((hints or {}).get(feature_set), prop_desc.key))
    if out_of_range is not None:
        return f"{prop_name}: {out_of_range}"
    vr = validate_property_value_type(
        value, prop_desc.prop_type, prop_name, text_capacity=text_capacity(feature_set, prop_name, learned)
    )
    if not vr.valid:
        return f"{prop_name}: {vr.error_message}"
    if is_unit_sign_property(feature_set, prop_name) and not is_unit_sign(value):
        return f"{prop_name}: {UNIT_SIGN_MESSAGE}"
    return None
