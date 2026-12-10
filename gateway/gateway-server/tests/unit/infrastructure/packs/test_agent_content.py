# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Serving a pack's agent topics: only its own folder, only well-formed topics."""

from __future__ import annotations

import os
from pathlib import Path

from src.infrastructure.packs import agent_content
from src.infrastructure.packs.agent_content import pack_topic, pack_topics, packs_roots

TOPIC = "---\nname: {name}\nsummary: What it covers.\nkind: {kind}\n---\n\n# Body\n"


def _pack(tmp_path: Path, agent_path: str = "packs/p/agent") -> list[Path]:
    root = tmp_path / "packs"
    (root / "p" / "agent").mkdir(parents=True)
    (root / "p" / "pack.yaml").write_text(f"spec:\n  agent:\n    path: {agent_path}\n", encoding="utf-8")
    return [root]


def _topic(roots: list[Path], name: str, text: str | None = None) -> None:
    (roots[0] / "p" / "agent" / f"{name}.md").write_text(
        text or TOPIC.format(name=name, kind="guide"), encoding="utf-8"
    )


def test_topics_are_listed_in_name_order_with_their_front_matter(tmp_path: Path) -> None:
    roots = _pack(tmp_path)
    _topic(roots, "b-topic")
    _topic(roots, "a-topic", TOPIC.format(name="a-topic", kind="operation"))
    topics = pack_topics("p", roots)
    assert topics is not None
    assert [(t.name, t.kind) for t in topics] == [("a-topic", "operation"), ("b-topic", "guide")]
    one = pack_topic("p", "a-topic", roots)
    assert one is not None
    assert one.body == "# Body\n"


def test_an_unknown_pack_is_none_and_a_pack_without_topics_is_empty(tmp_path: Path) -> None:
    roots = _pack(tmp_path)
    assert pack_topics("nosuch", roots) is None
    assert pack_topics("../p", roots) is None
    (roots[0] / "p" / "pack.yaml").write_text("spec: {}\n", encoding="utf-8")
    assert pack_topics("p", roots) == []


def test_an_agent_path_outside_the_pack_is_refused(tmp_path: Path) -> None:
    roots = _pack(tmp_path, agent_path="packs")
    _topic(roots, "a-topic")
    assert pack_topics("p", roots) == []
    assert pack_topic("p", "a-topic", roots) is None


def test_a_name_that_is_not_a_topic_name_is_refused(tmp_path: Path) -> None:
    roots = _pack(tmp_path)
    _topic(roots, "a-topic")
    (roots[0] / "p" / "secret.md").write_text(TOPIC.format(name="secret", kind="guide"), encoding="utf-8")
    for name in ("../secret", "A-Topic", "a-topic.md", ""):
        assert pack_topic("p", name, roots) is None


def test_a_topic_without_front_matter_or_with_a_wrong_name_is_left_out(tmp_path: Path) -> None:
    roots = _pack(tmp_path)
    _topic(roots, "bare", "# no front matter\n")
    _topic(roots, "renamed", TOPIC.format(name="other", kind="guide"))
    _topic(roots, "odd-kind", TOPIC.format(name="odd-kind", kind="secret"))
    topics = pack_topics("p", roots)
    assert topics is not None
    assert [(t.name, t.kind) for t in topics] == [("odd-kind", None)]


def test_the_setting_names_the_only_root() -> None:
    assert packs_roots("/srv/packs") == [Path("/srv/packs")]


def test_the_setting_may_name_several_roots() -> None:
    assert packs_roots(os.pathsep.join(["/srv/a", "", "/srv/b"])) == [Path("/srv/a"), Path("/srv/b")]


def test_the_defaults_stay_inside_the_framework() -> None:
    framework = Path(agent_content.__file__).resolve().parents[5]
    roots = packs_roots()
    assert roots, "the framework's own packs/ folder holds the reference application's pack"
    assert all(root.resolve().is_relative_to(framework) for root in roots), roots
