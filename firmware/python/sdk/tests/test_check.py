# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale app check``: a good application passes, and each kind of broken one fails with its reason.

    uv run --no-project --with pytest==8.4.2 --with jsonschema==4.23.0 \\
      --with-requirements firmware/python/tools/requirements.txt python -m pytest -q firmware/python/sdk/tests/test_check.py

Each fixture is the template application with one thing broken. The schema tests also run
every fixture document through the jsonschema package, when it is installed, so the SDK's own
validator and the JSON Schema standard agree on what passes.
"""

import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SDK, "src"))

from nodescale_sdk import API_VERSION, cli  # noqa: E402
from nodescale_sdk import check as checks  # noqa: E402


@pytest.fixture
def app(tmp_path):
    """The template application ``climate`` in tmp_path/apps/climate."""
    apps = tmp_path / "apps"
    apps.mkdir()
    assert cli.main(["app", "new", "climate", "--dir", str(apps)]) == 0
    return apps / "climate"


def _edit(path, change):
    doc = json.loads(path.read_text())
    change(doc)
    path.write_text(json.dumps(doc, indent=2))


def _check(app, *extra):
    return cli.main(["app", "check", str(app), *extra])


def _errors(capsys):
    return [line for line in capsys.readouterr().err.splitlines() if line.startswith("nodescale: ")]


def test_the_template_passes(app, capsys):
    assert _check(app) == 0
    out = capsys.readouterr().out
    assert "climate 0.1.0: ok" in out and "API %d" % API_VERSION in out


def test_the_reference_application_passes(capsys):
    assert _check(os.path.join(SDK, "..", "..", "..", "packs", "demo", "apps", "envsensor")) == 0
    assert "envsensor 0.1.0: ok" in capsys.readouterr().out


def test_a_bad_app_json_names_every_field(app, capsys):
    _edit(app / "app.json", lambda d: d.update(api="eleven", networks=["wisun", "lora"], colour="red"))
    assert _check(app) == 1
    errors = _errors(capsys)
    assert "nodescale: app.json: api: 'eleven' is not integer" in errors
    assert "nodescale: app.json: networks[1]: 'lora' is not one of wisun, thread" in errors
    assert "nodescale: app.json: colour: is not a field the file takes" in errors


def test_an_app_json_missing_its_version(app, capsys):
    _edit(app / "app.json", lambda d: d.pop("version"))
    assert _check(app) == 1
    assert "nodescale: app.json: (top): version is missing" in _errors(capsys)


def test_an_unknown_kind(app, capsys):
    _edit(app / "spec.json", lambda d: d["sets"]["climate"]["props"]["1"].update(kind="gauge"))
    assert _check(app) == 1
    (line,) = _errors(capsys)
    assert line.startswith("nodescale: spec.json: sets.climate.props.1.kind: 'gauge' is not one of ")


def test_an_unknown_property_type(app, capsys):
    _edit(app / "sets" / "climate.json", lambda d: d["props"]["1"].update(type="flaot"))
    assert _check(app) == 1
    (line,) = _errors(capsys)
    assert line.startswith("nodescale: sets/climate.json: props.1.type: 'flaot' is not one of bool, uint8")


def test_a_set_the_codec_refuses(app, capsys):
    _edit(app / "sets" / "climate.json", lambda d: d["props"]["2"].update(name="samples"))
    assert _check(app) == 1
    assert _errors(capsys) == ["nodescale: sets/climate.json: climate.props.2: name 'samples' is also property 1"]


def test_a_board_image_does_not_ride_in_a_bundle(app, capsys):
    """A .bin over bundle_limits.BIN_MAX is refused: a board's firmware image is fetched on its own."""
    (app / "board.bin").write_bytes(os.urandom(9 * 1024))
    assert _check(app) == 1
    (line,) = _errors(capsys)
    assert line.startswith("nodescale: climate: board.bin is 9216 bytes")


def test_code_the_image_slot_cannot_hold(app, capsys):
    """Code whose image, twice over with the staged bundle, passes the slot's pages is refused;
    the same bytes as a data file are not, since data goes to the file system."""
    (app / "table.dat").write_bytes(os.urandom(240 * 1024))
    assert _check(app) == 0
    capsys.readouterr()
    (app / "table.dat").unlink()
    (app / "big.py").write_text("TABLE = %r\n" % ("x" * (240 * 1024)))
    assert _check(app) == 1
    (line,) = _errors(capsys)
    assert line.startswith("nodescale: climate: its image takes ") and "rollback copy" in line


def test_over_the_file_count(app, capsys):
    """One file more than a bundle holds (bundle_limits.MAX_FILES), with the template's six."""
    most = checks.codecs(cli.bundle_tool()).limits.MAX_FILES
    for i in range(most - 5):
        (app / ("data%02d.txt" % i)).write_text("x")
    assert _check(app) == 1
    assert _errors(capsys) == ["nodescale: climate: %d files; a bundle holds %d" % (most + 1, most)]


def test_over_the_core_sets(app, capsys):
    _edit(app / "app.json", lambda d: d.update(core=["s%d" % i for i in range(9)]))
    assert _check(app) == 1
    assert _errors(capsys) == ["nodescale: app.json: core: 9 items; at most 8"]


def test_a_trial_outside_the_node_s_range(app, capsys):
    _edit(app / "app.json", lambda d: d.update(trial=900))
    assert _check(app) == 1
    assert _errors(capsys) == ["nodescale: app.json: trial: 900 is above 600"]


def test_a_compile_error(app, capsys):
    (app / "helpers.py").write_text("def scale(x):\n    return x *\n")
    assert _check(app) == 1
    (line,) = _errors(capsys)
    assert line.startswith('nodescale: climate: helpers.py does not compile: File "helpers.py", line 2')
    assert "SyntaxError" in line


def test_an_api_newer_than_the_core(app, capsys):
    _edit(app / "app.json", lambda d: d.update(api=API_VERSION + 1))
    assert _check(app) == 1
    (line,) = _errors(capsys)
    assert line.startswith("nodescale: app.json: api %d is newer than any core this SDK knows: the newest is API %d"
                           % (API_VERSION + 1, API_VERSION))


def test_a_missing_main_py(app, capsys):
    (app / "main.py").unlink()
    assert _check(app) == 1
    assert "nodescale: climate: has no main.py; the node starts an application from it" in _errors(capsys)


def test_a_reserved_file(app, capsys):
    (app / "bundle.json").write_text("{}")
    assert _check(app) == 1
    assert _errors(capsys) == ["nodescale: bundle.json: is the node's own file; rename the application's"]


def _previous(app, tmp_path, source=False):
    """Build app at its version into tmp_path/out, then bump the version; the old bundle's path."""
    out = tmp_path / "out"
    assert cli.main(["app", "build", str(app), "--out", str(out)] + (["--source"] if source else [])) == 0
    (app / ".nodescale-keys.json").unlink()  # these cases test --previous alone
    _edit(app / "app.json", lambda d: d.update(version="0.2.0"))
    return str(out / "climate-0.1.0.fpk")


@pytest.mark.parametrize("source", [False, True], ids=["bytecode", "source"])
def test_a_renamed_key_against_the_previous_bundle(app, tmp_path, capsys, source):
    old = _previous(app, tmp_path, source)
    _edit(app / "sets" / "climate.json", lambda d: d["props"]["1"].update(name="readings"))
    assert _check(app, "--previous", old) == 1
    assert _errors(capsys) == [
        "nodescale: sets/climate.json: property 1 was 'samples' in climate-0.1.0.fpk 0.1.0, and is 'readings' "
        "now: a key keeps its name; give 'readings' a new key"
    ]


def test_a_retyped_key_against_the_previous_bundle(app, tmp_path, capsys):
    old = _previous(app, tmp_path)
    _edit(app / "sets" / "climate.json", lambda d: d["props"]["1"].update(type="uint64"))
    assert _check(app, "--previous", old) == 1
    assert _errors(capsys) == [
        "nodescale: sets/climate.json: property 1 (samples) was uint32 in climate-0.1.0.fpk 0.1.0, and is "
        "uint64 now: a key keeps its type; give the uint64 reading a new key"
    ]


def test_a_new_key_is_fine(app, tmp_path):
    old = _previous(app, tmp_path)

    def change(d):
        d["props"]["3"] = {"name": "battery", "type": "float", "access": "read"}

    _edit(app / "sets" / "climate.json", change)
    assert _check(app, "--previous", old) == 0


def test_a_changed_set_needs_a_new_version(app, tmp_path, capsys):
    old = _previous(app, tmp_path)
    _edit(app / "app.json", lambda d: d.update(version="0.1.0"))
    _edit(app / "sets" / "climate.json", lambda d: d["props"].update({"3": {"name": "battery", "type": "float",
                                                                            "access": "read"}}))
    assert _check(app, "--previous", old) == 1
    (line,) = _errors(capsys)
    assert line.startswith("nodescale: app.json: version 0.1.0 is the previous bundle's, and its sets changed")


def test_another_application_s_bundle_is_refused_as_previous(app, tmp_path, capsys):
    out = tmp_path / "out"
    envsensor = tmp_path / "apps" / "envsensor"
    shutil.copytree(os.path.join(SDK, "..", "..", "..", "packs", "demo", "apps", "envsensor"), envsensor)
    assert cli.main(["app", "build", str(envsensor), "--out", str(out)]) == 0
    assert not (envsensor / ".nodescale-keys.json").exists()  # no sets of its own, no keys to keep
    capsys.readouterr()
    assert _check(app, "--previous", str(out / "envsensor-0.1.0.fpk")) == 1
    assert _errors(capsys) == ["nodescale: %s: is 'envsensor''s bundle, not 'climate''s" % (out / "envsensor-0.1.0.fpk")]


def test_the_build_history_catches_a_renamed_key_with_no_bundle_at_hand(app, tmp_path, capsys):
    assert cli.main(["app", "build", str(app), "--out", str(tmp_path / "out")]) == 0
    history = json.loads((app / ".nodescale-keys.json").read_text())
    assert history["sets"]["80"]["props"]["1"] == {"name": "samples", "type": "uint32", "since": "0.1.0"}
    _edit(app / "sets" / "climate.json", lambda d: d["props"]["1"].update(name="readings"))
    capsys.readouterr()
    assert _check(app) == 1
    assert _errors(capsys) == [
        "nodescale: sets/climate.json: property 1 was 'samples' in .nodescale-keys.json, and is 'readings' now: "
        "a key keeps its name; give 'readings' a new key"
    ]
    # build refuses it too, so the history never records the rename
    assert cli.main(["app", "build", str(app), "--out", str(tmp_path / "out2")]) == 1
    assert not (tmp_path / "out2" / "climate-0.1.0.fpk").exists()


def test_the_history_keeps_a_key_s_first_name_and_never_enters_the_bundle(app, tmp_path, capsys):
    out = tmp_path / "out"
    assert cli.main(["app", "build", str(app), "--out", str(out)]) == 0
    _edit(app / "app.json", lambda d: d.update(version="0.2.0"))
    _edit(app / "sets" / "climate.json", lambda d: d["props"].update({"3": {"name": "battery", "type": "float",
                                                                            "access": "read"}}))
    assert cli.main(["app", "build", str(app), "--out", str(out)]) == 0
    props = json.loads((app / ".nodescale-keys.json").read_text())["sets"]["80"]["props"]
    assert [(k, p["since"]) for k, p in props.items()] == [("1", "0.1.0"), ("2", "0.1.0"), ("3", "0.2.0")]
    capsys.readouterr()
    assert cli.main(["app", "show", str(out / "climate-0.2.0.fpk")]) == 0
    assert ".nodescale-keys.json" not in capsys.readouterr().out


def test_schema_prints_each_schema(capsys):
    for which in ("app", "set", "spec"):
        assert cli.main(["app", "schema", which]) == 0
        doc = json.loads(capsys.readouterr().out)
        assert doc["$schema"] == checks.DRAFT and doc["type"] == "object"


# ------------------------------------------------------------------ the validator and the standard

GOOD_AND_BAD = {
    "app": [
        {"name": "climate", "version": "0.1.0", "api": 11, "networks": ["wisun"], "pack": None},
        {"name": "climate", "version": "0.1.0", "api": True},
        {"name": "Climate", "version": "0.1.0", "api": 11},
        {"name": "climate", "version": "0.1.0", "api": 11, "networks": ["wisun", "wisun"]},
        {"name": "climate", "version": "0.1.0", "api": 11, "trial": 4},
        {"name": "climate", "version": "x" * 16, "api": 11},
        {"name": "climate", "api": 11, "colour": "red"},
    ],
    "set": [
        {"key": 80, "props": {"1": {"name": "a", "type": "float", "access": "read", "init": "nan"}}},
        {"key": 20, "props": {"1": {"name": "a", "type": "float", "access": "read"}}},
        {"key": 80, "props": {}},
        {"key": 80, "props": {"01": {"name": "a", "type": "float", "access": "read"}}},
        {"key": 80, "props": {"1": {"name": "a", "type": "float"}}},
        {"key": 80, "props": {"1": {"name": "a", "type": "float", "access": "read", "init": True}}},
        {"key": 80, "props": {"1": {"name": "a", "type": "text", "access": "read", "count": 0}}},
        {"key": 80, "props": {"1": {"name": "a", "type": "float", "access": "read"}}, "constants": {"lower": 1}},
    ],
    "spec": [
        {"v": 1, "sets": {"climate": {"label": "x", "props": {"1": {"kind": "measurement", "decimals": 1}}}}},
        {"v": 2, "sets": {}},
        {"v": 1, "sets": {"Climate": {}}},
        {"v": 1, "sets": {"climate": {"props": {"1": {"decimals": 10}}}}},
        {"v": 1, "sets": {"climate": {"alarms": {"bits": {"0": {"label": "hot"}}}}}},
        {"v": 1, "sets": {"climate": {"props": {"1": {"enum": {"1": ""}}}}}},
    ],
}


def _all_schemas():
    return checks.schemas(checks.codecs(cli.bundle_tool()))


@pytest.mark.parametrize("which", sorted(GOOD_AND_BAD))
def test_the_first_document_passes_and_the_rest_fail(which):
    schema = _all_schemas()[which]
    docs = GOOD_AND_BAD[which]
    assert checks.validate(docs[0], schema) == []
    assert [i for i, d in enumerate(docs[1:], 1) if not checks.validate(d, schema)] == []


@pytest.mark.parametrize("which", sorted(GOOD_AND_BAD))
def test_the_validator_agrees_with_the_json_schema_standard(which, app):
    jsonschema = pytest.importorskip("jsonschema")
    schema = _all_schemas()[which]
    jsonschema.Draft202012Validator.check_schema(schema)
    standard = jsonschema.Draft202012Validator(schema)
    docs = list(GOOD_AND_BAD[which])
    template = {"app": "app.json", "set": "sets/climate.json", "spec": "spec.json"}[which]
    docs.append(json.loads((app / template).read_text()))
    for doc in docs:
        assert bool(checks.validate(doc, schema)) == (not standard.is_valid(doc)), doc


def test_the_spec_schema_takes_exactly_the_fields_the_format_does():
    # The format's own reader (shared/spec/spec_v1.py) is the authority on spec.json's fields;
    # a field it gains must reach this JSON Schema too, or `nodescale app check` refuses a valid
    # document (as it did the template's `commission` when the format first took it).
    c = checks.codecs(cli.bundle_tool())
    spec = checks.schemas(c)["spec"]
    a_set = spec["properties"]["sets"]["additionalProperties"]
    hint = a_set["properties"]["props"]["additionalProperties"]
    assert set(spec["properties"]) == set(c.spec_v1._DOC_FIELDS)
    assert set(a_set["properties"]) == set(c.spec_v1._SET_FIELDS)
    assert set(hint["properties"]) == set(c.spec_v1._PROP_FIELDS)
    assert set(a_set["properties"]["alarms"]["properties"]) == set(c.spec_v1._ALARM_FIELDS)
