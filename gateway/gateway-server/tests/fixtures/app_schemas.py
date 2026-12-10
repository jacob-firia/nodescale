# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Application bundles and data models for the learned-feature-set tests.

``build_app_bundle`` runs the firmware's own ``bundle.py`` on the reference
application, compiling with PyPI's ``mpy-cross`` (a test dependency), so the
bundle is byte for byte what a developer uploads. ``core_registry`` is a
gateway whose data model has the core's sets and no pack: it has to learn the
reference application's ``envsns`` from the bundle.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.mesh import features_desc

REPO = Path(__file__).resolve().parents[4]
FIRMWARE_PY = REPO / "firmware" / "python"
#: The reference application's pack keeps its apps here.
DEMO_APPS = REPO / "packs" / "demo" / "apps"
BUNDLE_PY = FIRMWARE_PY / "tools" / "bundle.py"
GEN = FIRMWARE_PY / "gen" / "nodescale_features"

#: The reference application's display hints, in the spec.cbor shape.
ENVSNS_SPEC: dict[str, Any] = {
    "v": 1,
    "sets": {
        "envsns": {
            "label": "Environment",
            "help": "Temperature and humidity from the mikroBUS click board, with threshold alarms",
            "alarms": {
                "state": 20,
                "active": 21,
                "rtn": 22,
                "ack": 23,
                "bits": {
                    "0": {"label": "Temperature high", "severity": "warning"},
                    "1": {"label": "Temperature low", "severity": "warning"},
                    "2": {"label": "Humidity high", "severity": "warning"},
                    "3": {"label": "Humidity low", "severity": "info"},
                    "4": {"label": "Sensor board absent", "severity": "critical"},
                },
            },
            "props": {
                "1": {"label": "Air temperature", "unit": "°C", "decimals": 1, "kind": "measurement"},
                "2": {"label": "Humidity", "unit": "%RH", "decimals": 0, "kind": "measurement"},
                "4": {"label": "Sample interval", "unit": "s", "kind": "setting", "writable": True},
                "20": {"label": "Alarm", "kind": "alarm_state"},
                "23": {"label": "Acknowledge", "kind": "alarm_ack", "writable": True},
            },
        }
    },
}


def core_registry() -> Any:
    """A data model with only the core's sets: a gateway with no pack installed."""
    return features_desc._assemble([f for f in features_desc.FRAGMENTS if f.pack == "core"])


def build_app_bundle(
    out: Path,
    *,
    app: str = "envsensor",
    source: bool = False,
    version: str | None = None,
    spec: dict[str, Any] | None = None,
) -> bytes:
    """Build *app* from the demo pack's ``apps/`` with ``bundle.py``; *spec* replaces its spec.json."""
    apps = DEMO_APPS
    if spec is not None:
        apps = out / "apps"
        shutil.copytree(DEMO_APPS / app, apps / app, ignore=shutil.ignore_patterns("__pycache__"))
        (apps / app / "spec.json").write_text(json.dumps(spec))
    dest = out / "bundle"
    dest.mkdir(parents=True)
    cmd = [sys.executable, "-I", str(BUNDLE_PY), "build", app, "--apps", str(apps), "--out", str(dest)]
    if source:
        cmd.append("--source")
    if version:
        cmd += ["--version", version]
    subprocess.run(cmd, check=True, capture_output=True, env=dict(os.environ, NODESCALE_MPY_CROSS="pypi"))  # noqa: S603 -- the tree's own tool
    (fpk,) = dest.glob("*.fpk")
    return fpk.read_bytes()


def envsns_blob() -> bytes:
    registry = features_desc.get_registry()
    return bytes(registry.schema_blob(registry.features["envsns"]))


def with_property(
    blob: bytes, key: int, name: str, prop_type: int = 7, access: int = 1, init: bytes | None = None
) -> bytes:
    """A v1 schema with one more scalar property (a FLOAT by default) at the end.

    *init* is its 8-byte initial value; by default a NaN float.
    """
    raw = name.encode()
    prop = bytes([key, prop_type, access, 1]) + struct.pack("<H", 0) + bytes([0xFF, len(raw)]) + raw
    prop += init if init is not None else struct.pack("<f", math.nan) + b"\0\0\0\0"
    return blob[:3] + bytes([blob[3] + 1]) + blob[4:] + prop


def renamed(blob: bytes, name: str, key: int | None = None) -> bytes:
    """A v1 schema under another set name (and key)."""
    old_len = blob[4]
    head = bytearray(blob[:4])
    if key is not None:
        head[1] = key
    return bytes(head) + bytes([len(name)]) + name.encode() + blob[5 + old_len :]


def source_module(blob: bytes) -> bytes:
    """A generated set module carrying *blob*, as source."""
    return b"SCHEMA = " + repr(blob).encode() + b"\n"


#: The key of ``myset``, an application's own set in the tests (inside an application's range).
MYSET_KEY = 70


def myset_blob(*, extra: bool = False) -> bytes:
    """envsns's shape as an application's own set, ``myset`` at key 70; *extra* adds dew_point (11)."""
    blob = renamed(envsns_blob(), "myset", key=MYSET_KEY)
    return with_property(blob, 11, "dew_point") if extra else blob


#: Display hints for ``myset``, in the spec.cbor shape.
MYSET_SPEC: dict[str, Any] = {
    "v": 1,
    "sets": {
        "myset": {
            "label": "My readings",
            "props": {
                "1": {"label": "Air temperature", "unit": "°C", "decimals": 1, "kind": "measurement"},
                "4": {"label": "Sample interval", "unit": "s", "min": 1, "max": 3600, "kind": "setting"},
                "5": {"label": "Heater", "enum": {"0": "Off", "1": "On"}, "writable": False},
            },
            "alarms": {"state": 20, "bits": {"0": {"label": "Too hot", "severity": "warning"}}},
        }
    },
}


def myapp_bundle(version: str, *, extra: bool = False, spec: dict[str, Any] | None = None) -> bytes:
    """``myapp`` at *version*, pack ``myapp``, carrying ``myset`` as source; *spec* adds a spec.cbor."""
    from src.mesh import spec_v1
    from src.testing.bundles import make_bundle

    files = {
        "main.py": b"import nodescale\n",
        "lib/nodescale_features/myset.py": source_module(myset_blob(extra=extra)),
    }
    if spec is not None:
        files["spec.cbor"] = spec_v1.encode(spec)
    return make_bundle("myapp", version, files=files, api=11, header_extra={"pack": "myapp"})


#: ``climate``, an application from outside this repository: its own pack and a
#: set of its own at key 80, envsns's shape under another name, with hints.
CLIMATE_KEY = 80
#: ``faults_seen``, the UINT64 property ``climate`` takes its alarm acknowledgements on.
CLIMATE_ACK_KEY = 24
CLIMATE_SPEC: dict[str, Any] = {
    "v": 1,
    "sets": {
        "climate": {
            "label": "Climate",
            "help": "Readings from the climate board",
            "props": {
                "1": {"label": "Air temperature", "unit": "°C", "decimals": 1, "min": -40, "max": 125},
                "2": {"label": "Humidity", "unit": "%RH", "decimals": 0, "min": 0, "max": 100},
                "4": {"label": "Sample interval", "unit": "s", "min": 1, "max": 3600, "kind": "setting"},
            },
            # The ack goes to a property of the app's own naming, not alarms_ack.
            "alarms": {
                "active": 21,
                "rtn": 22,
                "ack": CLIMATE_ACK_KEY,
                "bits": {
                    "0": {"label": "Fan stalled", "severity": "critical"},
                    "1": {"label": "Filter due", "severity": "info"},
                },
            },
        }
    },
}


def climate_blob() -> bytes:
    """``climate``: envsns's shape at key 80, plus ``faults_seen`` (RW UINT64) for acknowledgements."""
    blob = renamed(envsns_blob(), "climate", key=CLIMATE_KEY)
    return with_property(blob, CLIMATE_ACK_KEY, "faults_seen", prop_type=5, access=3, init=bytes(8))


def climate_bundle(version: str = "0.1.0") -> bytes:
    """``climate`` at *version*, pack ``climate``, carrying its ``climate`` set and spec.cbor."""
    from src.mesh import spec_v1
    from src.testing.bundles import make_bundle

    files = {
        "main.py": b"from nodescale_features import climate\n",
        "lib/nodescale_features/climate.py": source_module(climate_blob()),
        "spec.cbor": spec_v1.encode(CLIMATE_SPEC),
    }
    return make_bundle("climate", version, files=files, api=11, header_extra={"pack": "climate"})
