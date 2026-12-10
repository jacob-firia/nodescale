#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The SDK's release dry run: from the built packages alone, in a clean container, against the public image.

    python3 firmware/python/sdk/tests/container_acceptance.py [--image IMAGE] [--python IMAGE] [--keep]

What a stranger does with a release, with nothing from this repository on their machine but the
SDK's packages and the gateway image:

1. ``uv build`` makes the SDK's sdist, then its wheel from that sdist, as a release does. A
   container of --python (with network) downloads PyPI's mpy-cross, pytest, PyYAML and jsonschema
   wheels for its own platform; with the SDK's wheel they make the wheelhouse.
2. A container of the public gateway image (--image, default ``localhost/gateway-server:<VERSION>``,
   built by ``deploy/build-images.sh``) starts on a network with no way out, its data on a fresh
   volume, its mock fleet on the ``learned_app`` scenario, login on (``DEV_DISABLE_AUTH`` unset).
3. A clean --python container on the same network, with only the wheelhouse and
   ``clean_venv_acceptance.py``, installs ``nodescale-sdk[test]`` from the wheelhouse alone; runs
   ``nodescale app new / test / check / build`` on ``climate`` with a new ``air_temp`` property;
   claims the gateway as owner with a setup code from ``gw-setup-code new`` in the gateway
   container, as a person would; and runs ``nodescale app deploy`` with the password in an environment variable.
   Signed in, it sees node-tst_node-1 before the upload, and the new property's reading,
   label and unit after.
4. This machine's tree builds the same application to the same bytes.

A gateway whose command prints no setup code cannot be claimed, so the run fails there with the
end of the gateway's log; so does a gateway whose log holds the code, since a logged code claims
the gateway for whoever reads the log.

Needs docker and uv. Nothing is published. Every container, network and volume it makes is
labelled ``nodescale-test=1`` and removed at the end (with --keep, the working folder stays).
Exits 0 on success.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import clean_venv_acceptance as acc  # noqa: E402

FRAMEWORK_DIR = os.path.normpath(os.path.join(acc.PYDIR, "..", ".."))
PYTHON_IMAGE = "python:3.12.8-slim-bookworm"
LABEL = "nodescale-test=1"
#: Run in the gateway container: exits 0 once it answers /api/health.
HEALTH = "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=2)"


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit("FAILED: docker %s\n%s%s" % (" ".join(args), r.stdout, r.stderr))
    return r


def packages(tmp: str) -> tuple[str, str]:
    """(sdist, wheel): the SDK as a release builds it, the wheel made from the sdist."""
    dist = os.path.join(tmp, "dist")
    acc.run(["uv", "build", "--quiet", acc.SDK, "-o", dist])
    sdists = [n for n in os.listdir(dist) if n.endswith(".tar.gz")]
    wheels = [n for n in os.listdir(dist) if n.endswith(".whl")]
    if len(sdists) != 1 or len(wheels) != 1:
        raise SystemExit("FAILED: uv build made %s" % sorted(os.listdir(dist)))
    return os.path.join(dist, sdists[0]), os.path.join(dist, wheels[0])


def wheelhouse(tmp: str, wheel: str, python: str) -> str:
    wh = os.path.join(tmp, "wheels")
    os.makedirs(wh)
    shutil.copy(wheel, wh)
    docker("run", "--rm", "--label", LABEL, "--user", "%d:%d" % (os.getuid(), os.getgid()), "-e", "HOME=/tmp",
           "-v", "%s:/wh" % wh, python, "python", "-m", "pip", "download", "--quiet", "--only-binary=:all:",
           "-d", "/wh", acc.MPY_CROSS, acc.PYTEST, *acc.PACK)
    return wh


def serving(container: str, seconds: float = 120) -> None:
    """Return once the gateway answers /api/health; fail if it stops or never does."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if docker("exec", container, "python", "-c", HEALTH, check=False).returncode == 0:
            return
        if docker("inspect", "-f", "{{.State.Running}}", container, check=False).stdout.strip() != "true":
            log = docker("logs", container, check=False)
            raise SystemExit("FAILED: the gateway container stopped:\n%s" % (log.stdout + log.stderr)[-4000:])
        time.sleep(1)
    raise SystemExit("FAILED: the gateway did not start in %ds" % seconds)


def setup_code(container: str) -> str | None:
    """A new setup code, from ``gw-setup-code new`` in the gateway container, or None."""
    return docker("exec", container, "gw-setup-code", "new", check=False).stdout.strip() or None


def main() -> int:
    with open(os.path.join(FRAMEWORK_DIR, "VERSION")) as f:
        version = f.read().strip()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", default="localhost/gateway-server:%s" % version, help="the public gateway image")
    ap.add_argument("--python", default=PYTHON_IMAGE, help="the clean container's image (default %(default)s)")
    ap.add_argument("--keep", action="store_true", help="keep the working folder and print it")
    args = ap.parse_args()
    run_id = uuid.uuid4().hex[:8]
    net, vol, gw = "nodescale-acc-%s" % run_id, "nodescale-acc-%s" % run_id, "nodescale-acc-gw-%s" % run_id
    tmp = tempfile.mkdtemp(prefix="nodescale-sdk-release-")
    made: list[tuple[str, str]] = []
    try:
        step = acc.step
        step("uv build: the SDK's sdist, and its wheel built from the sdist")
        sdist, wheel = packages(tmp)
        print("   %s, %s" % (os.path.basename(sdist), os.path.basename(wheel)))
        step("wheelhouse: the SDK's wheel, and mpy-cross, pytest and the pack extra for %s" % args.python)
        wh = wheelhouse(tmp, wheel, args.python)
        print("   " + ", ".join(sorted(os.listdir(wh))))
        step("the public gateway image %s, on a network with no way out, login on" % args.image)
        docker("network", "create", "--internal", "--label", LABEL, net)
        made.append(("network", net))
        docker("volume", "create", "--label", LABEL, vol)
        made.append(("volume", vol))
        docker("run", "-d", "--name", gw, "--label", LABEL, "--network", net, "--network-alias", "gateway",
               "-v", "%s:/data" % vol, "-e", "DEV_MOCKNET_DEFAULT_SCENARIO=learned_app",
               "-e", "DEV_ENABLE_DEV_ENDPOINTS=true", "-e", "FIRMWARE_TFTP_ROOT=/data/firmware", args.image)
        made.insert(0, ("container", gw))
        serving(gw)
        code = setup_code(gw)
        password = "release-%s" % uuid.uuid4().hex
        env = ["-e", "NODESCALE_PASSWORD=%s" % password]
        if not code:
            log = docker("logs", "--tail", "40", gw, check=False)
            raise SystemExit("FAILED: gw-setup-code new printed no setup code, so it cannot be claimed; "
                             "the gateway's log ends:\n%s%s" % (log.stdout, log.stderr))
        log = docker("logs", gw, check=False)
        if any(form in log.stdout + log.stderr for form in (code, code.replace("-", ""))):
            raise SystemExit("FAILED: the setup code is in the gateway's log")
        print("   a setup code from gw-setup-code new, and none in the log")
        user = acc.OWNER
        env += ["-e", "NODESCALE_SETUP_CODE=%s" % code]
        out = os.path.join(tmp, "out")
        os.makedirs(out)
        step("a clean %s container: the wheelhouse and the acceptance script, nothing else" % args.python)
        inside = subprocess.run(
            ["docker", "run", "--rm", "--label", LABEL, "--network", net,
             "--user", "%d:%d" % (os.getuid(), os.getgid()), "-e", "HOME=/tmp", *env,
             "-v", "%s:/wh:ro" % wh, "-v", "%s:/acc/clean_venv_acceptance.py:ro" % os.path.join(HERE, "clean_venv_acceptance.py"),
             "-v", "%s:/out" % out, args.python, "python", "-I", "/acc/clean_venv_acceptance.py",
             "--inside", "http://gateway:8000", "--wheelhouse", "/wh", "--out", "/out", "--user", user],
            text=True)
        if inside.returncode != 0:
            log = docker("logs", "--tail", "80", gw, check=False)
            raise SystemExit("FAILED: the clean container's run; the gateway's log ends:\n%s%s"
                             % (log.stdout, log.stderr))
        step("this tree builds the same application to the same bytes")
        acc.same_as_tree(os.path.join(out, "apps"), os.path.join(out, "climate-0.1.0.fpk"), tmp)
        print("PASS")
        return 0
    finally:
        for kind, name in made:
            if kind == "container":
                docker("rm", "-f", "-v", name, check=False)
            else:
                docker(kind, "rm", name, check=False)
        if args.keep:
            print("kept", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
