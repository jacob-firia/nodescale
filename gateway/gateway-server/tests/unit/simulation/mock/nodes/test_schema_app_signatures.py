# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A secure mock node installs a bundle only when its site key signed it, as a secure build does.

The gateway writes the signed form beside each upload (``<app>-<version>.sfpk``);
the node fetches that first and the plain ``.fpk`` when there is none. A secure
node refuses an unsigned bundle, one signed by another key, and every bundle
while it has no site key, each with the ``app.err`` its firmware reports; a dev
node installs any of them.
"""

from __future__ import annotations

from functools import partial

import pytest

from src.core import signing
from src.core.firmware.constants import AppError, AppState
from src.core.firmware.rules.bundle_rules import sign_bundle
from src.simulation.mock.core import secure_node
from src.simulation.mock.nodes.schema_app import SchemaAppNode
from src.testing.bundles import make_bundle

pytestmark = pytest.mark.unit

APP = "envsensor@0.3.0"


def _library(tmp_path, *, signed_by=None, plain=True):
    blob = make_bundle("envsensor", "0.3.0")
    if plain:
        (tmp_path / "envsensor-0.3.0.fpk").write_bytes(blob)
    if signed_by is not None:
        (tmp_path / "envsensor-0.3.0.sfpk").write_bytes(sign_bundle(blob, partial(signing.sign_digest, signed_by)))
    return tmp_path


def _node(library, *, secure, key=None) -> SchemaAppNode:
    node = SchemaAppNode("tst_node-1", app=APP, library=str(library))
    if secure:
        secure_node.make_secure(node)
    if key is not None:
        secure_node.give_site_key(node, signing.public_point(key))
    node._install()
    return node


def _app(node: SchemaAppNode) -> dict:
    return node._generate_feature_data()["app"]


def test_a_secure_node_installs_what_its_site_key_signed(tmp_path) -> None:
    key = signing.generate_private_key()
    app = _app(_node(_library(tmp_path, signed_by=key), secure=True, key=key))
    assert app["sta"] == AppState.ACTIVE
    assert app["cur"] == APP


@pytest.mark.parametrize(
    ("signed_by", "node_key", "err"),
    [
        (None, "site", AppError.UNSIGNED),  # the gateway does not sign: only the plain form
        ("other", "site", AppError.BAD_SIGNATURE),  # signed, by another gateway's key
        ("site", None, AppError.NO_SITE_KEY),  # never given a key: installs nothing
    ],
)
def test_a_secure_node_refuses_with_the_named_error(tmp_path, signed_by, node_key, err) -> None:
    keys = {"site": signing.generate_private_key(), "other": signing.generate_private_key()}
    library = _library(tmp_path, signed_by=keys.get(signed_by))
    app = _app(_node(library, secure=True, key=keys.get(node_key)))
    assert app["sta"] == AppState.FAILED
    assert app["err"] == err
    assert app["set"] == APP
    assert app["cur"] == ""


def test_a_dev_node_installs_signed_and_unsigned_alike(tmp_path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert _app(_node(_library(tmp_path / "a"), secure=False))["sta"] == AppState.ACTIVE
    other = signing.generate_private_key()
    app = _app(_node(_library(tmp_path / "b", signed_by=other, plain=False), secure=False))
    assert app["sta"] == AppState.ACTIVE


def test_the_signed_form_is_fetched_first(tmp_path) -> None:
    """With both forms in the library, the node reads the signed one: a secure node installs it."""
    key = signing.generate_private_key()
    node = _node(_library(tmp_path, signed_by=key, plain=True), secure=True, key=key)
    assert _app(node)["sta"] == AppState.ACTIVE


def test_a_site_key_must_be_a_point() -> None:
    node = SchemaAppNode("tst_node-1", app=APP)
    with pytest.raises(ValueError, match="64 bytes"):
        secure_node.give_site_key(node, b"\x00" * 32)
