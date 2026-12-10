# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SchemaAppNode: a node running an application bundle, its sets read from the bundle.

The other mock nodes report sets the gateway compiles in, built by hand. An
application written outside this repository declares its own sets, which the
gateway learns from the bundle at upload; to see that path end to end, a mock
node has to report those sets the way a real node running the bundle would.

This node takes an application by name and version (``app="climate@0.1.0"``)
and reads ``<library>/<app>-<version>.sfpk``, the form the gateway signed, or
``<app>-<version>.fpk`` when there is none, as a core that reads signatures
fetches them (the gateway's firmware library, ``FIRMWARE_TFTP_ROOT`` unless
``library`` says otherwise). Until the file is there it reports no
application, as a node that has not installed one does. A secure node
(``secure_node.py``) installs it only when its site key signed it, and
otherwise reports ``sta`` FAILED with the ``err`` its firmware would. Once it
installs it, the node reports what the real node's core would:

* ``app``: ``cur`` (``<app>@<version>``), ``hash`` (the first 16 hex digits of
  the bundle's SHA-256), ``sta`` ACTIVE and ``pack``, so the gateway can name
  the bundle the node runs;
* every set the bundle carries a ``SCHEMA`` for, by key, each property starting
  at its initial value from the schema (a float with no initial value starts at
  the middle of its ``spec.cbor`` range, or 0). Measurements drift a little each
  poll so the readings look live. A write to a writable property is kept and
  reported back.

Learned sets are encoded by key here, beside the base node's compiled sets,
because the shared codec only knows the compiled data model. The bundle is read
with the gateway's own parser (``core.firmware.rules``), the one place the
format lives.
"""

from __future__ import annotations

import logging
import math
import os
import struct
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.core.firmware.rules.bundle_rules import (
    BundleError,
    bundle_filename,
    parse_bundle,
    signed_bundle_filename,
)
from src.core.firmware.rules.bundle_schemas import (
    FEATURES_DIR,
    SPEC_FILE,
    LearnError,
    bundle_files,
    parse_schema_v1,
    schema_from_module,
)
from src.mesh import spec_v1
from src.mesh.feature_encoder import PropType
from src.mesh.features_desc import NODE_SET
from src.simulation.mock.core import secure_node
from src.simulation.mock.core.base_node import MockNode
from src.simulation.sim_random import sim_rng

if TYPE_CHECKING:
    from src.core.firmware.rules.bundle_schemas import LearnedProp, LearnedSet
    from src.mesh.coap_rpc import CoAPRPC
    from src.mesh.udp6_rpc import UDP6RPC

log = logging.getLogger(__name__)

#: ``app_state_t`` ACTIVE and FAILED (shared/features_core.py): the bundle runs, or its install failed.
_APP_ACTIVE = 5
_APP_FAILED = 6
_APP_HASH_LEN = 16
#: How far a measurement may drift from its starting value.
_DRIFT = 0.3
_ARRAYS = {PropType.FLOAT_ARRAY, PropType.UINT8_ARRAY, PropType.UINT64_ARRAY}


class SchemaAppNode(MockNode):
    """A node running one application bundle from the gateway's library."""

    def __init__(
        self,
        device_id: str,
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
        app: str = "",
        library: str | None = None,
        offline: bool = False,  # noqa: FBT001, FBT002 -- the scenario config's keyword
    ) -> None:
        """Args:
        app: The application it runs, ``<app>@<version>``.
        library: The folder holding ``<app>-<version>.fpk``; default the
            gateway's ``FIRMWARE_TFTP_ROOT``.
        offline: Start offline (registers but ignores polls).
        """
        super().__init__(device_id, coap_rpc, udp_rpc, offline=offline, initial_coproc_version=0.1)
        name, _, version = app.partition("@")
        self._goal = app if name and version else ""
        self._files = (signed_bundle_filename(name, version), bundle_filename(name, version)) if self._goal else ()
        self._library = library
        self._app: dict[str, Any] | None = None
        self._sets: dict[int, LearnedSet] = {}
        self._values: dict[int, dict[int, Any]] = {}
        self._writable: dict[int, set[int]] = {}
        self._measurements: dict[int, dict[int, float]] = {}
        # By set key, the property keys its spec's alarm block names, by role.
        self._alarm_roles: dict[int, dict[str, int]] = {}

    @property
    def node_type(self) -> str:
        return "schema_app"

    # ------------------------------------------------------------------ the bundle

    def _bundle_path(self) -> Path | None:
        """The signed form when the library has one, else the bundle as built; None if neither."""
        library = self._library or os.environ.get("FIRMWARE_TFTP_ROOT")
        if not library:
            return None
        return next((p for name in self._files if (p := Path(library) / name).is_file()), None)

    def _install(self) -> None:
        """Read the bundle once it is in the library; until then the node runs no application."""
        if self._app is not None:
            return
        path = self._bundle_path()
        if path is None:
            return
        blob = path.read_bytes()
        try:
            header = parse_bundle(blob)
            refused = secure_node.bundle_refusal(self, header)
            if refused is not None:
                self._app = {"cur": "", "hash": "", "sta": _APP_FAILED, "err": refused, "pack": "", "set": self._goal}
                log.warning("[%s] refuses %s: app.err %d", self.device_id, path.name, refused)
                return
            files = bundle_files(blob, header)
            sets = [
                parse_schema_v1(raw)
                for p, body in sorted(files.items())
                if p.startswith(FEATURES_DIR) and (raw := schema_from_module(p, body)) is not None
            ]
            spec = spec_v1.decode(files[SPEC_FILE]) if SPEC_FILE in files else {}
        except (BundleError, LearnError, spec_v1.SpecError) as exc:
            log.warning("[%s] cannot run %s: %s", self.device_id, path.name, exc)
            return
        hints = spec.get("sets", {})
        for s in sets:
            self._sets[s.key] = s
            alarms = hints.get(s.name, {}).get("alarms", {})
            self._alarm_roles[s.key] = {
                r: alarms[r] for r in ("active", "rtn", "ack") if isinstance(alarms.get(r), int)
            }
            set_hints = hints.get(s.name, {}).get("props", {})
            self._values[s.key] = {p.key: _start_value(p, set_hints.get(str(p.key), {})) for p in s.props}
            self._writable[s.key] = {p.key for p in s.props if p.writable}
            self._measurements[s.key] = {
                p.key: self._values[s.key][p.key]
                for p in s.props
                if p.type == PropType.FLOAT
                and set_hints.get(str(p.key), {}).get("kind", "measurement") == "measurement"
                and not p.writable
            }
        self._app = {
            "cur": f"{header.app}@{header.version}",
            "hash": header.sha256[:_APP_HASH_LEN],
            "sta": _APP_ACTIVE,
            "pack": header.pack,
            "set": f"{header.app}@{header.version}",
        }
        log.info("[%s] runs %s: %s", self.device_id, self._app["cur"], ", ".join(s.name for s in sets))

    def set_app_alarm(self, set_name: str, bit: int, *, active: bool) -> bool:
        """Raise a bit of a learned set's alarm, or clear it, as the application would.

        Raising sets the bit in the set's active property. Clearing drops it
        and sets it in the RTN property, where it stays until acknowledged.
        False when the node runs no set of that name with an active property.
        """
        self._install()
        key = next((k for k, s in self._sets.items() if s.name == set_name), None)
        roles = self._alarm_roles.get(key, {}) if key is not None else {}
        if key is None or "active" not in roles:
            return False
        mask = 1 << bit
        values = self._values[key]
        if active:
            values[roles["active"]] = int(values.get(roles["active"]) or 0) | mask
        else:
            values[roles["active"]] = int(values.get(roles["active"]) or 0) & ~mask
            if "rtn" in roles:
                values[roles["rtn"]] = int(values.get(roles["rtn"]) or 0) | mask
        log.info("[%s] %s alarm bit %d %s", self.device_id, set_name, bit, "raised" if active else "cleared")
        return True

    def learned_value(self, set_name: str, prop_name: str) -> Any:
        """A property's current value, by name (for tests)."""
        s = next(s for s in self._sets.values() if s.name == set_name)
        prop = next(p for p in s.props if p.name == prop_name)
        return self._values[s.key][prop.key]

    # ------------------------------------------------------------------ the report

    def _generate_feature_data(self) -> dict[str, Any]:
        self._install()
        data: dict[str, Any] = {
            NODE_SET: self._generate_node_data(),
            "pwr": self._generate_power_data(),
        }
        if self._app is not None:
            data["app"] = dict(self._app)
        else:
            data["app"] = {"cur": "", "hash": "", "sta": 0, "pack": ""}
        return data

    def _stamp_feature_mask(self, feature_data: dict[str, Any]) -> dict[str, Any]:
        """Declare the bundle's sets too, by key in ``featSets``, as a node running it does.

        The base declares only the compiled sets it emits; without the learned
        keys the gateway's featSets prune would drop the bundle's sets.
        """
        feature_data = super()._stamp_feature_mask(feature_data)
        node_props = feature_data.get(NODE_SET)
        if self._sets and isinstance(node_props, dict):
            compiled = list(node_props.get("featSets") or [])
            node_props["featSets"] = sorted({*compiled, *self._sets})
        return feature_data

    def _drift(self) -> None:
        for key, starts in self._measurements.items():
            for pkey, start in starts.items():
                value = self._values[key][pkey] + sim_rng.uniform(-_DRIFT / 3, _DRIFT / 3)
                self._values[key][pkey] = round(min(start + _DRIFT, max(start - _DRIFT, value)), 3)

    def _apply_writes(self, raw: Any) -> None:
        """Keep each write to a writable property of a learned set, from the request's int-keyed map."""
        if not isinstance(raw, dict):
            return
        for key, props in raw.items():
            if key not in self._sets or not isinstance(props, dict):
                continue
            roles = self._alarm_roles.get(key, {})
            for pkey, value in props.items():
                if pkey in self._writable[key]:
                    self._values[key][pkey] = value
                    log.info("[%s] %s.%s = %r", self.device_id, self._sets[key].name, pkey, value)
                # An acknowledgement clears the bits it names from RTN, as the firmware's does.
                if pkey == roles.get("ack") and "rtn" in roles and isinstance(value, int):
                    self._values[key][roles["rtn"]] = int(self._values[key].get(roles["rtn"]) or 0) & ~value

    async def handle_get(self, _request: Any, args: list[Any]) -> dict[int, Any] | None:
        # The base reads the desired map with the compiled data model, so the
        # learned sets' writes are taken out and applied here.
        if args and isinstance(args[0], dict):
            if self.online:
                self._apply_writes(args[0])
            args = [{k: v for k, v in args[0].items() if k not in self._sets}, *args[1:]]
        response = await super().handle_get(_request, args)
        if response is None or self._app is None:
            return response
        self._drift()
        for key, values in self._values.items():
            response.setdefault(key, {}).update(values)
        return response


def _start_value(prop: LearnedProp, hints: dict[str, Any]) -> Any:
    """A property's value before anyone writes it: its initial value from the schema."""
    if prop.type in _ARRAYS:
        return [_scalar_start(prop, hints)] * max(prop.array_count, 1)
    return _scalar_start(prop, hints)


def _scalar_start(prop: LearnedProp, hints: dict[str, Any]) -> Any:
    init = prop.init
    if prop.type == PropType.TEXT:
        return ""
    if prop.type == PropType.BYTE_STRING:
        return b""
    if prop.type == PropType.BOOL:
        return bool(int.from_bytes(init, "little"))
    if prop.type in (PropType.FLOAT, PropType.FLOAT_ARRAY):
        (value,) = struct.unpack("<f", init[:4])
        if math.isnan(value):
            lo, hi = hints.get("min"), hints.get("max")
            return round((lo + hi) / 2, 2) if lo is not None and hi is not None else 0.0
        return round(value, 4)
    (value,) = struct.unpack("<q", init[:8])
    return value
