# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The response fields a pack fills from its feature sets."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.devices.rules.feature_set_fields import DetailContext, FeatureSetFields, FeatureSetFieldsRegistry

pytestmark = pytest.mark.unit


def _gauge(_node: Any, fs: Any) -> dict[str, Any]:
    return {"level": fs["gauge"].get("lvl")}


def _installed(**declarations: FeatureSetFields) -> FeatureSetFieldsRegistry:
    registry = FeatureSetFieldsRegistry()
    registry.install(declarations.items())
    return registry


def test_a_reported_set_fills_its_fields() -> None:
    registry = _installed(gauge=FeatureSetFields(summary=_gauge))

    assert registry.summary(None, {"gauge": {"lvl": 3}, "other": {}}) == {"level": 3}


def test_a_set_the_device_did_not_report_fills_nothing() -> None:
    registry = _installed(gauge=FeatureSetFields(summary=_gauge))

    assert registry.summary(None, {"other": {"lvl": 3}}) == {}


def test_one_declaration_for_two_sets_runs_once() -> None:
    calls: list[str] = []

    def both(_node: Any, fs: Any) -> dict[str, Any]:
        calls.append("run")
        return {"pair": sorted(fs)}

    shared = FeatureSetFields(summary=both)
    registry = _installed(left=shared, right=shared)

    assert registry.summary(None, {"left": {}, "right": {}}) == {"pair": ["left", "right"]}
    assert calls == ["run"]


def test_two_sets_filling_one_field_are_refused_by_name() -> None:
    registry = _installed(
        gauge=FeatureSetFields(summary=_gauge),
        dial=FeatureSetFields(summary=lambda _n, _fs: {"level": 9}),
    )

    with pytest.raises(ValueError, match="'gauge' and 'dial' both fill the field 'level'"):
        registry.summary(None, {"gauge": {"lvl": 1}, "dial": {}})


def test_two_declarations_for_one_set_are_refused_and_keep_the_installed_ones() -> None:
    registry = _installed(gauge=FeatureSetFields(summary=_gauge))

    with pytest.raises(ValueError, match=r"feature set\(s\) \['dial'\]"):
        registry.install([("dial", FeatureSetFields()), ("dial", FeatureSetFields())])
    assert registry.summary(None, {"gauge": {"lvl": 2}}) == {"level": 2}


def test_reset_drops_every_declaration() -> None:
    registry = _installed(gauge=FeatureSetFields(summary=_gauge))

    registry.reset()

    assert registry.summary(None, {"gauge": {"lvl": 2}}) == {}


def test_the_installed_summary_model_is_served_until_reset() -> None:
    class Row:
        pass

    registry = FeatureSetFieldsRegistry()
    assert registry.summary_model is None

    registry.install([], summary_model=Row)
    assert registry.summary_model is Row

    registry.reset()
    assert registry.summary_model is None


def test_a_refused_install_keeps_the_installed_summary_model() -> None:
    class Row:
        pass

    registry = FeatureSetFieldsRegistry()
    registry.install([], summary_model=Row)

    with pytest.raises(ValueError, match="dial"):
        registry.install([("dial", FeatureSetFields()), ("dial", FeatureSetFields())], summary_model=None)
    assert registry.summary_model is Row


def test_a_reported_set_fills_its_detail_fields_from_the_context() -> None:
    def gauge_detail(_node: Any, fs: Any, context: DetailContext) -> dict[str, Any]:
        return {"level": fs["gauge"].get("lvl"), "owner": context.node_id}

    registry = _installed(gauge=FeatureSetFields(summary=_gauge, detail=gauge_detail), dial=FeatureSetFields())
    context = DetailContext(node_id="node-1", alarm_manager=None, session=None)

    assert registry.detail(None, {"gauge": {"lvl": 4}, "dial": {}}, context) == {"level": 4, "owner": "node-1"}
    assert registry.detail(None, {"dial": {}}, context) == {}


def test_two_sets_filling_one_detail_field_are_refused_by_name() -> None:
    registry = _installed(
        gauge=FeatureSetFields(detail=lambda _n, _fs, _c: {"level": 1}),
        dial=FeatureSetFields(detail=lambda _n, _fs, _c: {"level": 9}),
    )

    with pytest.raises(ValueError, match="'gauge' and 'dial' both fill the field 'level'"):
        registry.detail(None, {"gauge": {}, "dial": {}}, DetailContext("node-1", None, None))


def test_the_installed_detail_model_is_served_until_reset() -> None:
    class Detail:
        pass

    registry = FeatureSetFieldsRegistry()
    registry.install([], detail_model=Detail)
    assert registry.detail_model is Detail
    assert registry.summary_model is None

    registry.reset()
    assert registry.detail_model is None
