# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale app deploy``: its routes against the gateway's OpenAPI snapshot, and its behaviour on a fake gateway.

    uv run --no-project --with pytest==8.4.2 --with-requirements firmware/python/tools/requirements.txt \\
      python -m pytest -q firmware/python/sdk/tests/test_deploy.py

The contract tests read the gateway's committed snapshot (``gateway/gateway-server/tests/
snapshots/demo.openapi.json``, and the roles beside it). Every route the client calls must be
there, with every field it sends and reads. So a change to the gateway's API that would break
the client fails the gateway's own merge. Running the client against a real gateway, as an
owner, an operator and a viewer, is the gateway's integration test
(``tests/integration/features/sdk/test_app_deploy.py``).
"""

import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.dirname(HERE)
FRAMEWORK_DIR = os.path.normpath(os.path.join(SDK, "..", "..", ".."))
sys.path.insert(0, os.path.join(SDK, "src"))

from nodescale_sdk import cli  # noqa: E402
from nodescale_sdk import deploy as deploys  # noqa: E402

SNAPSHOTS = os.path.join(FRAMEWORK_DIR, "gateway", "gateway-server", "tests", "snapshots")


def _snapshot():
    with open(os.path.join(SNAPSHOTS, "demo.openapi.json")) as f:
        return json.load(f)


def _resolve(doc, schema):
    while "$ref" in schema:
        schema = doc["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    return schema


@pytest.mark.parametrize("route", sorted(deploys.ROUTES), ids=lambda r: "%s %s" % r)
def test_every_client_route_is_in_the_gateway_s_snapshot(route):
    doc = _snapshot()
    method, path = route
    assert path in doc["paths"] and method.lower() in doc["paths"][path], "%s %s is not in the snapshot" % route
    op = doc["paths"][path][method.lower()]
    want = deploys.ROUTES[route]
    content = op.get("requestBody", {}).get("content", {})
    if "body" in want:
        body = _resolve(doc, content["application/json"]["schema"])
        assert set(want["body"]) <= set(body["properties"]), sorted(body["properties"])
    if "form" in want:
        form = _resolve(doc, content["multipart/form-data"]["schema"])
        assert set(want["form"]) <= set(form["properties"]), sorted(form["properties"])
    if "query" in want:
        params = {p["name"] for p in op.get("parameters", []) if p["in"] == "query"}
        assert set(want["query"]) <= params, sorted(params)
    if "reads" in want:
        ok = next(r for code, r in op["responses"].items() if code in ("200", "201"))
        envelope = _resolve(doc, ok["content"]["application/json"]["schema"])
        data = _resolve(doc, envelope["properties"]["data"])
        assert set(want["reads"]) <= set(data["properties"]), sorted(data["properties"])


def test_the_roles_the_client_tells_the_developer_are_the_gateway_s():
    with open(os.path.join(SNAPSHOTS, "demo.route-roles.json")) as f:
        roles = {(r["method"], r["path"]): r["role"] for r in json.load(f)}
    assert roles[deploys.LOGIN] == "public"
    assert roles[deploys.UPLOAD] == "operator"
    assert roles[deploys.ROLLOUTS] == "operator"
    assert roles[deploys.AVAILABLE] == "viewer"


# ------------------------------------------------------------------ on a fake gateway


class FakeGateway:
    """Answers like the gateway's routes; records each request."""

    def __init__(self, role="owner", library=()):
        self.role = role
        self.library = list(library)
        self.requests = []
        self.uploads = {}

    def __call__(self, method, url, headers, body):
        path = url.split("://", 1)[1].split("/", 1)[1].split("?")[0]
        self.requests.append((method, "/" + path, dict(headers), body))
        route = (method, "/" + path)
        authed = headers.get("Cookie") == "session=s3cret-session"
        if route == deploys.LOGIN:
            creds = json.loads(body)
            if creds["password"] != "pw":
                return deploys.Reply(401, {}, json.dumps({"title": "Unauthorized", "detail": "Invalid credentials"}).encode())
            return deploys.Reply(200, {"set-cookie": ["session=s3cret-session; HttpOnly; Path=/; SameSite=lax"]},
                                 json.dumps({"data": {"message": "ok", "user": {"role": self.role}}}).encode())
        if not authed:
            return deploys.Reply(401, {}, b'{"detail": "Not authenticated"}')
        if route == deploys.LOGOUT:
            return deploys.Reply(200, {}, b"{}")
        if route == deploys.UPLOAD:
            if self.role == "viewer":
                return deploys.Reply(403, {}, b'{"detail": "Requires role operator"}')
            name = body.split(b'filename="', 1)[1].split(b'"', 1)[0].decode()
            if name in self.uploads and "overwrite=true" not in url:
                return deploys.Reply(409, {}, json.dumps({"detail": "%s already exists" % name}).encode())
            self.uploads[name] = body
            app, version = name[:-4].split("-", 1)
            return deploys.Reply(200, {}, json.dumps({"data": {"version": "%s@%s" % (app, version)}}).encode())
        if route == deploys.AVAILABLE:
            items = [{"processor": "app", "version": v} for v in self.library]
            return deploys.Reply(200, {}, json.dumps({"data": {"firmware": items}}).encode())
        if route == deploys.ROLLOUTS:
            if self.role == "viewer":
                return deploys.Reply(403, {}, b'{"detail": "Requires role operator"}')
            return deploys.Reply(201, {}, json.dumps({"data": {"rolloutId": "r-1"}}).encode())
        return deploys.Reply(404, {}, b"{}")


@pytest.fixture
def bundle(tmp_path):
    apps = tmp_path / "apps"
    apps.mkdir()
    assert cli.main(["app", "new", "climate", "--dir", str(apps)]) == 0
    assert cli.main(["app", "build", str(apps / "climate"), "--out", str(tmp_path)]) == 0
    return str(tmp_path / "climate-0.1.0.fpk")


def _deploy(bundle, gw, monkeypatch, **kw):
    monkeypatch.setenv("NODESCALE_PASSWORD", kw.pop("password", "pw"))
    out = io.StringIO()
    code = deploys.deploy(bundle, "https://gw.example", cli.bundle_tool(), user=kw.pop("user", "admin"),
                          transport=gw, out=out, **kw)
    return code, out.getvalue()


def test_an_owner_uploads_and_rolls_out(bundle, monkeypatch):
    gw = FakeGateway()
    code, out = _deploy(bundle, gw, monkeypatch, nodes=["node-1", "node-2"])
    assert code == 0
    assert [r[:2] for r in gw.requests] == [deploys.LOGIN, deploys.UPLOAD, deploys.ROLLOUTS, deploys.LOGOUT]
    assert "climate-0.1.0.fpk" in gw.uploads
    rollout = json.loads(gw.requests[2][3])
    assert rollout == {"nodeIds": ["node-1", "node-2"], "firmwareTargets": {"app": "climate@0.1.0"},
                       "stagePercentages": [100]}
    assert "rollout r-1: climate@0.1.0 to node-1, node-2" in out


def test_the_password_goes_only_to_the_login_and_never_out(bundle, monkeypatch):
    gw = FakeGateway()
    code, out = _deploy(bundle, gw, monkeypatch, password="pw")
    assert code == 0
    sent = [(m, p, h, b) for m, p, h, b in gw.requests if b and b'"pw"' in b]
    assert [s[:2] for s in sent] == [deploys.LOGIN]
    assert "pw" not in out.replace("upload", "")


def test_the_bundle_is_named_as_its_header_says(bundle, tmp_path, monkeypatch):
    renamed = tmp_path / "my-build.fpk"
    os.rename(bundle, renamed)
    gw = FakeGateway()
    assert _deploy(str(renamed), gw, monkeypatch)[0] == 0
    assert list(gw.uploads) == ["climate-0.1.0.fpk"]


def test_a_bundle_already_there_needs_overwrite(bundle, monkeypatch):
    gw = FakeGateway()
    _deploy(bundle, gw, monkeypatch)
    with pytest.raises(deploys.DeployError, match="already exists. Pass --overwrite"):
        _deploy(bundle, gw, monkeypatch)
    assert gw.requests[-1][:2] == deploys.LOGOUT  # the session still ends
    assert _deploy(bundle, gw, monkeypatch, overwrite=True)[0] == 0


def test_an_operator_uploads_and_rolls_out_what_is_in_the_library(bundle, monkeypatch):
    gw = FakeGateway(role="operator", library=["climate@0.1.0"])
    code, out = _deploy(bundle, gw, monkeypatch, user="ops")
    assert code == 0 and "uploaded climate-0.1.0.fpk" in out
    code, out = _deploy(bundle, gw, monkeypatch, user="ops", nodes=["node-1"], skip_upload=True)
    assert code == 0 and "climate@0.1.0 is in the library" in out
    assert deploys.UPLOAD not in [r[:2] for r in gw.requests[-4:]]


def test_skip_upload_refuses_a_bundle_not_in_the_library(bundle, monkeypatch):
    gw = FakeGateway(role="operator")
    with pytest.raises(deploys.DeployError, match="not in https://gw.example's firmware library"):
        _deploy(bundle, gw, monkeypatch, user="ops", nodes=["node-1"], skip_upload=True)


def test_a_viewer_is_refused_an_upload_and_a_rollout(bundle, monkeypatch):
    gw = FakeGateway(role="viewer", library=["climate@0.1.0"])
    with pytest.raises(deploys.DeployError, match="upload refused: Requires role operator. Uploading needs an operator or an owner"):
        _deploy(bundle, gw, monkeypatch, user="eve")
    with pytest.raises(deploys.DeployError, match="rollout refused: Requires role operator"):
        _deploy(bundle, gw, monkeypatch, user="eve", nodes=["node-1"], skip_upload=True)


def test_a_wrong_password_says_the_gateway_s_reason(bundle, monkeypatch):
    with pytest.raises(deploys.DeployError, match="login as admin refused: Invalid credentials"):
        _deploy(bundle, FakeGateway(), monkeypatch, password="nope")


def test_no_password_and_no_terminal_is_refused(bundle, monkeypatch):
    monkeypatch.delenv("NODESCALE_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    with pytest.raises(deploys.DeployError, match="no password: set NODESCALE_PASSWORD"):
        deploys.deploy(bundle, "https://gw.example", cli.bundle_tool(), user="admin", transport=FakeGateway())


@pytest.mark.parametrize("address", ["gw.example", "ftp://gw.example", "https://admin:pw@gw.example"])
def test_a_bad_gateway_address_is_refused(bundle, monkeypatch, address):
    monkeypatch.setenv("NODESCALE_PASSWORD", "pw")
    with pytest.raises(deploys.DeployError, match="--gateway"):
        deploys.deploy(bundle, address, cli.bundle_tool(), user="admin", transport=FakeGateway())


def test_a_file_that_is_not_a_bundle_is_refused_before_any_login(tmp_path, monkeypatch):
    junk = tmp_path / "x.fpk"
    junk.write_bytes(b"not a bundle")
    gw = FakeGateway()
    with pytest.raises(deploys.DeployError, match="is not a bundle"):
        _deploy(str(junk), gw, monkeypatch)
    assert gw.requests == []


def test_the_command_reports_a_refusal_as_one_line(bundle, monkeypatch, capsys):
    monkeypatch.setenv("NODESCALE_PASSWORD", "pw")
    assert cli.main(["app", "deploy", bundle, "--gateway", "gw.example", "--user", "admin"]) == 1
    assert capsys.readouterr().err.startswith("nodescale: --gateway 'gw.example': give the gateway's address")
