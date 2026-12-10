#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The SDK's acceptance: from the wheel alone, a new application's reading reaches the gateway.

    python3 firmware/python/sdk/tests/clean_venv_acceptance.py [--wheelhouse DIR] [--keep]

1. Builds the nodescale-sdk wheel (``uv build``) into a wheelhouse beside PyPI's mpy-cross,
   pytest, PyYAML and jsonschema wheels (``pip download``), unless --wheelhouse names a folder
   already holding them.
2. Makes a clean virtual environment and installs ``nodescale-sdk[test,pack]`` into it from the
   wheelhouse alone (``pip install --no-index``): nothing from this repository is on its path.
   The wheel installs exactly the ``nodescale_sdk`` module, the ``nodescale`` command and its
   pytest plugin, and nothing under any other name. ``nodescale pack check`` passes on this
   repository's demo pack.
3. In an empty folder, as a developer would: ``nodescale app new climate``; adds a property,
   ``air_temp``, to its set file (``sets/<app>.json``), its label and unit to ``spec.json``, and a line that
   sets it to ``main.py``; ``nodescale app test climate`` (the template's tests, on the laptop
   fakes); ``nodescale app check climate``; ``nodescale app build climate``.
4. Checks the tree's bundle tool builds the same application to the same bytes.
5. Boots the reference application's gateway server on the ``learned_app`` fleet, whose
   tst_node-1 runs ``climate`` 0.1.0 from the gateway's library, with login on and one owner;
   ``nodescale app deploy`` from the clean environment logs in as that owner and uploads the
   bundle; then it polls and reads what the console reads (the advanced schema and values
   of node-tst_node-1): the new property is there, under its label and unit, with a value.
   The console's rendering of that answer is its own e2e test
   (``packs/demo/web``, ``pnpm test:e2e``).

Needs uv, network access for step 1's download (or --wheelhouse), and the environment of the
gateway server that runs the reference application (``uv sync`` in its folder). That folder is
--gateway, or else the first ``gateway-server`` folder holding ``main_demo_local.py``, directly
in this checkout or a folder above it or one subfolder down, since a repository that includes the
framework may keep its own runner beside it. With no such runner (a clone of this repository alone), it is this repository's
own ``gateway/gateway-server``, started through the gateway image's entry point,
``python -m src.cli.serve.run``. Exits 0 on success.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.dirname(HERE)
PYDIR = os.path.dirname(SDK)
REPO = os.path.normpath(os.path.join(PYDIR, "..", ".."))
RUNNER = "main_demo_local.py"
#: The framework's own way to serve the reference application: the gateway image's entry point.
ENTRY = ("-m", "src.cli.serve.run")
ENTRY_FILE = os.path.join("src", "cli", "serve", "run.py")


def _subfolders(here: str) -> list[str]:
    try:
        names = sorted(os.listdir(here))
    except OSError:
        return []
    return [n for n in names if n != "node_modules" and os.path.isdir(os.path.join(here, n))]


def find_gateway(start: str) -> str | None:
    """The first gateway-server folder holding the reference application's runner, upward: in
    each folder, its own gateway-server, then one in each subfolder, in name order."""
    here = os.path.abspath(start)
    while True:
        for candidate in [os.path.join(here, "gateway-server")] + [
                os.path.join(here, n, "gateway-server") for n in _subfolders(here)]:
            if os.path.isfile(os.path.join(candidate, RUNNER)):
                return candidate
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def gateway_command(gateway: str) -> list[str] | None:
    """How to start the reference application in *gateway*: its runner, else the entry point."""
    if os.path.isfile(os.path.join(gateway, RUNNER)):
        return ["uv", "run", "python", RUNNER]
    if os.path.isfile(os.path.join(gateway, ENTRY_FILE)):
        return ["uv", "run", "python", *ENTRY]
    return None


MPY_CROSS = "mpy-cross==1.29.0.post2"
PYTEST = "pytest>=8,<9"
#: The SDK's ``pack`` extra, as its pyproject.toml pins it.
PACK = ("pyyaml==6.0.1", "jsonschema==4.23.0")
DEMO_PACK = os.path.join(REPO, "packs", "demo")
NODE = "node-tst_node-1"
NEW_PROP = {"name": "air_temp", "type": "float", "access": "read", "change": "deadband_1_0",
            "description": "Air temperature (C)"}
NEW_HINT = {"label": "Air temperature", "unit": "°C", "decimals": 1, "min": -40, "max": 125,
            "kind": "measurement"}


def step(text: str) -> None:
    print("--", text, flush=True)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise SystemExit("FAILED: %s\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))
    return r


def wheelhouse(tmp: str, given: str | None) -> str:
    wh = os.path.join(tmp, "wheels")
    os.makedirs(wh)
    run(["uv", "build", "--wheel", SDK, "-o", wh])
    if given:
        for n in os.listdir(given):
            if n.endswith(".whl"):
                shutil.copy(os.path.join(given, n), wh)
    else:
        dl = os.path.join(tmp, "download-venv")
        run([sys.executable, "-m", "venv", dl])
        run([os.path.join(dl, "bin", "pip"), "download", "--only-binary=:all:", "-d", wh, MPY_CROSS, PYTEST, *PACK])
    names = os.listdir(wh)
    for wheel in ("mpy_cross-", "pytest-", "pyyaml-", "jsonschema-"):
        if not any(n.lower().startswith(wheel) for n in names):
            raise SystemExit("FAILED: the wheelhouse has no %s wheel: %s" % (wheel.rstrip("-"), names))
    return wh


def clean_venv(tmp: str, wh: str) -> str:
    venv = os.path.join(tmp, "venv")
    run([sys.executable, "-m", "venv", venv])
    run([os.path.join(venv, "bin", "pip"), "install", "--no-index", "--find-links", wh, "nodescale-sdk[test,pack]"])
    where = run([os.path.join(venv, "bin", "python"), "-I", "-c",
                 "import nodescale_sdk.cli as c; print(c.firmware_python())"]).stdout.strip()
    if not where.startswith(venv):
        raise SystemExit("FAILED: the SDK's bundle tool is %s, not the installed copy" % where)
    installed = json.loads(run([os.path.join(venv, "bin", "python"), "-I", "-c", INSTALLED]).stdout)
    if installed != EXPECTED:
        raise SystemExit("FAILED: the wheel installs %s, and the SDK is exactly %s" % (installed, EXPECTED))
    step("installed: import %s; commands %s; pytest plugin %s; no other module, command or plugin"
         % (", ".join(installed["modules"]), ", ".join(installed["scripts"]), ", ".join(installed["plugins"])))
    return os.path.join(venv, "bin", "nodescale")


#: What the SDK's wheel puts in an environment, read from the installed distribution itself:
#: its top-level modules, its commands and its pytest plugins, and any command in bin/ that
#: no installed distribution declares. Spelled as an exact list, so the wheel carries nothing
#: under a former name (no module, command or entry point beside these).
EXPECTED = {"modules": ["nodescale_sdk"], "scripts": ["nodescale"], "plugins": ["nodescale"], "stray": []}
INSTALLED = """
import json, os, sys
from importlib import metadata
sdk = metadata.distribution("nodescale-sdk")
# RECORD lists the wheel's scripts as ../../../bin/<name>; they are the "scripts" and "stray" below.
tops = sorted({f.parts[0] for f in sdk.files or () if f.parts[0] != ".." and not f.parts[0].endswith(".dist-info")})
eps = [(e.group, e.name) for e in sdk.entry_points]
declared = {e.name for d in metadata.distributions() for e in d.entry_points if e.group == "console_scripts"}
bin_dir = os.path.dirname(sys.executable)
shell = ("python", "pip", "activate", "Activate", "deactivate")
stray = sorted(n for n in os.listdir(bin_dir) if n not in declared and not n.startswith(shell))
print(json.dumps({"modules": tops, "scripts": sorted(n for g, n in eps if g == "console_scripts"),
                  "plugins": sorted(n for g, n in eps if g == "pytest11"), "stray": stray}))
"""


def make_app(work: str, nodescale: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")}
    run([nodescale, "app", "new", "climate"], cwd=work, env=env)
    app = os.path.join(work, "climate")
    decl_path = os.path.join(app, "sets", "climate.json")
    with open(decl_path) as f:
        decl = json.load(f)
    decl["props"]["3"] = NEW_PROP
    with open(decl_path, "w") as f:
        json.dump(decl, f, indent=2)
    spec_path = os.path.join(app, "spec.json")
    with open(spec_path) as f:
        spec = json.load(f)
    spec["sets"]["climate"]["props"]["3"] = NEW_HINT
    with open(spec_path, "w") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
    main = os.path.join(app, "main.py")
    with open(main) as f:
        src = f.read()
    line = "        dm.set(climate, climate.SAMPLES, dm.get(climate, climate.SAMPLES) + 1)\n"
    assert line in src, "the template's main.py changed; update this script"
    src = src.replace(line, line + "        dm.set(climate, climate.AIR_TEMP, 21.5)\n")
    with open(main, "w") as f:
        f.write(src)
    tested = run([nodescale, "app", "test", "climate", "-q"], cwd=work, env=env)
    print("   " + tested.stdout.strip().splitlines()[-1])
    checked = run([nodescale, "app", "check", "climate"], cwd=work, env=env)
    print("   " + checked.stdout.strip())
    run([nodescale, "app", "build", "climate"], cwd=work, env=env)
    return os.path.join(work, "climate-0.1.0.fpk")


def same_as_tree(work: str, fpk: str, tmp: str) -> None:
    out = os.path.join(tmp, "tree-build")
    os.makedirs(out)
    run(["uv", "run", "--no-project", "--with-requirements", os.path.join(PYDIR, "tools", "requirements.txt"),
         "python", os.path.join(PYDIR, "tools", "bundle.py"), "build", "climate", "--apps", work, "--out", out])
    with open(fpk, "rb") as a, open(os.path.join(out, "climate-0.1.0.fpk"), "rb") as b:
        if a.read() != b.read():
            raise SystemExit("FAILED: the wheel and the tree build the application differently")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


#: The gateway's one user, an owner, in a users file this script writes: login is on, as on a
#: gateway, so ``nodescale app deploy`` logs in for real.
OWNER, PASSWORD = "owner", "acceptance-%s" % uuid.uuid4().hex
SESSION: dict[str, str] = {}


def call(base: str, method: str, path: str, body: bytes | None = None, ctype: str = "application/json"):
    headers = {"Content-Type": ctype} if body is not None else {}
    if "cookie" in SESSION:
        headers["Cookie"] = SESSION["cookie"]
    req = urllib.request.Request(base + path, data=body, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        for header in r.headers.get_all("Set-Cookie") or []:
            if header.startswith("session="):
                SESSION["cookie"] = header.split(";", 1)[0]
        return r.status, json.loads(r.read() or b"null")


def users_file(tmp: str, gateway: str) -> str:
    """A users file holding OWNER, hashed by the gateway's own environment."""
    path = os.path.join(tmp, "users.json")
    hashed = run(["uv", "run", "python", "-c",
                  "import sys; from passlib.hash import argon2; print(argon2.hash(sys.argv[1]))", PASSWORD],
                 cwd=gateway).stdout.strip()
    with open(path, "w") as f:
        json.dump({OWNER: {"hash": hashed, "role": "owner", "is_admin": True}}, f)
    return path


def deploy(nodescale: str, base: str, fpk: str, user: str, password: str) -> None:
    """``nodescale app deploy``, from the clean environment, as an owner."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")}
    env["NODESCALE_PASSWORD"] = password
    done = run([nodescale, "app", "deploy", fpk, "--gateway", base, "--user", user], env=env)
    for line in done.stdout.strip().splitlines():
        print("   " + line)


def cycle(base: str, n: int) -> None:
    for _ in range(n):
        call(base, "POST", "/api/v1/dev/advertise", b"")
        time.sleep(0.5)
        call(base, "POST", "/api/v1/dev/poll", b"")
        time.sleep(0.5)


def wait_for(base: str, alive=None, seconds: float = 120) -> None:
    """Until the gateway answers /api/health; *alive* says whether it is still worth waiting."""
    deadline = time.time() + seconds
    while True:
        try:
            if call(base, "GET", "/api/health")[0] == 200:
                return
        except OSError:
            pass
        if time.time() > deadline or (alive is not None and not alive()):
            raise SystemExit("FAILED: the gateway at %s did not start" % base)
        time.sleep(0.5)


def exercise(base: str, fpk: str, nodescale: str, user: str, password: str, toggle: bool) -> None:
    """Sign in, see the learned_app fleet, deploy, and read what the console reads, all signed in."""
    call(base, "POST", "/api/v1/auth/login", json.dumps({"username": user, "password": password}).encode())
    if toggle:
        call(base, "POST", "/api/v1/dev/mocknet/toggle", json.dumps({"enabled": True}).encode())
    # The reading appears only on the learned_app fleet, whose tst_node-1 runs climate 0.1.0: a
    # gateway that booted another scenario must fail here, not pass by luck later. A node
    # registers a moment after it hears an advertisement, so this waits for it, as a person would.
    deadline = time.time() + 60
    while True:
        cycle(base, 1)
        try:
            call(base, "GET", "/api/v1/nodes/%s" % NODE)
            break
        except urllib.error.HTTPError as e:
            if e.code != 404 or time.time() > deadline:
                raise SystemExit("FAILED: %s is not listed (HTTP %d): the gateway did not boot the learned_app "
                                 "scenario" % (NODE, e.code)) from None
    cycle(base, 3)
    print("   %s is listed: the learned_app fleet" % NODE)
    deploy(nodescale, base, fpk, user, password)
    cycle(base, 2)
    _, schema = call(base, "GET", "/api/v1/nodes/%s/advanced/schema" % NODE)
    climate = schema["data"]["featureSets"].get("climate")
    if climate is None:
        raise SystemExit("FAILED: the gateway shows no climate set: %s" % sorted(schema["data"]["featureSets"]))
    props = {p["name"]: p for p in climate["properties"]}
    hints = (props.get("air_temp") or {}).get("hints") or {}
    if (hints.get("label"), hints.get("unit")) != ("Air temperature", "°C"):
        raise SystemExit("FAILED: air_temp is %r" % props.get("air_temp"))
    if climate["origin"]["kind"] != "learned" or climate["origin"]["app"] != "climate":
        raise SystemExit("FAILED: the set's origin is %r" % climate["origin"])
    _, values = call(base, "GET", "/api/v1/nodes/%s/advanced/values" % NODE)
    reported = values["data"]["values"]["climate"]["air_temp"]["reported"]
    if not isinstance(reported, (int, float)):
        raise SystemExit("FAILED: air_temp reports %r" % reported)
    print("   climate.air_temp: %r %s, labelled %r" % (reported, hints["unit"], hints["label"]))


def on_the_gateway(fpk: str, tmp: str, gateway: str, nodescale: str) -> None:
    port = free_port()
    library = os.path.join(tmp, "library")
    os.makedirs(library)
    # The runner reads its port, scenario and database from DEMO_* (so it can run beside another
    # product's server); the entry point reads the plain settings. Both are given.
    env = dict(os.environ, API_HOST="127.0.0.1", DEMO_API_PORT=str(port), DEMO_MOCKNET_SCENARIO="learned_app",
               DEMO_MOCKNET_CONTROL_PORT="0", DEMO_DB_URL="sqlite://", API_PORT=str(port),
               DEV_MOCKNET_DEFAULT_SCENARIO="learned_app", DEV_MOCKNET_CONTROL_PORT="0", DB_URL="sqlite://",
               GATEWAY_PRODUCT="demo", FIRMWARE_TFTP_ROOT=library,
               MESH_COAP_PORT="0", MESH_UDP_PORT="0", DEV_ENABLE_DEV_ENDPOINTS="true",
               DEV_DISABLE_AUTH="false", AUTH_USERS_FILE=users_file(tmp, gateway),
               DEV_USE_MOCK_FIRMWARE="true", MESH_AUTO_START_LOOPS="false")
    log = open(os.path.join(tmp, "gateway.log"), "w")
    server = subprocess.Popen(gateway_command(gateway), cwd=gateway, env=env,
                              stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    base = "http://127.0.0.1:%d" % port
    try:
        try:
            wait_for(base, alive=lambda: server.poll() is None, seconds=90)
        except SystemExit:
            raise SystemExit("FAILED: the gateway did not start; see %s" % log.name) from None
        exercise(base, fpk, nodescale, OWNER, PASSWORD, toggle=True)
    finally:
        os.killpg(server.pid, signal.SIGTERM)
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(server.pid, signal.SIGKILL)
        log.close()


def inside(args: argparse.Namespace) -> int:
    """The flow in a clean container: the wheelhouse is all it has, and the gateway is another container.

    container_acceptance.py starts both. The bundle is copied to --out, where the host checks the
    tree builds the same bytes.
    """
    tmp = tempfile.mkdtemp(prefix="nodescale-sdk-acceptance-")
    password = os.environ.get(args.password_env)
    if not password:
        raise SystemExit("FAILED: %s is not set" % args.password_env)
    step("a clean virtual environment, installed from the wheelhouse alone")
    nodescale = clean_venv(tmp, args.wheelhouse)
    work = os.path.join(tmp, "work")
    os.makedirs(work)
    step("nodescale app new climate; add air_temp; app test, app check and app build climate")
    fpk = make_app(work, nodescale)
    shutil.copy(fpk, args.out)
    shutil.copytree(os.path.join(work, "climate"), os.path.join(args.out, "apps", "climate"))
    wait_for(args.inside)
    code = os.environ.get("NODESCALE_SETUP_CODE")
    if code:
        step("claim the gateway as %s with a setup code from gw-setup-code new" % args.user)
        body = {"code": code, "username": args.user, "password": password}
        call(args.inside, "POST", "/api/v1/setup/claim", json.dumps(body).encode())
        try:
            call(args.inside, "POST", "/api/v1/setup/claim", json.dumps(body).encode())
        except urllib.error.HTTPError as e:
            print("   the same code again: HTTP %d" % e.code)
        else:
            raise SystemExit("FAILED: the setup code claimed the gateway twice")
    step("the public gateway image at %s: signed in as %s, nodescale app deploy, read what the console reads"
         % (args.inside, args.user))
    exercise(args.inside, fpk, nodescale, args.user, password, toggle=False)
    print("PASS (inside)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wheelhouse", help="a folder holding the wheels of mpy-cross, pytest, PyYAML and jsonschema (no download)")
    ap.add_argument("--keep", action="store_true", help="keep the working folder and print it")
    ap.add_argument("--gateway", help="the gateway-server folder holding %s or the entry point (default: searched "
                    "upward, else this repository's own)" % RUNNER)
    ap.add_argument("--inside", metavar="URL", help=argparse.SUPPRESS)  # container_acceptance.py's mode
    ap.add_argument("--user", default=OWNER, help=argparse.SUPPRESS)
    ap.add_argument("--password-env", default="NODESCALE_PASSWORD", help=argparse.SUPPRESS)
    ap.add_argument("--out", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.inside:
        return inside(args)
    gateway = args.gateway or find_gateway(REPO) or os.path.join(REPO, "gateway", "gateway-server")
    if gateway_command(gateway) is None:
        raise SystemExit("FAILED: %s holds neither %s nor the entry point; pass --gateway" % (gateway, RUNNER))
    tmp = tempfile.mkdtemp(prefix="nodescale-sdk-acceptance-")
    try:
        step("wheelhouse: the nodescale-sdk wheel, mpy-cross, pytest and the pack extra")
        wh = wheelhouse(tmp, args.wheelhouse)
        step("a clean virtual environment, installed from the wheelhouse alone")
        nodescale = clean_venv(tmp, wh)
        step("nodescale pack check on the demo pack")
        run([nodescale, "pack", "check", DEMO_PACK])
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        step("nodescale app new climate; add air_temp; app test, app check and app build climate")
        fpk = make_app(work, nodescale)
        step("the tree builds the same bytes")
        same_as_tree(work, fpk, tmp)
        step("nodescale app deploy to the mock gateway, as its owner; read what the console reads")
        on_the_gateway(fpk, tmp, gateway, nodescale)
        print("PASS")
        return 0
    finally:
        if args.keep:
            print("kept", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
