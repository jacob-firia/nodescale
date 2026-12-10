# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""World-scope routes: registry-level tag operations and global clock control."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.simulation.mock.behaviors.world_tags import _coerce_mac

if TYPE_CHECKING:
    from src.simulation.mock.network import MockNetwork

router = APIRouter(prefix="/world", tags=["World"])


def get_network(request: Request) -> MockNetwork:
    """Resolve the MockNetwork attached to this app instance."""
    return request.app.state.network


# -------------------- Models --------------------


class TagRegisterRequest(BaseModel):
    """Body for POST /world/tags."""

    mac: int
    name: str | None = None

    @field_validator("mac", mode="before")
    @classmethod
    def _validate_mac(cls, value: Any) -> int:
        coerced = _coerce_mac(value)
        if coerced < 0:
            raise ValueError("mac must be non-negative")
        if coerced >= (1 << 48):
            raise ValueError(f"mac 0x{coerced:X} exceeds 48 bits")
        return coerced


class TagInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mac: int
    name: str | None
    observed_by: list[str] = Field(..., alias="observedBy")


class CascadeResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cascaded_from: list[str] = Field(..., alias="cascadedFrom")


class BulkObservation(BaseModel):
    device_id: str
    rssi: float


class BulkPlaceResult(BaseModel):
    added: list[str]
    skipped: list[dict[str, str]]


class BulkRemoveResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    removed_from: list[str] = Field(..., alias="removedFrom")


class ClockAdvanceRequest(BaseModel):
    seconds: float = Field(..., ge=0.0, description="Must be non-negative")


class EvictedEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    device_id: str = Field(..., alias="deviceId")
    mac: int
    reason: str


class ClockAdvanceResult(BaseModel):
    evicted: list[EvictedEntry]


# -------------------- Helpers --------------------


def _parse_mac_path_param(mac: str) -> int:
    """Path params arrive as strings; accept '0xABC' or decimal."""
    try:
        return int(mac, 16) if mac.lower().startswith("0x") else int(mac)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"mac '{mac}' is not valid") from exc


# -------------------- Routes --------------------


@router.get("/tags", response_model=list[TagInfo], response_model_by_alias=True)
async def list_world_tags(request: Request) -> list[dict[str, Any]]:
    """List all registered tags with their observers."""
    network = get_network(request)
    return [
        {
            "mac": tag.mac,
            "name": tag.name,
            "observedBy": sorted(network.world_tags.observers(tag.mac)),
        }
        for tag in network.world_tags.all_tags()
    ]


@router.post("/tags", response_model=TagInfo, response_model_by_alias=True)
async def register_world_tag(req: TagRegisterRequest, request: Request) -> dict[str, Any]:
    """Idempotently register a tag in the world registry."""
    network = get_network(request)
    tag = network.world_tags.register(req.mac, name=req.name)
    return {
        "mac": tag.mac,
        "name": tag.name,
        "observedBy": sorted(network.world_tags.observers(tag.mac)),
    }


@router.delete("/tags/{mac}", response_model=CascadeResult, response_model_by_alias=True)
async def unregister_world_tag(mac: str, request: Request) -> dict[str, Any]:
    """Unregister a tag and cascade-remove its observations from every scanner."""
    network = get_network(request)
    mac_int = _parse_mac_path_param(mac)
    affected = network.world_tags.unregister(mac_int)
    for device_id in affected:
        node = network.registry.get(device_id)
        if node is None:
            continue
        scanner = getattr(node, "_tag_scanner", None)
        if scanner is not None:
            scanner.remove_tag(mac_int)
    return {"cascadedFrom": sorted(affected)}


@router.post("/tags/{mac}/observations", response_model=BulkPlaceResult)
async def bulk_place_observations(
    mac: str,
    observations: list[BulkObservation],
    request: Request,
) -> dict[str, Any]:
    """Place an observation on multiple readers in a single call.

    Auto-registers the MAC if missing. Skips unknown nodes and non-scanning
    nodes (rather than 404'ing) so the caller can place a tag across the
    network without first auditing every node.
    """
    network = get_network(request)
    mac_int = _parse_mac_path_param(mac)
    network.world_tags.register(mac_int)
    added: list[str] = []
    skipped: list[dict[str, str]] = []
    for obs in observations:
        node = network.registry.get(obs.device_id)
        if node is None:
            skipped.append({"device_id": obs.device_id, "reason": "node not found"})
            continue
        scanner = getattr(node, "_tag_scanner", None)
        if scanner is None:
            skipped.append({"device_id": obs.device_id, "reason": "tag_scanning=false"})
            continue
        # Force scan_en=True and lower rssi_thresh around add_tag so the
        # firmware-default scan_en=False and a higher threshold don't suppress
        # the placement (parallels _cmd_add_tag_observation, broadened so
        # callers can place tags at any RSSI value the test scenario needs).
        previous_scan_en = scanner.scan_en
        previous_thresh = scanner.rssi_thresh
        scanner.scan_en = True
        # Lower threshold below the requested RSSI so add_tag accepts it.
        if obs.rssi < scanner.rssi_thresh:
            scanner.rssi_thresh = int(obs.rssi) - 1
        try:
            scanner.add_tag(mac_int, obs.rssi)
        finally:
            scanner.scan_en = previous_scan_en
            scanner.rssi_thresh = previous_thresh
        network.world_tags.record_observation(mac_int, obs.device_id)
        added.append(obs.device_id)
    return {"added": sorted(added), "skipped": skipped}


@router.delete("/tags/{mac}/observations", response_model=BulkRemoveResult, response_model_by_alias=True)
async def bulk_remove_observations(mac: str, request: Request) -> dict[str, Any]:
    """Remove the observation from every reader without unregistering the tag."""
    network = get_network(request)
    mac_int = _parse_mac_path_param(mac)
    observers = network.world_tags.observers(mac_int)
    removed: list[str] = []
    for device_id in observers:
        node = network.registry.get(device_id)
        if node is None:
            continue
        scanner = getattr(node, "_tag_scanner", None)
        if scanner is None:
            continue
        scanner.remove_tag(mac_int)
        network.world_tags.drop_observation(mac_int, device_id)
        removed.append(device_id)
    return {"removedFrom": sorted(removed)}


@router.post("/clock/advance", response_model=ClockAdvanceResult, response_model_by_alias=True)
async def advance_world_clock(req: ClockAdvanceRequest, request: Request) -> dict[str, Any]:
    """Advance every TagScanner's simulated clock by N seconds.

    Returns each (device_id, mac) tuple that was evicted, with reason.
    """
    network = get_network(request)
    evicted: list[dict[str, Any]] = []
    for node in network.registry.get_all():
        scanner = getattr(node, "_tag_scanner", None)
        if scanner is None:
            continue
        for tag in scanner.tick(req.seconds):
            network.world_tags.drop_observation(tag.mac, node.device_id)
            evicted.append(
                {
                    "deviceId": node.device_id,
                    "mac": tag.mac,
                    "reason": "tag_timeout exceeded",
                }
            )
    return {"evicted": evicted}
