# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale pack check``: one pack's manifest, checked against the core alone."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SDK, "src"))

pytest.importorskip("yaml")
pytest.importorskip("jsonschema")

from nodescale_sdk import cli, pack  # noqa: E402

REPO = Path(SDK).parents[2]


def _root(tmp_path: Path, manifest: str, *, lock: str | None = None) -> Path:
    """A root holding the probe pack's pack.yaml, a fragment file, and optionally a lock."""
    (tmp_path / "packs" / "probe").mkdir(parents=True)
    (tmp_path / "packs" / "probe" / "pack.yaml").write_text(manifest)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "features_probe.py").write_text("")
    if lock is not None:
        (tmp_path / "shared").mkdir()
        (tmp_path / "shared" / "feature_allocation.lock.yaml").write_text(lock)
    return tmp_path


MANIFEST = """\
apiVersion: nodescale/v1alpha2
kind: Pack
metadata: {name: probe, title: Probe}
spec:
  owner: Someone
  dataModel: {fragment: data/features_probe.py, keyRange: [96, 127]}
"""
LOCK = "ranges:\n  probe: {feature_keys: [96, 127]}\n"


def _check(root: Path) -> list[str]:
    return pack.check(root / "packs" / "probe" / "pack.yaml", root)


@pytest.mark.parametrize("name", ["demo"])
def test_this_repositorys_packs_pass(name: str) -> None:
    assert pack.check(REPO / "packs" / name / "pack.yaml", REPO) == []


def _product_root(tmp_path: Path) -> Path:
    """A product repository with no lock of its own, holding the framework in core/."""
    root = _root(tmp_path, MANIFEST)
    (root / "core" / "shared").mkdir(parents=True)
    (root / "core" / "shared" / "feature_allocation.lock.yaml").write_text(
        "ranges:\n  probe: {feature_keys: [200, 210]}\n"
    )
    return root


def test_a_product_root_is_held_to_the_lock_of_the_framework_it_names(tmp_path: Path) -> None:
    root = _product_root(tmp_path)
    manifest = root / "packs" / "probe" / "pack.yaml"

    assert any("differs from the allocation lock" in p for p in pack.check(manifest, root, Path("core")))
    assert pack.check(manifest, root) == []  # no framework named: no lock to hold it to


def test_pack_check_takes_the_framework_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _product_root(tmp_path)
    target = str(root / "packs" / "probe")

    assert cli.main(["pack", "check", target, "--root", str(root), "--framework", "core"]) == 1
    assert "differs from the allocation lock" in capsys.readouterr().out
    assert cli.main(["pack", "check", target, "--root", str(root)]) == 0


def test_a_sound_manifest_passes(tmp_path: Path) -> None:
    assert _check(_root(tmp_path, MANIFEST, lock=LOCK)) == []


def test_every_layer_is_optional(tmp_path: Path) -> None:
    only = "apiVersion: nodescale/v1alpha2\nkind: Pack\nmetadata: {name: probe, title: Probe}\nspec: {owner: Someone}\n"
    assert _check(_root(tmp_path, only)) == []


def test_an_unknown_field_is_refused(tmp_path: Path) -> None:
    problems = _check(_root(tmp_path, MANIFEST + "  sevices: {}\n"))
    assert any("sevices" in p for p in problems), problems


def test_the_name_must_be_the_folders(tmp_path: Path) -> None:
    problems = _check(_root(tmp_path, MANIFEST.replace("name: probe", "name: other")))
    assert problems == ["metadata.name 'other' is not its folder's name 'probe'"]


def test_a_missing_path_is_named(tmp_path: Path) -> None:
    problems = _check(_root(tmp_path, MANIFEST + "  web: {package: web/probe}\n"))
    assert problems == ["web.package 'web/probe' does not exist"]


def test_the_key_range_must_match_the_lock(tmp_path: Path) -> None:
    problems = _check(_root(tmp_path, MANIFEST, lock=LOCK.replace("[96, 127]", "[96, 111]")))
    assert problems == ["keyRange [96, 127] differs from the allocation lock's [96, 111]"]


def test_an_application_must_name_its_pack(tmp_path: Path) -> None:
    root = _root(tmp_path, MANIFEST + "  firmware: {apps: [apps/thing]}\n")
    (root / "apps" / "thing").mkdir(parents=True)
    (root / "apps" / "thing" / "app.json").write_text(json.dumps({"name": "thing", "pack": "else"}))
    assert _check(root) == ["apps/thing/app.json names pack 'else', not 'probe'"]


def test_the_command_exits_by_the_result(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _root(tmp_path, MANIFEST, lock=LOCK)
    assert cli.main(["pack", "check", str(root / "packs" / "probe")]) == 0
    assert capsys.readouterr().out.strip().endswith("pack.yaml: ok")
    (root / "data" / "features_probe.py").unlink()
    assert cli.main(["pack", "check", str(root / "packs" / "probe"), "--root", str(root)]) == 1


def test_lock_key_ranges_read_each_packs_own_lock(tmp_path):
    from nodescale_sdk.pack import lock_key_ranges

    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "feature_allocation.lock.yaml").write_text("ranges:\n  core: { feature_keys: [1, 31] }\n")
    (tmp_path / "packs" / "buoy").mkdir(parents=True)
    (tmp_path / "packs" / "buoy" / "feature_allocation.lock.yaml").write_text(
        "ranges:\n  buoy: { feature_keys: [32, 63] }\n"
    )
    assert lock_key_ranges(tmp_path) == {"core": [1, 31], "buoy": [32, 63]}


def _framework(root: Path, version: str) -> Path:
    (root / "VERSION").write_text(version + "\n")
    return root


def test_requires_is_checked_against_the_frameworks_version(tmp_path: Path) -> None:
    manifest = MANIFEST + "  requires: {nodescale: '>=0.7.0, <1.0.0'}\n"
    root = _framework(_root(tmp_path, manifest, lock=LOCK), "0.6.2")

    assert _check(root) == ["requires nodescale '>=0.7.0, <1.0.0', and the framework is 0.6.2"]


def test_a_met_requirement_passes(tmp_path: Path) -> None:
    manifest = MANIFEST + "  requires: {nodescale: '>=0.6, <1'}\n"

    assert _check(_framework(_root(tmp_path, manifest, lock=LOCK), "0.6.2")) == []


def test_a_malformed_requirement_is_refused(tmp_path: Path) -> None:
    problems = _check(_root(tmp_path, MANIFEST + "  requires: {nodescale: 'about 0.6'}\n", lock=LOCK))

    assert problems and problems[0].startswith("spec/requires/nodescale:"), problems


def test_a_pack_may_not_depend_on_itself(tmp_path: Path) -> None:
    problems = _check(_root(tmp_path, MANIFEST + "  depends: [probe]\n", lock=LOCK))

    assert problems == ["depends names the pack itself, 'probe'"]


def test_this_frameworks_version_matches_the_gateway_project() -> None:
    import tomllib

    project = tomllib.loads((REPO / "gateway" / "gateway-server" / "pyproject.toml").read_text())

    assert pack.framework_version(REPO) == project["project"]["version"]


@pytest.mark.parametrize(
    ("version", "requirement", "met"),
    [
        ("0.6.2", ">=0.6.2", True),
        ("0.6.2", ">0.6.2", False),
        ("0.6.2", "==0.6", False),
        ("1.0.0-rc1", "<1.0.0", False),
        ("0.10.0", ">0.9", True),
    ],
)
def test_satisfies(version: str, requirement: str, met: bool) -> None:
    assert pack.satisfies(version, requirement) is met


def _framework_root(tmp_path: Path, version: str = "0.6.2") -> Path:
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "feature_allocation.lock.yaml").write_text("ranges: {}\n")
    return _framework(tmp_path, version)


def test_pack_new_writes_a_manifest_that_passes_the_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _framework_root(tmp_path)

    assert cli.main(["pack", "new", "air_quality", "--owner", "Someone", "--root", str(root)]) == 0

    manifest = root / "packs" / "air_quality" / "pack.yaml"
    assert pack.check(manifest, root) == []
    assert pack.load_manifest(manifest)["spec"]["requires"] == {"nodescale": ">=0.6.0, <0.7.0"}
    assert capsys.readouterr().out.splitlines()[-1].endswith("pack.yaml: ok")


def test_pack_new_outside_a_framework_writes_no_requirement(tmp_path: Path) -> None:
    assert pack.new("probe", str(tmp_path), "Someone") == 0

    assert "requires" not in pack.load_manifest(tmp_path / "packs" / "probe" / "pack.yaml")["spec"]


def test_a_release_line_past_1_allows_the_major(tmp_path: Path) -> None:
    root = _framework_root(tmp_path, "2.3.1")

    pack.new("probe", str(root), "Someone")

    assert pack.load_manifest(root / "packs" / "probe" / "pack.yaml")["spec"]["requires"] == {
        "nodescale": ">=2.3.0, <3.0.0"
    }


@pytest.mark.parametrize("name", ["Air", "air-quality", "a" * 24])
def test_pack_new_refuses_a_bad_name(tmp_path: Path, name: str) -> None:
    assert pack.new(name, str(tmp_path), "Someone") == 2
    assert not (tmp_path / "packs").exists()


def test_the_manifest_schema_takes_the_bundle_header_s_pack_name() -> None:
    """pack.schema.json is read as it is (an editor reads it too), so it spells the rule out."""
    from nodescale_sdk.check import codecs

    rule = codecs(cli.bundle_tool()).limits.PACK.pattern
    schema = json.loads(pack.SCHEMA_PATH.read_text())
    assert schema["properties"]["metadata"]["properties"]["name"]["pattern"] == rule
    assert schema["properties"]["spec"]["properties"]["depends"]["items"]["pattern"] == rule


def test_pack_new_leaves_an_existing_pack_alone(tmp_path: Path) -> None:
    (tmp_path / "packs" / "probe").mkdir(parents=True)

    assert pack.new("probe", str(tmp_path), "Someone") == 2
    assert list((tmp_path / "packs" / "probe").iterdir()) == []


FRAGMENT = """\
from feature_encoder import Fragment, FeatureSet, PropDescriptor, PropType, PropAccess, spec_beside

PROBE = FeatureSet(name="probe", key=96, description="probe", properties=[
    PropDescriptor("level", 1, PropType.FLOAT, PropAccess.READ, description="level"),
])
PROBE_FRAGMENT = Fragment(pack="probe", feature_sets=[PROBE], spec=spec_beside(__file__, "probe.spec.json"))
"""


def _spec_root(tmp_path: Path, hints: dict) -> Path:
    """A root whose probe pack's fragment names a spec, built on this framework's encoder."""
    root = _root(
        tmp_path,
        MANIFEST.replace("data/features_probe.py,", "data/features_probe.py, symbol: PROBE_FRAGMENT,"),
        lock=LOCK,
    )
    (root / "shared" / "feature_encoder.py").write_bytes((REPO / "shared" / "feature_encoder.py").read_bytes())
    (root / "data" / "features_probe.py").write_text(FRAGMENT)
    (root / "data" / "probe.spec.json").write_text(json.dumps({"v": 1, "sets": {"probe": {"props": hints}}}))
    return root


def test_a_fragments_spec_that_fits_its_sets_passes(tmp_path: Path) -> None:
    assert _check(_spec_root(tmp_path, {"1": {"label": "Level", "unit": "m"}})) == []


def test_a_spec_key_missing_from_the_fragment_is_refused(tmp_path: Path) -> None:
    problems = _check(_spec_root(tmp_path, {"2": {"label": "Ghost"}}))
    assert len(problems) == 1
    assert "probe.spec.json" in problems[0]
    assert "no property key 2" in problems[0]


def test_a_symbol_the_fragment_lacks_is_named(tmp_path: Path) -> None:
    root = _spec_root(tmp_path, {})
    (root / "data" / "features_probe.py").write_text(FRAGMENT.replace("PROBE_FRAGMENT =", "OTHER ="))
    assert _check(root) == ["dataModel.symbol 'PROBE_FRAGMENT' is not defined in 'data/features_probe.py'"]


AGENT_MANIFEST = MANIFEST + "  agent: {path: packs/probe/agent}\n"
TOPIC = "---\nname: {name}\nsummary: One line about it.\nkind: guide\n---\n\n# Title\n\n{body}\n"


def _agent_root(tmp_path: Path, topics: dict[str, str]) -> Path:
    root = _root(tmp_path, AGENT_MANIFEST)
    folder = root / "packs" / "probe" / "agent"
    folder.mkdir()
    for name, text in topics.items():
        (folder / name).write_text(text)
    return root


def test_a_pack_with_sound_agent_topics_passes(tmp_path: Path) -> None:
    root = _agent_root(
        tmp_path,
        {
            "first.md": TOPIC.format(name="first", body="See [second](second.md#steps) or [the web](https://example.com)."),
            "second.md": TOPIC.format(name="second", body="[Back](#title)"),
        },
    )
    assert _check(root) == []


def test_the_demo_packs_agent_folder_is_checked() -> None:
    manifest = pack.load_manifest(REPO / "packs" / "demo" / "pack.yaml")
    assert manifest["spec"]["agent"] == {"path": "packs/demo/agent"}
    assert pack.agent_topic_problems(REPO / "packs" / "demo" / "agent", "demo") == []


def test_a_missing_agent_folder_is_named(tmp_path: Path) -> None:
    root = _root(tmp_path, AGENT_MANIFEST)
    assert _check(root) == ["agent.path 'packs/probe/agent' does not exist"]


def test_an_empty_agent_folder_is_refused(tmp_path: Path) -> None:
    root = _agent_root(tmp_path, {})
    assert _check(root) == ["agent.path 'packs/probe/agent' holds no topic"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("# No front matter\n", "no front matter"),
        ("---\nname: topic\n---\nbody\n", "summary is missing"),
        ("---\nname: topic\nsummary: '  '\n---\n", "summary is missing"),
        ("---\nname: other\nsummary: s\n---\n", "name 'other' is not its file's name 'topic'"),
        ("---\nname: Topic\nsummary: s\n---\n", "name must be [a-z0-9-]"),
        ("---\nname: topic\nsummary: s\nkind: recipe\n---\n", "kind 'recipe' is not one of guide, operation"),
        ("---\nname: topic\nsummary: s\nowner: me\n---\n", "front matter key 'owner'"),
        ("---\n[not, a, mapping]\n---\n", "front matter is not a mapping"),
        ("---\nname: topic\nsummary: " + "x" * 201 + "\n---\n", "summary must be one line of 200"),
    ],
)
def test_a_topic_without_sound_front_matter_is_refused(tmp_path: Path, text: str, problem: str) -> None:
    problems = _check(_agent_root(tmp_path, {"topic.md": text}))
    assert len(problems) == 1
    assert problem in problems[0]
    assert problems[0].startswith("agent.path 'packs/probe/agent': topic.md: ")


def test_an_oversize_topic_is_refused(tmp_path: Path) -> None:
    body = "word " * (pack.TOPIC_MAX_BYTES // 5)
    problems = _check(_agent_root(tmp_path, {"topic.md": TOPIC.format(name="topic", body=body)}))
    assert len(problems) == 1
    assert f"over the {pack.TOPIC_MAX_BYTES}-byte cap" in problems[0]


@pytest.mark.parametrize(
    ("link", "problem"),
    [
        ("../pack.yaml", "leaves the agent folder"),
        ("../../../secret.md", "leaves the agent folder"),
        ("/etc/passwd", "leaves the agent folder"),
        ("missing.md", "names no file in the folder"),
        ("http://example.com", "only https:// addresses"),
        ("file:///etc/passwd", "only https:// addresses"),
    ],
)
def test_a_link_out_of_the_folder_is_refused(tmp_path: Path, link: str, problem: str) -> None:
    for form in (f"[x]({link})", f"[x]: {link}"):
        root = tmp_path / str(abs(hash(form)))
        root.mkdir()
        problems = _check(_agent_root(root, {"topic.md": TOPIC.format(name="topic", body=form)}))
        assert len(problems) == 1, (form, problems)
        assert problem in problems[0]


def test_a_link_inside_code_is_not_a_link(tmp_path: Path) -> None:
    body = "Run `[x](../pack.yaml)` and\n\n```\n[y](/etc/passwd)\n```\n"
    assert _check(_agent_root(tmp_path, {"topic.md": TOPIC.format(name="topic", body=body)})) == []


def test_a_file_other_than_a_topic_is_refused(tmp_path: Path) -> None:
    root = _agent_root(tmp_path, {"topic.md": TOPIC.format(name="topic", body=""), "notes.txt": "x"})
    assert _check(root) == ["agent.path 'packs/probe/agent': 'notes.txt' is not a topic; the folder holds only *.md files"]


def test_the_schema_takes_agent_with_a_path_only(tmp_path: Path) -> None:
    root = _root(tmp_path, MANIFEST + "  agent: {path: packs/probe/agent, topics: 3}\n")
    assert any("Additional properties are not allowed ('topics'" in p for p in _check(root))
    root2 = tmp_path / "two"
    root2.mkdir()
    assert any("'path' is a required property" in p for p in _check(_root(root2, MANIFEST + "  agent: {}\n")))
