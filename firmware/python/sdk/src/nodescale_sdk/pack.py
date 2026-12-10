# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale pack check``: is one pack's manifest (``pack.yaml``) sound on its own?

``nodescale pack new`` writes a manifest that passes it, for a new pack to grow from.

A pack declares what it adds to a product, layer by layer, in ``packs/<name>/pack.yaml``
(schema: ``pack.schema.json`` beside this file, ``apiVersion: nodescale/v1alpha2``).
Every layer is optional. This module checks one pack against the core alone, so a pack
author outside this repository runs the same check the product's generator runs:

- the manifest matches the schema;
- ``metadata.name`` is the name of the folder that holds it;
- every path it names exists (paths are relative to the root it is checked against);
- its data-model key range is the one the allocation lock records for it, when the root
  has a lock (its own, or, when the root is a product repository that includes the framework,
  the framework's, in the folder the caller names with ``framework``);
- each application folder it lists holds an ``app.json`` whose ``pack`` is this pack;
- the display hints its data-model fragment names (``Fragment.spec``, a spec v1 document)
  describe only the fragment's own sets and property keys, when the manifest names the
  fragment's ``symbol`` and the root holds the framework the fragment is built on;
- its agent content (``spec.agent``, experimental) is a folder of Markdown topics only,
  each opening with front matter that names it after its file and gives a one-line summary,
  within the size cap, and linking to no file outside the folder (``agent_topic_problems``);
- it does not depend on itself, and the framework's ``VERSION`` (beside the lock) meets
  its ``requires.nodescale``.

Checks that need a whole product (which packs it lists, that each pack's ``depends`` is
listed before it) are the product generator's. Needs PyYAML and jsonschema: ``pip install 'nodescale-sdk[pack]'``.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).with_name("pack.schema.json")
API_VERSION = "nodescale/v1alpha2"
MANIFEST = "pack.yaml"
#: Where the allocation lock sits, relative to the root a pack is checked against.
LOCK = Path("shared") / "feature_allocation.lock.yaml"


class PackError(Exception):
    """A manifest cannot be read at all (no file, not YAML)."""


def _deps() -> tuple[Any, Any]:
    try:
        import jsonschema
        import yaml
    except ImportError as exc:  # pragma: no cover - the extra's absence
        raise PackError("pack check needs PyYAML and jsonschema: pip install 'nodescale-sdk[pack]'") from exc
    return yaml, jsonschema


def load_manifest(path: Path) -> dict[str, Any]:
    """The manifest at ``path`` as a mapping, unchecked."""
    yaml, _ = _deps()
    try:
        doc = yaml.safe_load(path.read_text())
    except OSError as exc:
        raise PackError(f"{path}: {exc.strerror or exc}") from exc
    except yaml.YAMLError as exc:
        raise PackError(f"{path}: not YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise PackError(f"{path}: not a mapping")
    return doc


def manifests(root: Path) -> list[Path]:
    """Every pack manifest under ``root``: ``packs/*/pack.yaml``, by folder name."""
    return sorted((root / "packs").glob(f"*/{MANIFEST}"))


def lock_path(root: Path, framework: Path | None = None) -> Path | None:
    """The allocation lock a pack under ``root`` is held to: the root's, else the framework's.

    ``framework`` is the framework's folder inside a product repository's root (relative to
    it, or absolute); without it, only the root's own lock counts.
    """
    for path in (root / LOCK, *((root / framework / LOCK,) if framework is not None else ())):
        if path.exists():
            return path
    return None


def lock_key_ranges(root: Path, framework: Path | None = None) -> dict[str, list[int]] | None:
    """Each pack's key range in the allocation locks, or None when the root has no core lock.

    The core's lock records the core's range; each pack's own lock
    (``packs/<pack>/feature_allocation.lock.yaml``, in the framework's tree or
    the root's) records that pack's.
    """
    yaml, _ = _deps()
    path = lock_path(root, framework)
    if path is None:
        return None
    core = path.parent.parent
    ranges: dict[str, list[int]] = {}
    pack_locks = {p.resolve() for base in (core, root) for p in (base / "packs").glob(f"*/{LOCK.name}")}
    for lock_file in [path, *sorted(pack_locks)]:
        lock = yaml.safe_load(lock_file.read_text())
        for name, r in (lock.get("ranges") or {}).items():
            ranges[name] = list(r["feature_keys"])
    return ranges


def framework_version(root: Path, framework: Path | None = None) -> str | None:
    """The framework version a pack under ``root`` is checked against, or None outside one.

    It is the ``VERSION`` file beside the framework's allocation lock: the root's own
    when the root is the framework, else the one in the ``framework`` folder.
    """
    lock = lock_path(root, framework)
    if lock is None:
        return None
    path = lock.parent.parent / "VERSION"
    return path.read_text().strip() if path.exists() else None


def _release(version: str) -> tuple[int, int, int]:
    """``major.minor.patch`` of a version, missing parts as 0 and any suffix dropped."""
    parts = [int(p) for p in version.split("-")[0].split("+")[0].strip().split(".")] + [0, 0]
    return parts[0], parts[1], parts[2]


def satisfies(version: str, requirement: str) -> bool:
    """Whether ``version`` meets every comma-separated comparison in ``requirement``."""
    compare = {
        ">=": lambda a, b: a >= b,
        "<=": lambda a, b: a <= b,
        "==": lambda a, b: a == b,
        ">": lambda a, b: a > b,
        "<": lambda a, b: a < b,
    }
    have = _release(version)
    for clause in requirement.split(","):
        clause = clause.strip()
        op = next(o for o in (">=", "<=", "==", ">", "<") if clause.startswith(o))
        if not compare[op](have, _release(clause[len(op) :])):
            return False
    return True


def manifest_paths(spec: dict[str, Any]) -> list[tuple[str, str]]:
    """``(field, path)`` for every path the manifest's spec names."""
    out: list[tuple[str, str]] = []
    for layer in ("gateway", "web"):
        if layer in spec:
            out.append((f"{layer}.package", spec[layer]["package"]))
    if "dataModel" in spec:
        out.append(("dataModel.fragment", spec["dataModel"]["fragment"]))
    for i, app in enumerate(spec.get("firmware", {}).get("apps", [])):
        out.append((f"firmware.apps[{i}]", app))
    if "commands" in spec.get("cloud", {}):
        out.append(("cloud.commands", spec["cloud"]["commands"]))
    if "agent" in spec:
        out.append(("agent.path", spec["agent"]["path"]))
    return out


def check(path: Path, root: Path, framework: Path | None = None) -> list[str]:
    """Every problem with the manifest at ``path``, checked against ``root``; empty when sound."""
    _, jsonschema = _deps()
    doc = load_manifest(path)
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text()))
    errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        return [f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}" for e in errors]

    name = doc["metadata"]["name"]
    spec = doc["spec"]
    problems: list[str] = []
    if path.parent.name != name:
        problems.append(f"metadata.name '{name}' is not its folder's name '{path.parent.name}'")
    for field, rel in manifest_paths(spec):
        if not (root / rel).exists():
            problems.append(f"{field} '{rel}' does not exist")

    if "dataModel" in spec:
        ranges = lock_key_ranges(root, framework)
        if ranges is not None:
            lock = ranges.get(name)
            if lock is None:
                problems.append(f"{LOCK.as_posix()} has no range for '{name}'")
            elif lock != spec["dataModel"]["keyRange"]:
                problems.append(f"keyRange {spec['dataModel']['keyRange']} differs from the allocation lock's {lock}")

    if name in spec.get("depends", []):
        problems.append(f"depends names the pack itself, '{name}'")
    requirement = spec.get("requires", {}).get("nodescale")
    version = framework_version(root, framework) if requirement else None
    if requirement and version is not None and not satisfies(version, requirement):
        problems.append(f"requires nodescale '{requirement}', and the framework is {version}")

    for rel in spec.get("firmware", {}).get("apps", []):
        app_json = root / rel / "app.json"
        if not app_json.exists():
            continue
        try:
            pack = json.loads(app_json.read_text()).get("pack")
        except json.JSONDecodeError as exc:
            problems.append(f"{rel}/app.json: not JSON: {exc}")
            continue
        if pack != name:
            problems.append(f"{rel}/app.json names pack '{pack}', not '{name}'")
    problems.extend(fragment_spec_problems(root, spec, framework))
    if "agent" in spec and (root / spec["agent"]["path"]).exists():
        problems.extend(agent_topic_problems(root / spec["agent"]["path"], f"agent.path '{spec['agent']['path']}'"))
    return problems


#: A topic's name: its file's name without ``.md``.
TOPIC_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
#: The largest topic, in bytes: an agent reads a whole topic when it asks for one.
TOPIC_MAX_BYTES = 16 * 1024
#: The longest summary, in characters: every topic's summary is in the index an agent reads first.
SUMMARY_MAX = 200
#: ``guide`` explains; ``operation`` is the steps of one task.
TOPIC_KINDS = ("guide", "operation")
_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)
_FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.DOTALL | re.MULTILINE)
_CODE = re.compile(r"`[^`\n]*`")
_INLINE_LINK = re.compile(r"\]\(\s*<?([^)\s>]*)>?(?:\s+[\"'(][^)]*)?\)")
_REFERENCE_LINK = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?([^\s>]+)>?", re.MULTILINE)
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def agent_topic_problems(folder: Path, where: str) -> list[str]:
    """Problems with a folder of agent topics (a pack's ``spec.agent`` folder, or the framework's guide).

    A topic is a ``*.md`` file directly in the folder, opening with YAML front matter: ``name``
    (the file's name without ``.md``), ``summary`` (one line) and optionally ``kind``
    (``guide`` or ``operation``). Its links may go to an anchor, to an ``https://`` address
    or to another file in the same folder, never to a file outside it.
    """
    yaml, _ = _deps()
    if not folder.is_dir():
        return [f"{where} is not a folder"]
    entries = sorted(folder.iterdir())
    topics = [e for e in entries if e.is_file() and e.suffix == ".md"]
    problems = [f"{where}: '{e.name}' is not a topic; the folder holds only *.md files" for e in entries if e not in topics]
    if not topics:
        problems.append(f"{where} holds no topic")
    for topic in topics:
        problems.extend(f"{where}: {topic.name}: {p}" for p in _topic_problems(topic, folder, yaml))
    return problems


def _topic_problems(path: Path, folder: Path, yaml: Any) -> list[str]:
    raw = path.read_bytes()
    out: list[str] = []
    if len(raw) > TOPIC_MAX_BYTES:
        out.append(f"{len(raw)} bytes, over the {TOPIC_MAX_BYTES}-byte cap")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [*out, "not UTF-8"]
    match = _FRONT_MATTER.match(text)
    if match is None:
        return [*out, "no front matter (a '---' block giving name and summary)", *_link_problems(text, path, folder)]
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        meta = None
        out.append(f"front matter is not YAML: {exc}")
    if meta is not None and not isinstance(meta, dict):
        out.append("front matter is not a mapping")
    elif isinstance(meta, dict):
        out.extend(_meta_problems(meta, path.stem))
    return [*out, *_link_problems(match.group(2), path, folder)]


def _meta_problems(meta: dict[Any, Any], stem: str) -> list[str]:
    out = [f"front matter key '{k}' is not one of name, summary, kind" for k in meta if k not in ("name", "summary", "kind")]
    name = meta.get("name")
    if not isinstance(name, str) or not TOPIC_NAME.match(name):
        out.append("name must be [a-z0-9-], 48 characters at most, starting with a letter or digit")
    elif name != stem:
        out.append(f"name '{name}' is not its file's name '{stem}'")
    summary = meta.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        out.append("summary is missing")
    elif "\n" in summary.strip() or len(summary) > SUMMARY_MAX:
        out.append(f"summary must be one line of {SUMMARY_MAX} characters at most")
    if "kind" in meta and meta["kind"] not in TOPIC_KINDS:
        out.append(f"kind '{meta['kind']}' is not one of {', '.join(TOPIC_KINDS)}")
    return out


def _link_problems(body: str, path: Path, folder: Path) -> list[str]:
    prose = _CODE.sub("", _FENCE.sub("", body))
    targets = _INLINE_LINK.findall(prose) + _REFERENCE_LINK.findall(prose)
    out: list[str] = []
    for target in targets:
        bare = target.split("#", 1)[0]
        if not bare:
            continue  # an anchor in the same topic
        if _SCHEME.match(target):
            if not target.startswith("https://"):
                out.append(f"link '{target}': only https:// addresses may leave the folder")
            continue
        resolved = (path.parent / bare).resolve()
        if bare.startswith("/") or not resolved.is_relative_to(folder.resolve()):
            out.append(f"link '{target}' leaves the agent folder")
        elif not resolved.is_file():
            out.append(f"link '{target}' names no file in the folder")
    return out


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fragment_spec_problems(root: Path, spec: dict[str, Any], framework: Path | None = None) -> list[str]:
    """Problems with the display hints the pack's data-model fragment names; empty when sound.

    The fragment is imported (its folder and the framework's ``shared/`` on the path, so
    it finds the framework's encoder) to read its sets and its ``spec``, and the document
    is checked with the spec v1 codec this package carries. A manifest that names no
    ``symbol``, or a root without a framework, has nothing to check here.
    """
    data_model = spec.get("dataModel", {})
    symbol = data_model.get("symbol")
    lock = lock_path(root, framework)
    if symbol is None or lock is None:
        return []
    rel = data_model["fragment"]
    path = root / rel
    if not path.exists():
        return []  # already named as a missing path
    from .cli import firmware_python

    added = [str(lock.parent), str(path.parent)]
    sys.path[:0] = added
    try:
        module = _load(f"_nodescale_pack_fragment_{path.stem}", path)
        fragment = getattr(module, symbol, None)
    except Exception as exc:  # noqa: BLE001 -- any failure to import the fragment is the finding
        return [f"dataModel.fragment '{rel}' cannot be imported: {type(exc).__name__}: {exc}"]
    finally:
        for entry in added:
            sys.path.remove(entry)
    if fragment is None:
        return [f"dataModel.symbol '{symbol}' is not defined in '{rel}'"]
    spec_file = getattr(fragment, "spec", None)
    if spec_file is None:
        return []
    codec = _load("_nodescale_pack_spec_v1", Path(firmware_python()) / "tools" / "spec_v1.py")
    sets = {fs.name: {p.key: bool(int(p.access) & 2) for p in fs.properties} for fs in fragment.feature_sets}
    try:
        codec.check(json.loads(Path(spec_file).read_text(encoding="utf-8")), sets)
    except (OSError, ValueError) as exc:
        return [f"dataModel spec '{spec_file}': {exc}"]
    return []


SCAFFOLD = """\
apiVersion: {api}
kind: Pack
metadata:
  name: {name}
  title: {title}
spec:
  owner: {owner}
{requires}  # Add each layer the pack has; every one is optional, and `nodescale pack check`
  # checks each path it names. For example:
  # depends: [other_pack]              # packs the product must list before this one
  # gateway:
  #   package: path/to/the/gateway/package
  #   registration: package.registration:{name}_registration
  # web:
  #   package: path/to/the/web/package
  #   export: {name}WebPack
  # dataModel:                         # and the same range in the allocation lock
  #   fragment: path/to/features_{name}.py
  #   symbol: FRAGMENT
  #   keyRange: [96, 127]
  # firmware:
  #   apps: [path/to/an/app]           # each with an app.json naming this pack
  # agent:                             # experimental: Markdown topics for agents
  #   path: packs/{name}/agent
"""


def _requirement(version: str | None) -> str:
    """The framework releases a new pack is written for: the current one's compatible line."""
    if version is None:
        return ""
    major, minor, _ = _release(version)
    upper = f"0.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0"
    return f"  requires:\n    nodescale: '>={major}.{minor}.0, <{upper}'\n"


def new(name: str, root: str, owner: str, framework: str | None = None) -> int:
    """The ``nodescale pack new`` command: write ``packs/<name>/pack.yaml`` and check it."""
    from .check import codecs
    from .cli import bundle_tool

    limits = codecs(bundle_tool()).limits
    if not limits.PACK.match(name):
        print(f"error: {name!r}: a pack's name is [a-z0-9_], {limits.PACK_MAX} characters at most")
        return 2
    base = Path(root)
    path = base / "packs" / name / MANIFEST
    if path.parent.exists():
        print(f"error: {path.parent} already exists")
        return 2
    title = name.replace("_", " ").capitalize()
    text = SCAFFOLD.format(
        api=API_VERSION, name=name, title=title, owner=owner, requires=_requirement(framework_version(base, _framework(framework)))
    )
    path.parent.mkdir(parents=True)
    path.write_text(text)
    print(f"created {path}")
    return run(str(path), root, framework)


def _framework(framework: str | None) -> Path | None:
    return Path(framework) if framework else None


def run(target: str, root: str | None, framework: str | None = None) -> int:
    """The ``nodescale pack check`` command: 0 when every manifest checked is sound."""
    given = Path(target)
    path = given / MANIFEST if given.is_dir() else given
    base = Path(root) if root else path.parent.parent.parent
    try:
        problems = check(path, base, _framework(framework))
    except PackError as exc:
        print(f"error: {exc}")
        return 2
    for problem in problems:
        print(f"{path}: {problem}")
    if problems:
        return 1
    print(f"{path}: ok")
    return 0
