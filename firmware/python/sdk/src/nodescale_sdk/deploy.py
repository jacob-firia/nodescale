# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``nodescale app deploy``: put a bundle in a gateway's firmware library, and roll it out.

    nodescale app deploy climate-0.1.0.fpk --gateway https://gateway.local --user admin
    nodescale app deploy climate-0.1.0.fpk --gateway URL --user admin --rollout node-a1b2,node-c3d4
    nodescale app deploy climate-0.1.0.fpk --gateway URL --user ops --rollout node-a1b2 --skip-upload

The gateway's own HTTP API, as its console calls it:

- ``POST /api/v1/auth/login`` with a user name and password. The password comes from the
  environment variable ``--password-env`` names (default ``NODESCALE_PASSWORD``), else from a
  prompt. It is used for this one session and never stored. The session ends with
  ``POST /api/v1/auth/logout`` when the command does.
- ``POST /api/v1/firmware/upload`` (an operator or an owner): the bundle as the multipart field ``file``,
  named ``<app>-<version>.fpk`` as its header says. The gateway checks the bundle and learns its
  sets. ``--overwrite`` replaces a bundle of the same name.
- ``POST /api/v1/firmware/rollouts`` (an operator or an owner), when ``--rollout`` names
  nodes: the ``app`` target ``<app>@<version>`` to those nodes, in one stage, since the nodes
  were chosen by name. ``--skip-upload`` rolls out a bundle that is already in the library;
  ``GET /api/v1/firmware/available`` confirms it is there.

``ROUTES`` lists every route this module calls. A test holds them to the gateway's OpenAPI
snapshot, so a renamed route or field fails there and not on a developer's desk.

Only the standard library. ``--cafile`` trusts a gateway whose certificate a private CA
signed (the gateway's own, for one). Nothing turns certificate checks off.
"""

from __future__ import annotations

import getpass
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from . import __version__

LOGIN = ("POST", "/api/v1/auth/login")
LOGOUT = ("POST", "/api/v1/auth/logout")
UPLOAD = ("POST", "/api/v1/firmware/upload")
AVAILABLE = ("GET", "/api/v1/firmware/available")
ROLLOUTS = ("POST", "/api/v1/firmware/rollouts")
#: Every route the client calls: the request fields it sends (a JSON body or a multipart form),
#: its query parameters, and the fields it reads from the reply's ``data``.
ROUTES = {
    LOGIN: {"body": ("username", "password"), "reads": ("user",)},
    LOGOUT: {},
    UPLOAD: {"form": ("file",), "query": ("overwrite",), "reads": ("version",)},
    AVAILABLE: {"reads": ("firmware",)},
    ROLLOUTS: {"body": ("nodeIds", "firmwareTargets", "stagePercentages"), "reads": ("rolloutId",)},
}
SESSION_COOKIE = "session"
PASSWORD_ENV = "NODESCALE_PASSWORD"
USER_ENV = "NODESCALE_USER"
TIMEOUT_S = 60


@dataclass(frozen=True)
class Reply:
    status: int
    headers: dict[str, list[str]]
    body: bytes

    def json(self) -> Any:
        try:
            return json.loads(self.body or b"null")
        except ValueError:
            return None


#: (method, URL, headers, body) -> Reply. The default is urllib's; a test passes another.
Transport = Callable[[str, str, dict[str, str], "bytes | None"], Reply]


class DeployError(Exception):
    """A refusal, said for the developer: what failed, and the gateway's reason."""


def urllib_transport(cafile: str | None = None) -> Transport:
    context = ssl.create_default_context(cafile=cafile)

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
            return None  # the session cookie and the password go only where they were sent

    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect)

    def send(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Reply:
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with opener.open(req, timeout=TIMEOUT_S) as r:
                return Reply(r.status, _headers(r.headers), r.read())
        except urllib.error.HTTPError as e:
            return Reply(e.code, _headers(e.headers), e.read())
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise DeployError("cannot reach %s: %s" % (url, reason)) from None

    return send


def _headers(message: Any) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name, value in message.items():
        out.setdefault(name.lower(), []).append(value)
    return out


def _reason(reply: Reply) -> str:
    """The gateway's own words: an RFC 9457 problem's detail or title, else the status."""
    doc = reply.json()
    if isinstance(doc, dict):
        for field in ("detail", "title", "message"):
            if isinstance(doc.get(field), str) and doc[field]:
                return doc[field]
        error = doc.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"]
    return "HTTP %d" % reply.status


def _session(reply: Reply) -> str | None:
    for header in reply.headers.get("set-cookie", []):
        name, _, rest = header.partition("=")
        if name.strip() == SESSION_COOKIE:
            return rest.split(";", 1)[0]
    return None


def multipart(field: str, filename: str, data: bytes) -> tuple[str, bytes]:
    """(content type, body) of a form with one file."""
    boundary = "nodescale-%s" % uuid.uuid4().hex
    body = (
        ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n'
         "Content-Type: application/octet-stream\r\n\r\n" % (boundary, field, filename)).encode()
        + data
        + ("\r\n--%s--\r\n" % boundary).encode()
    )
    return "multipart/form-data; boundary=%s" % boundary, body


class Gateway:
    """One logged-in session on one gateway."""

    def __init__(self, base: str, transport: Transport) -> None:
        parts = urllib.parse.urlsplit(base)
        if parts.scheme not in ("https", "http") or not parts.netloc:
            raise DeployError("--gateway %r: give the gateway's address, https://<host>" % base)
        if parts.username or parts.password:
            raise DeployError("--gateway: put the user name in --user, not in the address")
        self.base = base.rstrip("/")
        self._send = transport
        self._session: str | None = None

    def call(self, route: tuple[str, str], body: bytes | None = None, ctype: str | None = None,
             query: dict[str, str] | None = None) -> Reply:
        method, path = route
        url = self.base + path + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"Accept": "application/json", "User-Agent": "nodescale-sdk/%s" % __version__}
        if ctype:
            headers["Content-Type"] = ctype
        if self._session:
            headers["Cookie"] = "%s=%s" % (SESSION_COOKIE, self._session)
        return self._send(method, url, headers, body)

    def login(self, user: str, password: str) -> dict[str, Any]:
        reply = self.call(LOGIN, json.dumps({"username": user, "password": password}).encode(), "application/json")
        if reply.status != 200:
            raise DeployError("login as %s refused: %s" % (user, _reason(reply)))
        session = _session(reply)
        if session is None:
            raise DeployError("the gateway accepted the login but set no session")
        self._session = session
        data = (reply.json() or {}).get("data") or {}
        return data.get("user") or {}

    def logout(self) -> None:
        if self._session is None:
            return
        try:
            self.call(LOGOUT)
        except DeployError:
            pass
        self._session = None

    def upload(self, filename: str, blob: bytes, overwrite: bool) -> dict[str, Any]:
        ctype, body = multipart("file", filename, blob)
        reply = self.call(UPLOAD, body, ctype, {"overwrite": "true" if overwrite else "false"})
        if reply.status == 409:
            raise DeployError("upload refused: %s. Pass --overwrite to replace it, or give the "
                              "application a new version" % _reason(reply))
        if reply.status == 403:
            raise DeployError("upload refused: %s. Uploading needs an operator or an owner" % _reason(reply))
        if reply.status not in (200, 201):
            raise DeployError("upload refused: %s" % _reason(reply))
        return (reply.json() or {}).get("data") or {}

    def in_library(self, version: str) -> bool:
        reply = self.call(AVAILABLE)
        if reply.status != 200:
            raise DeployError("cannot read the firmware library: %s" % _reason(reply))
        items = ((reply.json() or {}).get("data") or {}).get("firmware") or []
        return any(i.get("processor") == "app" and i.get("version") == version for i in items)

    def rollout(self, nodes: Sequence[str], version: str) -> str:
        body = {"nodeIds": list(nodes), "firmwareTargets": {"app": version}, "stagePercentages": [100]}
        reply = self.call(ROLLOUTS, json.dumps(body).encode(), "application/json")
        if reply.status == 403:
            raise DeployError("rollout refused: %s. Starting a rollout needs an operator or an owner" % _reason(reply))
        if reply.status not in (200, 201):
            raise DeployError("rollout refused: %s" % _reason(reply))
        return str(((reply.json() or {}).get("data") or {}).get("rolloutId"))


def deploy(  # noqa: PLR0913 -- the command's options, one by one
    bundle_path: str,
    gateway: str,
    tool: ModuleType,
    *,
    user: str | None = None,
    password_env: str = PASSWORD_ENV,
    nodes: Sequence[str] = (),
    overwrite: bool = False,
    skip_upload: bool = False,
    transport: Transport | None = None,
    cafile: str | None = None,
    out: Any = sys.stdout,
) -> int:
    """Upload *bundle_path* (unless *skip_upload*) and roll it out to *nodes*; raises DeployError."""
    try:
        with open(bundle_path, "rb") as f:
            blob = f.read()
    except OSError as e:
        raise DeployError("%s: %s" % (bundle_path, e.strerror)) from None
    try:
        header, _ = tool.read(blob)
    except ValueError as e:
        raise DeployError("%s is not a bundle: %s" % (bundle_path, e)) from None
    filename = "%s-%s.fpk" % (header["app"], header["version"])
    version = "%s@%s" % (header["app"], header["version"])
    if skip_upload and not nodes:
        raise DeployError("--skip-upload rolls out a bundle already uploaded; name the nodes with --rollout")
    user = user or os.environ.get(USER_ENV)
    if not user:
        raise DeployError("name the gateway user with --user (or %s)" % USER_ENV)
    password = os.environ.get(password_env)
    if password is None:
        if not sys.stdin.isatty():
            raise DeployError("no password: set %s, or run where it can be asked for" % password_env)
        password = getpass.getpass("password for %s on %s: " % (user, gateway))
    gw = Gateway(gateway, transport or urllib_transport(cafile))
    who = gw.login(user, password)
    del password
    try:
        print("logged in to %s as %s (%s)" % (gw.base, user, who.get("role", "unknown role")), file=out)
        if skip_upload:
            if not gw.in_library(version):
                raise DeployError("%s is not in %s's firmware library; an operator or an owner uploads it first" % (version, gw.base))
            print("%s is in the library" % version, file=out)
        else:
            done = gw.upload(filename, blob, overwrite)
            print("uploaded %s: %s, %d B" % (filename, done.get("version", version), len(blob)), file=out)
        if nodes:
            rollout_id = gw.rollout(nodes, version)
            print("rollout %s: %s to %s" % (rollout_id, version, ", ".join(nodes)), file=out)
            print("watch it: GET %s/api/v1/firmware/rollouts/%s, or the console's Firmware page"
                  % (gw.base, rollout_id), file=out)
    finally:
        gw.logout()
    return 0
