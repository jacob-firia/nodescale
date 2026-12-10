# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The ``nodescale app`` commands, run from the tree.

    uv run --no-project --with pytest==8.4.2 --with-requirements firmware/python/tools/requirements.txt \\
      python -m pytest -q firmware/python/sdk/tests

The wheel carries the same bundle tool; clean_venv_acceptance.py builds the wheel, installs it
in a clean environment and checks it builds the same bytes as the tree.
"""

import ast
import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SDK, "src"))
sys.path.insert(0, os.path.join(SDK, "..", "tools"))

import set_v1  # noqa: E402
from nodescale_sdk import API_VERSION, cli  # noqa: E402


def _schema(body):
    for node in ast.parse(body).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SCHEMA" for t in node.targets):
            return node.value.value
    raise AssertionError("no SCHEMA")


def test_new_writes_an_application_named_throughout(tmp_path):
    assert cli.main(["app", "new", "climate", "--dir", str(tmp_path)]) == 0
    app = tmp_path / "climate"
    assert sorted(p.relative_to(app).as_posix() for p in app.rglob("*") if p.is_file()) == [
        "app.json", "main.py", "sets/climate.json", "spec.json", "tests/test_main.py"]
    meta = json.loads((app / "app.json").read_text())
    assert meta == {"name": "climate", "version": "0.1.0", "api": API_VERSION, "networks": ["wisun", "thread"]}
    assert "from nodescale_features import climate" in (app / "main.py").read_text()
    assert "climate" in json.loads((app / "spec.json").read_text())["sets"]
    set_v1.from_json("climate", (app / "sets" / "climate.json").read_text())


def test_new_leaves_out_the_installations_bytecode(tmp_path, monkeypatch):
    template = tmp_path / "template"
    shutil.copytree(cli.TEMPLATE, template)
    (template / "tests" / "__pycache__").mkdir()
    (template / "tests" / "__pycache__" / "test_main.cpython-311.pyc").write_bytes(b"\xa7\r\r\n")
    monkeypatch.setattr(cli, "TEMPLATE", str(template))
    assert cli.main(["app", "new", "climate", "--dir", str(tmp_path)]) == 0
    assert not (tmp_path / "climate" / "tests" / "__pycache__").exists()


@pytest.mark.parametrize("name", ["Climate", "9lives", "a_name_longer_than_15", "my-app"])
def test_new_refuses_a_name_no_set_can_take(tmp_path, name, capsys):
    assert cli.main(["app", "new", name, "--dir", str(tmp_path)]) == 1
    assert "lowercase letter" in capsys.readouterr().err


@pytest.mark.parametrize("name, pack", [("envsns", "demo"), ("app", "core"), ("node", "core")])
def test_new_refuses_a_committed_sets_name(tmp_path, name, pack, capsys):
    assert cli.main(["app", "new", name, "--dir", str(tmp_path)]) == 1
    assert "the %s pack's feature set" % pack in capsys.readouterr().err


def test_new_leaves_an_existing_directory_alone(tmp_path, capsys):
    (tmp_path / "climate").mkdir()
    assert cli.main(["app", "new", "climate", "--dir", str(tmp_path)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_build_makes_the_bundle_beside_the_application(tmp_path):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    assert cli.main(["app", "build", str(tmp_path / "climate"), "--source"]) == 0
    header, files = cli.bundle_tool().read((tmp_path / "climate-0.1.0.fpk").read_bytes())
    assert header["pack"] == "climate"
    decl = json.loads((tmp_path / "climate" / "sets" / "climate.json").read_text())
    assert _schema(files["lib/nodescale_features/climate.py"]) == set_v1.schema_blob("climate", decl)
    assert "spec.cbor" in files and "sets/climate.json" not in files
    assert not any(name.startswith("tests/") for name in files)


def test_build_compiles_the_template_to_bytecode(tmp_path):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    assert cli.main(["app", "build", str(tmp_path / "climate")]) == 0
    header, files = cli.bundle_tool().read((tmp_path / "climate-0.1.0.fpk").read_bytes())
    assert {"app_main.mpy", "lib/nodescale_features/climate.mpy"} <= set(files)
    assert header["mpy"] == 6


def test_build_refuses_to_write_into_the_application(tmp_path, capsys):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    assert cli.main(["app", "build", str(tmp_path / "climate"), "--out", str(tmp_path / "climate" / "dist")]) == 1
    assert "part of its next bundle" in capsys.readouterr().err


def test_build_reports_the_bundle_tools_refusal(tmp_path, capsys):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    decl = tmp_path / "climate" / "sets" / "climate.json"
    decl.write_text(decl.read_text().replace('"key": 80', '"key": 6'))
    assert cli.main(["app", "build", str(tmp_path / "climate")]) == 1
    assert "sets/climate.json" in capsys.readouterr().err


def test_build_names_the_line_that_does_not_compile(tmp_path, capsys):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    (tmp_path / "climate" / "main.py").write_text("def broken(:\n    pass\n")
    assert cli.main(["app", "build", str(tmp_path / "climate")]) == 1
    err = capsys.readouterr().err
    assert 'main.py does not compile: File "main.py", line 1' in err
    assert "SyntaxError" in err and "Traceback" not in err


def test_build_needs_an_application_directory(tmp_path, capsys):
    assert cli.main(["app", "build", str(tmp_path)]) == 1
    assert "has no app.json" in capsys.readouterr().err


def test_show_lists_a_bundle(tmp_path, capsys):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    cli.main(["app", "build", str(tmp_path / "climate"), "--source"])
    capsys.readouterr()
    assert cli.main(["app", "show", str(tmp_path / "climate-0.1.0.fpk")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("climate 0.1.0: pack climate, api %d" % API_VERSION)
    assert "lib/nodescale_features/climate.py" in out


def test_build_gives_the_reference_application_the_golden_vectors_spec(tmp_path):
    """The SDK reads the spec vector too: its build of envsensor carries envsns.spec.cbor's bytes."""
    pydir = os.path.normpath(os.path.join(SDK, ".."))
    vectors = os.path.normpath(os.path.join(pydir, "..", "..", "shared", "spec", "vectors"))
    shutil.copytree(os.path.join(pydir, "..", "..", "packs", "demo", "apps", "envsensor"), tmp_path / "envsensor",
                    ignore=shutil.ignore_patterns("__pycache__"))
    with open(os.path.join(vectors, "envsns.spec.json")) as f:
        assert json.loads((tmp_path / "envsensor" / "spec.json").read_text()) == json.load(f)
    assert cli.main(["app", "build", str(tmp_path / "envsensor"), "--source"]) == 0
    (fpk,) = tmp_path.glob("envsensor-*.fpk")
    _, files = cli.bundle_tool().read(fpk.read_bytes())
    with open(os.path.join(vectors, "envsns.spec.cbor"), "rb") as f:
        assert files["spec.cbor"] == f.read()


def test_test_runs_the_templates_tests_on_the_fakes(tmp_path):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    assert cli.main(["app", "test", str(tmp_path / "climate"), "-q"]) == 0


def test_test_reports_a_failing_test(tmp_path):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    (tmp_path / "climate" / "tests" / "test_wrong.py").write_text(
        "def test_wrong(node):\n    node.start()\n    assert node.read('climate', 'samples') == 99\n")
    assert cli.main(["app", "test", str(tmp_path / "climate"), "-q"]) == 1


def test_test_passes_pytest_its_arguments(tmp_path, capsys):
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    assert cli.main(["app", "test", str(tmp_path / "climate"), "-q", "-k", "no_such_test"]) == 5


def test_test_needs_an_application_with_tests(tmp_path, capsys):
    assert cli.main(["app", "test", str(tmp_path)]) == 2
    assert "has no app.json" in capsys.readouterr().err
    cli.main(["app", "new", "climate", "--dir", str(tmp_path)])
    shutil.rmtree(tmp_path / "climate" / "tests")
    assert cli.main(["app", "test", str(tmp_path / "climate")]) == 2
    assert "has no tests/" in capsys.readouterr().err
