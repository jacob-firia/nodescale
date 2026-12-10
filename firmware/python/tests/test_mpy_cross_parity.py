# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""PyPI's mpy-cross and the vendored one compile every module to the same bytes.

    uv run --no-project --with pytest==8.4.2 --with-requirements firmware/python/tools/requirements.txt \\
        python -m pytest -q firmware/python/tests/test_mpy_cross_parity.py

bundle.py compiles with PyPI's mpy-cross when it is installed at the pinned
version, so an application can be built without a C toolchain or the platform's
MicroPython. That is only safe while both compilers emit identical bytecode:
these tests compile every module a bundle can carry (the reference app, the
shared libraries, the generated feature-set modules) and a module with native
and viper code with each, and build the reference app's whole bundle both ways.
They skip when either compiler is unavailable (PyPI's not installed at the pin,
or no make and C compiler to build the vendored one).
"""

import glob
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
#: The reference application's pack keeps its apps here.
DEMO_APPS = os.path.join(PYDIR, "..", "..", "packs", "demo", "apps")
TOOLS = os.path.join(PYDIR, "tools")

_spec = importlib.util.spec_from_file_location("bundle", os.path.join(TOOLS, "bundle.py"))
assert _spec is not None and _spec.loader is not None
bundle = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bundle)

NATIVE = '''
import micropython

@micropython.native
def scale(x):
    return x * 3 + 1

@micropython.viper
def add(a: int, b: int) -> int:
    return a + b
'''


@pytest.fixture(scope="module")
def compilers():
    pypi = bundle._pypi_mpy_cross()
    if pypi is None:
        pytest.skip("mpy-cross==%s is not installed for %s" % (bundle.MPY_CROSS_PYPI, sys.executable))
    if not os.path.exists(bundle.MPY_CROSS) and not (shutil.which("make") and shutil.which("cc")):
        pytest.skip("no make and C compiler to build the vendored mpy-cross")
    return pypi, bundle._vendored_mpy_cross()


def _compile(binary, src, name, tmp_path):
    path = tmp_path / os.path.basename(name)
    path.write_text(src)
    out = path.with_suffix(".mpy")
    subprocess.run([binary, "-march=armv7emsp", "-s", name, "-o", str(out), str(path)], check=True)
    return out.read_bytes()


def _modules():
    paths = sorted(
        glob.glob(os.path.join(DEMO_APPS, "envsensor", "*.py"))
        + glob.glob(os.path.join(PYDIR, "lib", "*.py"))
        + glob.glob(os.path.join(PYDIR, "gen", "nodescale_features", "*.py"))
    )
    return [pytest.param(p, id=os.path.relpath(p, os.path.join(PYDIR, "..", ".."))) for p in paths]


@pytest.mark.parametrize("path", _modules())
def test_module_compiles_identically(compilers, path, tmp_path):
    pypi, vendored = compilers
    with open(path) as f:
        src = f.read()
    name = os.path.basename(path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a = _compile(pypi, src, name, tmp_path / "a")
    b = _compile(vendored, src, name, tmp_path / "b")
    assert a == b, "%s compiles differently with PyPI's mpy-cross" % name


def test_native_code_compiles_identically(compilers, tmp_path):
    pypi, vendored = compilers
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a = _compile(pypi, NATIVE, "native_sample.py", tmp_path / "a")
    b = _compile(vendored, NATIVE, "native_sample.py", tmp_path / "b")
    assert a == b


def _bundle_sha(which, out):
    env = dict(os.environ, NODESCALE_MPY_CROSS=which)
    out.mkdir()
    subprocess.run(
        [sys.executable, "-I", os.path.join(TOOLS, "bundle.py"), "build", "envsensor", "--apps", DEMO_APPS,
         "--out", str(out)],
        check=True, env=env, capture_output=True,
    )
    (fpk,) = out.glob("*.fpk")
    return hashlib.sha256(fpk.read_bytes()).hexdigest()


def test_reference_bundle_is_identical(compilers, tmp_path):
    assert _bundle_sha("pypi", tmp_path / "pypi") == _bundle_sha("vendored", tmp_path / "vendored")
