# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each installed pack's agent topics, read from its manifest's ``spec.agent`` folder.

A pack ships short Markdown topics an agent reads about it (its feature sets in
words, its alarms, its operations). Its manifest, ``<packs>/<id>/pack.yaml``,
names the folder in ``spec.agent.path``, relative to the directory that holds
``packs/``. The pack checker has already held each topic to its rules (front
matter with name and summary, a size cap, links that stay in the folder); this
module only serves them, and refuses anything outside the pack's own folder.

Where the packs are: the folders ``PACKS_ROOT`` names (the gateway image copies
every pack to ``/app/packs``; a product run from source names its own), otherwise
the framework's own ``packs/`` folders, beside the gateway project and at the
framework's root. The framework never looks above its own root: a product's
packs are the product's to name.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

__all__ = ["AgentTopic", "pack_topic", "pack_topics", "packs_roots"]

TOPIC_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
TOPIC_KINDS = ("guide", "operation")
PACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)
# The licence header a topic carries after its front matter is for the file, not the reader.
_SPDX_COMMENTS = re.compile(r"\A(?:\s*<!--\s*SPDX-[^\n]*?-->[ \t]*\r?\n)+")
_GATEWAY_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class AgentTopic:
    """One topic: its front matter and its Markdown body."""

    name: str
    summary: str
    kind: str | None
    body: str


def packs_roots(packs_root: str = "") -> list[Path]:
    """The folders that hold ``<id>/pack.yaml``: those ``packs_root`` names (separated by
    ``os.pathsep``) when set, else the framework's own that exist."""
    if packs_root:
        return [Path(part) for part in packs_root.split(os.pathsep) if part]
    candidates = [_GATEWAY_ROOT / "packs", _GATEWAY_ROOT.parents[1] / "packs"]
    return [c for c in candidates if c.is_dir()]


def _agent_folder(pack_id: str, roots: list[Path]) -> Path | None:
    """The pack's agent folder, or None when the pack has none or names one outside its own folder."""
    if not PACK_ID.match(pack_id):
        return None
    for root in roots:
        manifest = root / pack_id / "pack.yaml"
        if not manifest.is_file():
            continue
        doc: Any = yaml.safe_load(manifest.read_text(encoding="utf-8"))
        spec = doc.get("spec") if isinstance(doc, dict) else None
        agent = spec.get("agent") if isinstance(spec, dict) else None
        path = agent.get("path") if isinstance(agent, dict) else None
        if not isinstance(path, str):
            return None
        folder = (root.parent / path).resolve()
        if not folder.is_relative_to((root / pack_id).resolve()) or not folder.is_dir():
            return None
        return folder
    return None


def _read(path: Path) -> AgentTopic | None:
    match = _FRONT_MATTER.match(path.read_text(encoding="utf-8"))
    if match is None:
        return None
    meta: Any = yaml.safe_load(match.group(1))
    if not isinstance(meta, dict) or meta.get("name") != path.stem or not isinstance(meta.get("summary"), str):
        return None
    kind = meta.get("kind")
    return AgentTopic(
        name=path.stem,
        summary=meta["summary"],
        kind=kind if kind in TOPIC_KINDS else None,
        body=_SPDX_COMMENTS.sub("", match.group(2).lstrip("\n")).lstrip("\r\n"),
    )


def pack_topics(pack_id: str, roots: list[Path]) -> list[AgentTopic] | None:
    """The pack's topics in name order; ``[]`` for a pack with no agent folder, None for no such pack."""
    if not PACK_ID.match(pack_id) or not any((root / pack_id / "pack.yaml").is_file() for root in roots):
        return None
    folder = _agent_folder(pack_id, roots)
    if folder is None:
        return []
    topics = (_read(path) for path in sorted(folder.glob("*.md")) if TOPIC_NAME.match(path.stem))
    return [topic for topic in topics if topic is not None]


def pack_topic(pack_id: str, name: str, roots: list[Path]) -> AgentTopic | None:
    """One topic by name, or None: an unknown pack or topic, or a name that is not a topic name."""
    if not TOPIC_NAME.match(name):
        return None
    folder = _agent_folder(pack_id, roots)
    if folder is None:
        return None
    path = folder / f"{name}.md"
    return _read(path) if path.is_file() else None
