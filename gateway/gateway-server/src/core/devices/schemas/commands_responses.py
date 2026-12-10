# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Command response models for device property writes."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel

# "partial" is the mixed-batch outcome: some properties were queued and
# others refused, itemized in applied_properties / failed_properties. It is
# deliberately not "queued" -- a caller that only checks for "queued" must not
# conclude the whole write went through.
SetPropertyStatus = Literal["queued", "partial", "failed", "invalid"]
# set_single raises on validation/404 failures; offline-gating
# produces an in-band "failed" status mirroring the batch endpoint.
SinglePropertyStatus = Literal["queued", "failed"]


class SetDevicePropertiesResponse(CamelModel):
    """Response for PUT /api/v1/nodes/{id}/properties (multi-property set)."""

    status: SetPropertyStatus
    applied_properties: dict[str, dict[str, Any]]
    failed_properties: dict[str, list[str]]
    #: The validation-failure subset of ``failed_properties`` — unknown property,
    #: wrong type, non-writable access. Kept apart because it is a different kind
    #: of answer: a delivery refusal ("device is offline") is a state the pending
    #: model owns and will resolve on reconnect, while an invalid property is a
    #: request that can never be delivered by anyone and is the caller's bug.
    #: Conflating them is what let a bad value ride inside an HTTP 200.
    #: Additive: ``failed_properties`` still carries both.
    invalid_properties: dict[str, list[str]] = Field(default_factory=dict)
    sync_states: dict[str, dict[str, dict[str, Any]]] | None = None
    message: str | None = None


class SetSinglePropertyResponse(CamelModel):
    """Response for PATCH /api/v1/nodes/{id}/advanced/properties/{fs}/{prop}."""

    status: SinglePropertyStatus
    sync_state: dict[str, Any] | None = None
    feature_set: str
    property: str
    value: Any
    # Populated only when status == "failed" (offline rejection).
    # Uses the same {"_node": [...]} slot as SetDevicePropertiesResponse so the
    # UI can reuse the same "device-state rejection" rendering path.
    failed_properties: dict[str, list[str]] = Field(default_factory=dict)


class CancelDesiredPropertyResponse(CamelModel):
    """Response for DELETE /api/v1/nodes/{id}/properties/{fs}/{prop}."""

    status: Literal["cancelled", "failed"]
    feature_set: str
    property: str
    message: str | None = None
