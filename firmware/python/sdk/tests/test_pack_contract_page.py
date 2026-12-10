# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``pack-contract.md`` labels every manifest key once, as stable or experimental."""

from __future__ import annotations

import json
import re
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "src" / "nodescale_sdk"
SCHEMA = json.loads((PKG / "pack.schema.json").read_text())
PAGE = (PKG / "pack-contract.md").read_text()


def _keys(node: dict, prefix: str = "") -> list[str]:
    out: list[str] = []
    for name, sub in node.get("properties", {}).items():
        out.append(prefix + name)
        out.extend(_keys(sub, f"{prefix}{name}."))
    return out


def _labels() -> dict[str, list[str]]:
    manifest = PAGE.split("## Manifest keys", 1)[1]
    labels: dict[str, list[str]] = {}
    for key, label in re.findall(r"^\| `([\w.]+)` \| (\w+) \|", manifest, flags=re.MULTILINE):
        labels.setdefault(key, []).append(label)
    return labels


def test_every_manifest_key_has_exactly_one_label() -> None:
    labels = _labels()
    assert sorted(labels) == sorted(_keys(SCHEMA))
    assert all(len(v) == 1 and v[0] in {"stable", "experimental"} for v in labels.values()), labels


def test_the_agent_key_added_this_release_is_experimental() -> None:
    labels = _labels()
    assert labels["spec.agent"] == ["experimental"]
    assert labels["spec.agent.path"] == ["experimental"]
