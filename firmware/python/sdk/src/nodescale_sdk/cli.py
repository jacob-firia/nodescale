# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The ``nodescale`` command.

    nodescale app new <name> [--dir DIR]       a new application in DIR/<name> (DIR: here)
    nodescale app build [APP] [--out DIR]      APP's bundle, <name>-<version>.fpk (APP: here)
    nodescale app check [APP] [--previous FPK] what would stop APP on a node, before it is uploaded
    nodescale app schema app|set|spec          the JSON Schema of app.json, sets/<name>.json or spec.json
    nodescale app show <bundle.fpk>            verify a bundle and list what it holds
    nodescale app deploy <bundle.fpk> --gateway URL --user NAME [--rollout NODE,...] [--skip-upload]
                                               upload a bundle to a gateway, and roll it out
    nodescale app test [APP] [PYTEST ARGS]     run APP's tests/ on this machine, with fakes of the node
    nodescale pack check <pack> [--root DIR] [--framework DIR]
                                               check a pack's manifest (pack.yaml) on its own

``build`` is firmware/python/tools/bundle.py, which this package carries (``_fw/``, copied
into the wheel); run from the tree, it is that file itself. So an application builds to the
same bytes either way. The bundle goes beside the application's directory, not in it: every
file in the directory is part of the next bundle, except ``tests/``.

``check`` is ``nodescale_sdk.check``: the schemas, the API floor, a real build against the
node's limits, and every property key against the application's earlier bundle (``--previous``)
and its build history (``.nodescale-keys.json``, which ``build`` keeps). It exits 0 when the
application would install, else 1 with one line per problem. ``build`` refuses a renamed or
retyped key too, so the history never records one.

``deploy`` is ``nodescale_sdk.deploy``: it logs in to the gateway with a user name and a
password (from ``NODESCALE_PASSWORD``, or a prompt; never stored), uploads the bundle (an operator or an owner),
and rolls it out to the nodes ``--rollout`` names (an operator or an owner).

``test`` runs pytest on the application's ``tests/`` with the plugin from
``nodescale_sdk.testing``, whose ``node`` fixture runs the application on fakes of the core's
services (``nodescale_sdk/fakes/``). It needs pytest: ``pip install 'nodescale-sdk[test]'``. Its
exit code is pytest's: 0 every test passed, 1 a test failed, 5 no tests were collected; and 2
for a usage error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from types import ModuleType

from . import API_VERSION, __version__

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "template")


def firmware_python() -> str:
    """The folder holding tools/bundle.py and what it reads: the wheel's copy, else the tree's."""
    packaged = os.path.join(HERE, "_fw")
    if os.path.exists(os.path.join(packaged, "tools", "bundle.py")):
        return packaged
    # firmware/python/sdk/src/nodescale_sdk -> firmware/python
    return os.path.normpath(os.path.join(HERE, "..", "..", ".."))


def bundle_tool() -> ModuleType:
    """tools/bundle.py, loaded once."""
    if "nodescale_sdk._bundle" in sys.modules:
        return sys.modules["nodescale_sdk._bundle"]
    path = os.path.join(firmware_python(), "tools", "bundle.py")
    spec = importlib.util.spec_from_file_location("nodescale_sdk._bundle", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _fail(message: str) -> int:
    print("nodescale: %s" % message, file=sys.stderr)
    return 1


def new(name: str, where: str) -> int:
    # The template gives the application's feature set its name, so the name takes a set's
    # rule, and starts with a letter.
    from . import check as checks

    tool = bundle_tool()
    limits = checks.codecs(tool).limits
    if not (limits.SET_NAME.match(name) and name[0].isalpha()):
        return _fail("%r: an application's name is a lowercase letter, then [a-z0-9_], %d at most"
                     % (name, limits.SET_NAME_MAX))
    owners = tool._owners()
    if name in owners:
        return _fail("%r is the %s pack's feature set; the application's set takes its name"
                     % (name, owners[name]["pack"]))
    target = os.path.join(where, name)
    if os.path.exists(target):
        return _fail("%s already exists" % target)
    for root, dirs, files in os.walk(TEMPLATE):
        # pip compiles the template's valid Python (tests/test_main.py) when it installs the
        # package; the bytecode is the installation's, not the application's.
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for n in sorted(files):
            src = os.path.join(root, n)
            rel = os.path.relpath(src, TEMPLATE).replace("{{name}}", name)
            dst = os.path.join(target, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(src, encoding="utf-8") as f:
                text = f.read().replace("{{name}}", name).replace("{{api}}", str(API_VERSION))
            with open(dst, "w", encoding="utf-8") as f:
                f.write(text)
    print("created %s: main.py, app.json, sets/%s.json, spec.json, tests/test_main.py" % (target, name))
    print("test it with: nodescale app test %s" % target)
    print("build it with: nodescale app build %s" % target)
    return 0


def build(app_dir: str, out: str | None, source: bool, version: str | None) -> int:
    app_dir = os.path.abspath(app_dir)
    if not os.path.exists(os.path.join(app_dir, "app.json")):
        return _fail("%s has no app.json; name an application's directory" % app_dir)
    with open(os.path.join(app_dir, "app.json"), encoding="utf-8") as f:
        name = json.load(f).get("name")
    if name != os.path.basename(app_dir):
        return _fail("app.json names %r, but its directory is %r" % (name, os.path.basename(app_dir)))
    out = os.path.abspath(out or os.path.dirname(app_dir))
    if out == app_dir or out.startswith(app_dir + os.sep):
        return _fail("the bundle would land in the application, and be part of its next bundle")
    os.makedirs(out, exist_ok=True)
    tool = bundle_tool()
    from . import check as checks

    c = checks.codecs(tool)
    found: list[checks.Problem] = []
    declared = checks.declarations(app_dir, c, found)
    keys = checks.keys_of_declarations(declared)
    history = checks.read_history(app_dir)
    if history is not None:
        found += checks.key_changes(history["sets"], keys, checks.HISTORY)
    if found:
        for problem in found:
            _fail(str(problem))
        return 1
    path, header, blob = tool.build(name, source, version, out, {}, os.path.dirname(app_dir))
    checks.record_history(app_dir, name, header["version"], keys)
    print("%s: %d B, %d files, hash %s" % (path, len(blob), len(header["files"]),
                                            blob[tool.hash_at(blob, header):][:tool.HASH_LEN].hex()[:16]))
    return 0


def check(app_dir: str, previous: str | None) -> int:
    from . import check as checks

    report = checks.check(app_dir, bundle_tool(), previous)
    for problem in report.problems:
        _fail(str(problem))
    if not report.ok:
        print("%d problem(s); the application would not install as it is" % len(report.problems), file=sys.stderr)
        return 1
    meta = report.meta or {}
    print("%s %s: ok, a %d B bundle of %d files (a node holds %d B), API %d, %d set(s) of its own" % (
        meta.get("name"), meta.get("version"), report.bundle_bytes, report.files,
        checks.codecs(bundle_tool()).limits.MAX_BUNDLE_BYTES, meta.get("api"), len(report.declared or {})))
    return 0


def deploy(args: argparse.Namespace) -> int:
    from . import deploy as deploys

    nodes = [n.strip() for item in args.rollout or [] for n in item.split(",") if n.strip()]
    try:
        return deploys.deploy(args.bundle, args.gateway, bundle_tool(), user=args.user,
                              password_env=args.password_env, nodes=nodes, overwrite=args.overwrite,
                              skip_upload=args.skip_upload, cafile=args.cafile)
    except deploys.DeployError as e:
        return _fail(str(e))


def schema(which: str) -> int:
    from . import check as checks

    print(json.dumps(checks.schemas(checks.codecs(bundle_tool()))[which], indent=2))
    return 0


def _plugin_installed() -> bool:
    """Whether pytest finds the plugin by its entry point (an installed SDK), so ``-p`` would load it twice."""
    from importlib.metadata import entry_points

    return any(e.value == "nodescale_sdk.testing.plugin" for e in entry_points(group="pytest11"))


def test(app_dir: str, extra: list[str]) -> int:
    app_dir = os.path.abspath(app_dir)
    if not os.path.exists(os.path.join(app_dir, "app.json")):
        _fail("%s has no app.json; name an application's directory" % app_dir)
        return 2
    tests = os.path.join(app_dir, "tests")
    if not os.path.isdir(tests):
        _fail("%s has no tests/ folder; `nodescale app new` makes one to start from" % app_dir)
        return 2
    try:
        import pytest
    except ImportError:
        _fail("app test needs pytest: pip install 'nodescale-sdk[test]'")
        return 2
    # The application's own folder is the root, and no configuration above it applies: an
    # application inside another project's tree is tested the same way as one on its own.
    # importlib mode: a test module is not put on sys.path, so it cannot shadow an application
    # module of the same name, and two applications' test_main.py never collide.
    args = [tests, "--rootdir", app_dir, "-c", os.devnull, "-p", "no:cacheprovider",
            "--import-mode=importlib", "--nodescale-app", app_dir]
    if not _plugin_installed():
        args += ["-p", "nodescale_sdk.testing.plugin"]
    else:
        # pytest would rewrite the asserts of the plugin's package, which this command has
        # already imported; the plugin has none, so the warning that it cannot is noise.
        args += ["-W", "ignore:Module already imported so cannot be rewritten:pytest.PytestAssertRewriteWarning"]
    return int(pytest.main(args + extra))


def show(path: str) -> int:
    tool = bundle_tool()
    with open(path, "rb") as f:
        blob = f.read()
    try:
        header, files = tool.read(blob)
    except ValueError as e:
        return _fail("%s: %s" % (path, e))
    print("%s %s: pack %s, api %d, %d B, hash %s" % (
        header["app"], header["version"], header.get("pack") or "none", header["api"], len(blob),
        blob[tool.hash_at(blob, header):][:tool.HASH_LEN].hex()[:16]))
    for name, data in files.items():
        print("  %6d  %s" % (len(data), name))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="nodescale", description="Build NodeScale node applications.")
    ap.add_argument("--version", action="version", version="nodescale-sdk %s" % __version__)
    groups = ap.add_subparsers(dest="group", required=True)
    app = groups.add_parser("app", help="create and build an application").add_subparsers(dest="cmd", required=True)
    p = app.add_parser("new", help="a new application from the template")
    p.add_argument("name")
    p.add_argument("--dir", default=".", help="where to create it (default: here)")
    p = app.add_parser("build", help="build the application's bundle")
    p.add_argument("app", nargs="?", default=".", help="the application's directory (default: here)")
    p.add_argument("--out", help="where the .fpk goes (default: beside the application)")
    p.add_argument("--source", action="store_true", help="ship .py source, not .mpy")
    p.add_argument("--version", dest="app_version", help="override app.json's version (test builds)")
    p = app.add_parser("check", help="find what would stop the application on a node, before it is uploaded")
    p.add_argument("app", nargs="?", default=".", help="the application's directory (default: here)")
    p.add_argument("--previous", metavar="FPK", help="an earlier bundle of it: no property key may change name or type")
    p = app.add_parser("schema", help="print the JSON Schema of app.json, a set declaration or spec.json")
    p.add_argument("which", choices=["app", "set", "spec"])
    p = app.add_parser("deploy", help="upload a bundle to a gateway, and roll it out to named nodes")
    p.add_argument("bundle", help="the .fpk")
    p.add_argument("--gateway", required=True, help="the gateway's address, https://<host>")
    p.add_argument("--user", help="the gateway user (default: $NODESCALE_USER)")
    p.add_argument("--password-env", default="NODESCALE_PASSWORD",
                   help="the environment variable holding the password (default: NODESCALE_PASSWORD; else a prompt)")
    p.add_argument("--rollout", action="append", metavar="NODE[,NODE]", help="roll it out to these nodes")
    p.add_argument("--skip-upload", action="store_true", help="roll out a bundle already in the gateway's library")
    p.add_argument("--overwrite", action="store_true", help="replace a bundle of the same name in the library")
    p.add_argument("--cafile", help="a CA certificate (PEM) to trust for the gateway's address")
    p = app.add_parser("show", help="verify a bundle and list what it holds")
    p.add_argument("bundle")
    p = app.add_parser("test", help="run the application's tests on this machine, with fakes of the node")
    p.add_argument("app", nargs="?", default=".", help="the application's directory (default: here)")
    p.add_argument("pytest_args", nargs=argparse.REMAINDER, help="passed to pytest, e.g. -k NAME")
    pack = groups.add_parser("pack", help="create and check a pack").add_subparsers(dest="cmd", required=True)
    p = pack.add_parser("new", help="a new pack's manifest (packs/<name>/pack.yaml), checked")
    p.add_argument("name")
    p.add_argument("--owner", required=True, help="who maintains the pack")
    p.add_argument("--root", default=".", help="the repository the pack is in (default: here)")
    p.add_argument("--framework", help="the framework's folder inside the root, when the root is a product repository that includes it")
    p = pack.add_parser("check", help="check a pack's manifest (pack.yaml) against the core alone")
    p.add_argument("pack", help="the pack's folder, or its pack.yaml")
    p.add_argument("--root", help="what the manifest's paths are relative to (default: two folders above the pack's)")
    p.add_argument("--framework", help="the framework's folder inside the root, when the root is a product repository that includes it")
    args = ap.parse_args(argv)
    if args.group == "pack":
        from . import pack as packs

        if args.cmd == "new":
            return packs.new(args.name, args.root, args.owner, args.framework)
        return packs.run(args.pack, args.root, args.framework)
    try:
        if args.cmd == "new":
            return new(args.name, args.dir)
        if args.cmd == "build":
            return build(args.app, args.out, args.source, args.app_version)
        if args.cmd == "test":
            return test(args.app, args.pytest_args)
        if args.cmd == "check":
            return check(args.app, args.previous)
        if args.cmd == "schema":
            return schema(args.which)
        if args.cmd == "deploy":
            return deploy(args)
        return show(args.bundle)
    except SystemExit as e:                     # the bundle tool refuses with a message
        if isinstance(e.code, str):
            return _fail(e.code)
        raise


if __name__ == "__main__":
    sys.exit(main())
