# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The responses whose model a pack may extend, and the model each product serves.

A pack that fills fields of a core response (through a dashboard contribution,
say) declares them on a subclass of the core's model and gives it in
``PackRegistration.response_models`` under the response's slot. The route is
built from that subclass, so the OpenAPI document names the fields for a
product that has them and for no other, and the core's model stays the answer
for a product whose packs fill none.

A slot names one response the core serves, or one request it takes
(``wait_for``, whose model names what a test may wait on;
``commission_node``, whose model adds what a pack's commissioning wizard
sends with its last step; ``display_units_request``, whose model adds the
display units a pack keeps). Composition
refuses a slot not listed here (``src.composition.conflicts``), and a model
that lacks a field of the core's: a pack adds fields, it never takes the core's away. A subclass of
the core's model always qualifies; a model may also declare the core's fields
itself, to keep the order its clients already read them in.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeVar, cast

if TYPE_CHECKING:
    from collections.abc import Iterable

#: Each slot and the response it names.
RESPONSE_MODEL_SLOTS: dict[str, str] = {
    # The rows of the alarm list and of a device's alarm history.
    "alarm_detail": "GET /api/v1/alarms, GET /api/v1/nodes/{node_id}/alarm-history",
    "asset_tag_types": "GET /api/v1/asset-tags/types",
    "bulk_job": "POST /api/v1/nodes/bulk/properties",
    # A request body: what a pack's commissioning wizard sends with its last step.
    "commission_node": "POST /api/v1/nodes/{node_id}/commission",
    "commissioning_summary": "GET /api/v1/commissioning/summary",
    "dashboard": "GET /api/v1/monitoring/dashboard",
    "discovered_node": "GET /api/v1/commissioning/discovered-nodes",
    # A request body and its answer: the display units a pack adds
    # (``PackRegistration.display_units``), beside the core's two.
    "display_units_request": "PUT /api/v1/gateway/display-units",
    "display_units_response": "PUT /api/v1/gateway/display-units",
    "gateway_settings": "GET /api/v1/gateway/settings",
    # Names the status rows the packs add (PackRegistration.status_rows) in its networkStatus.
    "gateway_status": "GET /api/v1/gateway/status",
    "mocknet_node": "GET /api/v1/dev/mocknet/nodes/{device_id}",
    # A nested model: a device's power status (``status.power``), which the
    # pack's power status builder fills (PackRegistration.power_status_fields).
    # The product's node_detail model must nest it.
    "power_status": "GET /api/v1/nodes/{node_id} (status.power)",
    # A request body: the observables a test may wait on.
    "wait_for": "POST /api/v1/dev/wait-for",
    "node_detail": "GET /api/v1/nodes/{node_id}",
    "node_summary": "GET /api/v1/nodes",
}

M = TypeVar("M", bound=type[Any])


def composed_response_model(packs: Iterable[Any], slot: str, base: M) -> M:
    """The model the product serves for ``slot``: the first pack's subclass of ``base``, or ``base``."""
    if slot not in RESPONSE_MODEL_SLOTS:
        raise ValueError(f"no response model slot {slot!r}; the slots are {', '.join(sorted(RESPONSE_MODEL_SLOTS))}")
    for pack in packs:
        model = pack.response_models.get(slot)
        if model is None:
            continue
        missing = sorted(set(_fields(base)) - set(_fields(model)))
        if missing:
            raise TypeError(
                f"pack {pack.id!r} gives the {slot!r} response model {model!r}, "
                f"which lacks the core's {base.__name__} fields {', '.join(missing)}"
            )
        return cast("M", model)
    return base


def _fields(model: Any) -> dict[str, Any]:
    fields = getattr(model, "model_fields", None)
    if not isinstance(fields, dict):
        raise TypeError(f"{model!r} is not a response model: it declares no fields")
    return fields
