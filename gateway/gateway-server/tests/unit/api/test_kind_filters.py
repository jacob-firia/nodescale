# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The kind filters a route gets from the registered kinds' flags.

A route built with ``kind_filter_params`` serves one boolean filter per flagged
kind, named by the flag, where the route places them, and the device list a
single-select ``deviceType`` over the kinds' short names. A product whose kinds
carry no flag serves none of them. Two kinds a pack might register stand in.
"""

from __future__ import annotations

import inspect
from typing import Any, Optional

import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient

from src.api.kind_filters import device_type_pattern, kind_filter_params, read_kind_filters, role_filter_description
from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import (
    CORE_DEVICE_KINDS,
    DeviceKind,
    KindFlag,
    flagged_kinds,
    kind_flags,
)

pytestmark = pytest.mark.unit

BUOY = DeviceKind("river_buoy", "buoy", 50, flag=KindFlag("is_river_buoy", "Filter by river buoy", "buoy"))
TIDE = DeviceKind("tide_gauge", "tide", 10, flag=KindFlag("is_tide_gauge", "Filter by tide gauge", "tide"))
RAIN = DeviceKind("rain_gauge", "rain", 30)


@pytest.fixture
def flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    """The core's kinds, then two flagged kinds and one without a flag, in that registration order."""
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, BUOY, TIDE, RAIN)})


@pytest.fixture
def unflagged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, RAIN)})


def _endpoint() -> Any:
    @kind_filter_params(before="role", device_type_after="role")
    async def endpoint(
        search: Optional[str] = Query(default=None),
        role: Optional[str] = Query(default=None),
        page: int = Query(default=1),
        **kind_filter_values: Any,
    ) -> dict[str, Any]:
        filters = read_kind_filters(kind_filter_values)
        return {"kinds": filters.kinds, "device_type": filters.device_type, "search": search, "role": role}

    return endpoint


def _client() -> TestClient:
    app = FastAPI()
    app.get("/list")(_endpoint())
    return TestClient(app)


@pytest.mark.usefixtures("flagged")
class TestFlaggedKinds:
    def test_only_kinds_with_a_flag_in_registration_order(self) -> None:
        assert flagged_kinds() == (BUOY, TIDE)

    def test_kind_flags_marks_the_one_kind_a_device_is(self) -> None:
        assert kind_flags("tide_gauge") == {"is_river_buoy": False, "is_tide_gauge": True}
        assert kind_flags(None) == {"is_river_buoy": False, "is_tide_gauge": False}

    def test_a_flag_is_named_on_the_wire_in_camel_case(self) -> None:
        assert TIDE.flag is not None
        assert TIDE.flag.alias == "isTideGauge"


@pytest.mark.usefixtures("flagged")
class TestParameters:
    def test_the_flags_go_before_the_named_parameter_and_device_type_after_it(self) -> None:
        names = list(inspect.signature(_endpoint()).parameters)
        assert names == ["search", "is_river_buoy", "is_tide_gauge", "role", "device_type", "page"]

    def test_the_openapi_names_and_describes_each_filter(self) -> None:
        app = FastAPI()
        app.get("/list")(_endpoint())
        params = {p["name"]: p for p in app.openapi()["paths"]["/list"]["get"]["parameters"]}
        assert params["isTideGauge"]["description"] == "Filter by tide gauge"
        assert params["deviceType"]["schema"]["anyOf"][0]["enum"] == ["buoy", "tide"]
        assert "one of buoy, tide" in params["deviceType"]["description"]
        assert "two booleans" in params["deviceType"]["description"]

    def test_a_request_reaches_the_endpoint_by_kind_name(self) -> None:
        body = _client().get("/list", params={"isTideGauge": "true", "isRiverBuoy": "false", "role": "x"}).json()
        assert body == {
            "kinds": {"river_buoy": False, "tide_gauge": True},
            "device_type": None,
            "search": None,
            "role": "x",
        }

    def test_an_unset_flag_is_no_filter(self) -> None:
        assert _client().get("/list", params={"deviceType": "buoy"}).json()["kinds"] == {}
        assert _client().get("/list", params={"deviceType": "buoy"}).json()["device_type"] == "buoy"

    def test_a_short_name_no_kind_has_is_refused(self) -> None:
        assert _client().get("/list", params={"deviceType": "rain"}).status_code == 422

    def test_the_role_description_contrasts_the_booleans_only_when_asked(self) -> None:
        assert "booleans" in role_filter_description(contrast=True)
        assert "booleans" not in role_filter_description()


@pytest.mark.usefixtures("unflagged")
def test_a_product_with_no_flagged_kind_serves_no_kind_filter() -> None:
    names = list(inspect.signature(_endpoint()).parameters)
    assert names == ["search", "role", "page"]
    assert "booleans" not in role_filter_description(contrast=True)
    assert _client().get("/list", params={"isTideGauge": "true"}).json()["kinds"] == {}


def test_the_legacy_device_type_names_the_flagged_kinds_and_unknown(flagged: None) -> None:
    """In the order the kinds' filters are listed; a kind without a flag is not among them."""
    assert device_type_pattern() == "^(river_buoy|tide_gauge|unknown)$"


def test_with_no_flagged_kind_the_legacy_device_type_names_only_unknown(unflagged: None) -> None:
    assert device_type_pattern() == "^(unknown)$"
