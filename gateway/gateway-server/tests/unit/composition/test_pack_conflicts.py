# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Two composed packs that claim one thing stop startup with a named error, never a silent winner."""

from typing import Literal

import pytest
from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from src.composition.conflicts import (
    PackConflictError,
    check_composition,
    check_provided,
    check_routes,
    composition_conflicts,
)
from src.composition.contract import PackRegistration, SiteRollupContribution
from src.core.gateway.display_units import DisplayUnitSetting
from src.core.gateway.status_rows import StatusRow
from src.mesh.broadcast_status import NullBroadcastStatusProvider
from src.simulation.mock.core.base_node import MockNode
from src.simulation.mock.scenarios.factory import NodeFactory


class _Settings(BaseModel):
    pass


class _ProbeA(BaseModel):
    kind: Literal["probe"] = "probe"


class _ProbeB(BaseModel):
    kind: Literal["probe"] = "probe"


class _BoomError(Exception):
    pass


async def _handler(_request: object, _exc: Exception) -> None:
    return None


def _site() -> SiteRollupContribution:
    return SiteRollupContribution(response_model=_Settings, build_view_model=lambda **_: None)


def _unavailable() -> str:
    return "unavailable"


def _unit(field: str) -> DisplayUnitSetting:
    return DisplayUnitSetting(
        field=field, choices=("a", "b"), default="a", load=lambda _db: None, save=lambda _db, _v: None
    )


CLASHES = {
    "pack id": ([PackRegistration(id="a"), PackRegistration(id="a")], "pack id 'a' is composed 2 times"),
    "site rollup": (
        [PackRegistration(id="a", site_rollup=_site()), PackRegistration(id="b", site_rollup=_site())],
        "site_rollup is set by a and b; one pack at most may set it",
    ),
    "install feature set": (
        [PackRegistration(id="a", install_feature_set="x"), PackRegistration(id="b", install_feature_set="y")],
        "install_feature_set is set by a and b; one pack at most may set it",
    ),
    "broadcast status provider": (
        [
            PackRegistration(id="a", broadcast_status_provider=lambda _seed: NullBroadcastStatusProvider()),
            PackRegistration(id="b", broadcast_status_provider=lambda _seed: NullBroadcastStatusProvider()),
        ],
        "broadcast_status_provider is set by a and b; one pack at most may set it",
    ),
    "response model slot": (
        [
            PackRegistration(id="a", response_models={"gateway_settings": _Settings}),
            PackRegistration(id="b", response_models={"gateway_settings": _Settings}),
        ],
        "response model slot 'gateway_settings' is filled by a and b; one pack at most may fill it",
    ),
    "diagnostic command": (
        [
            PackRegistration(id="a", diag_handlers={"status": lambda: 1}),
            PackRegistration(id="b", diag_handlers={"status": lambda: 2}),
        ],
        "diagnostic command 'status' is declared by a and b",
    ),
    "exception type": (
        [
            PackRegistration(id="a", exception_handlers=((_BoomError, _handler),)),
            PackRegistration(id="b", exception_handlers=((_BoomError, _handler),)),
        ],
        "exception _BoomError is handled by a and b",
    ),
    "application hold effect": (
        [
            PackRegistration(id="a", app_hold_effects={"probe": "The probe stops."}),
            PackRegistration(id="b", app_hold_effects={"probe": "The probe waits."}),
        ],
        "the safe hold of application 'probe' is described by a and b",
    ),
    "display unit": (
        [
            PackRegistration(id="a", display_units=(_unit("pressure_unit"),)),
            PackRegistration(id="b", display_units=(_unit("pressure_unit"),)),
        ],
        "display unit 'pressure_unit' is given by a and b",
    ),
    "status row": (
        [
            PackRegistration(id="a", status_rows=(StatusRow("link", _unavailable),)),
            PackRegistration(id="b", status_rows=(StatusRow("link", _unavailable),)),
        ],
        "status row 'link' is given by a and b",
    ),
    "receiver role": (
        [
            PackRegistration(id="a", multicast_fota_roles={"probe": {"main": "7.1"}}),
            PackRegistration(id="b", multicast_fota_roles={"probe": {"main": "7.2"}}),
        ],
        "multicast receiver role 'probe' is declared differently by a and b",
    ),
    "view-model kind": (
        [
            PackRegistration(id="a", view_model_variants=(_ProbeA,)),
            PackRegistration(id="b", view_model_variants=(_ProbeB,)),
        ],
        "view-model kind 'probe' has more than one variant: _ProbeA (a), _ProbeB (b)",
    ),
}


@pytest.mark.parametrize("case", list(CLASHES))
def test_a_clash_is_refused_by_name(case: str) -> None:
    packs, message = CLASHES[case]

    with pytest.raises(PackConflictError) as raised:
        check_composition(packs)

    assert raised.value.clashes == (message,)


def test_every_clash_is_named_at_once() -> None:
    def merged(pack_id: str) -> PackRegistration:
        fields: dict[str, object] = {}
        for name, (packs, _) in CLASHES.items():
            if name != "pack id":
                one = next(p for p in packs if p.id == pack_id)
                fields.update({f: getattr(one, f) for f in one.__dataclass_fields__ if f != "id" and getattr(one, f)})
        return PackRegistration(id=pack_id, **fields)  # type: ignore[arg-type]

    clashes = composition_conflicts([merged("a"), merged("b")])

    assert clashes == [message for name, (_, message) in CLASHES.items() if name != "pack id"]


def test_a_pack_giving_a_core_display_unit_is_refused() -> None:
    clashes = composition_conflicts([PackRegistration(id="a", display_units=(_unit("length_unit"),))])

    assert clashes == ["pack 'a' gives display unit 'length_unit', which is the core's"]


def test_a_pack_giving_the_cores_status_row_is_refused() -> None:
    clashes = composition_conflicts([PackRegistration(id="a", status_rows=(StatusRow("mesh", _unavailable),))])

    assert clashes == ["pack 'a' gives status row 'mesh', which is the core's"]


def test_what_packs_may_share_is_still_accepted() -> None:
    same_role = {"probe": {"main": "7.1"}}
    packs = [
        PackRegistration(id="a", view_model_variants=(_ProbeA, _ProbeA), multicast_fota_roles=same_role),
        PackRegistration(id="b", view_model_variants=(_ProbeA,), multicast_fota_roles=dict(same_role)),
    ]

    assert composition_conflicts(packs) == []


def test_a_core_service_provided_twice_is_refused() -> None:
    with pytest.raises(PackConflictError, match="core service 'geocoder' is provided by a and b"):
        check_provided([("a", {"geocoder": object()}), ("b", {"geocoder": object()})])


def test_a_pack_may_provide_its_own_service_again() -> None:
    check_provided([("a", {"geocoder": object()}), ("a", {"geocoder": object()})])


def test_a_second_route_at_one_method_and_path_is_refused() -> None:
    app = FastAPI()
    for name in ("first", "second"):
        router = APIRouter()
        router.add_api_route("/api/v1/x", lambda: None, methods=["GET"], name=name)
        app.include_router(router)

    with pytest.raises(PackConflictError, match=r"GET /api/v1/x is mounted 2 times \(first, second\)"):
        check_routes(app.routes)


async def _handler() -> None:
    return None


def test_routes_differing_by_method_are_accepted() -> None:
    app = FastAPI()
    app.add_api_route("/api/v1/x", _handler, methods=["GET"])
    app.add_api_route("/api/v1/x", _handler, methods=["POST"])

    check_routes(app.routes)


class _Node(MockNode):
    pass


def test_a_mock_template_named_twice_is_refused() -> None:
    packs = [
        PackRegistration(id="a", mock_templates={"widget": _Node}),
        PackRegistration(id="b", mock_templates={"widget": _Node}),
    ]

    with pytest.raises(PackConflictError, match="mock template 'widget' of pack 'b' is already declared by pack 'a'"):
        NodeFactory.compose(packs=packs)


def test_a_pack_template_never_replaces_the_cores() -> None:
    core_name = NodeFactory.get_available_templates()[0]

    with pytest.raises(
        PackConflictError, match=f"mock template '{core_name}' of pack 'a' is already declared by the core"
    ):
        NodeFactory.compose(packs=[PackRegistration(id="a", mock_templates={core_name: _Node})])


class _Gizmo(BaseModel):
    kind: Literal["gizmo"] = "gizmo"


def _build_gizmo(_node: object, base: dict[str, object], _inputs: object) -> _Gizmo:
    del base
    return _Gizmo()


def test_two_packs_building_one_kind_are_refused() -> None:
    packs = [
        PackRegistration(id="a", view_model_variants=(_Gizmo,), view_model_builders={"gizmo": _build_gizmo}),
        PackRegistration(id="b", view_model_builders={"gizmo": _build_gizmo}),
    ]
    assert composition_conflicts(packs) == ["view-model kind 'gizmo' is built by a and b"]


def test_a_pack_building_a_core_kind_is_refused() -> None:
    packs = [PackRegistration(id="a", view_model_builders={"unknown": _build_gizmo})]
    assert composition_conflicts(packs) == ["a builds view-model kind 'unknown', which the core builds"]


def test_a_builder_without_its_variant_is_refused() -> None:
    packs = [PackRegistration(id="a", view_model_builders={"gizmo": _build_gizmo})]
    assert composition_conflicts(packs) == ["a builds view-model kind 'gizmo', whose variant no composed pack adds"]


def test_a_builder_whose_variant_another_pack_adds_is_accepted() -> None:
    packs = [
        PackRegistration(id="a", view_model_variants=(_Gizmo,)),
        PackRegistration(id="b", view_model_builders={"gizmo": _build_gizmo}),
    ]
    assert composition_conflicts(packs) == []


def test_a_response_model_slot_the_core_does_not_serve_is_refused() -> None:
    clashes = composition_conflicts([PackRegistration(id="a", response_models={"nowhere": _Settings})])

    assert clashes == [
        "pack 'a' fills response model slot 'nowhere', which the core does not serve; "
        "the slots are alarm_detail, asset_tag_types, bulk_job, commission_node, commissioning_summary, "
        "dashboard, discovered_node, display_units_request, display_units_response, gateway_settings, "
        "gateway_status, mocknet_node, node_detail, node_summary, power_status, wait_for"
    ]
