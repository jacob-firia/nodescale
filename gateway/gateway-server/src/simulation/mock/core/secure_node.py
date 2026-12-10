# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A mock node that answers the mesh as a secure firmware build does.

A secure build (NODESCALE_SECURE_BUILD) answers a ``cmd`` request over the mesh
only when the whole command line is one that ``shared/mesh_commands.py``
classes mesh-read: a status read that changes nothing. Every other line gets
the one reply ``REFUSAL`` and is not run; over USB the node answers
everything. The firmware's filter is generated from the same table, so the
mock and a real secure node refuse exactly the same lines.

A scenario marks a node secure with ``secure: true`` beside its template; the
factory calls ``make_secure``, and ``MockNode.handle_cmd`` asks ``refusal``
before it runs a line.

A secure build also installs only a bundle signed by its site key, the
public key it was given over USB (``site key <hex>``; a scenario gives it as
``site_key``), and refuses every bundle while it holds none
(``firmware/core/ota/bundle_sig.h``). ``bundle_refusal`` says which
``app.err`` a node reports instead of installing a bundle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from src.core import signing
from src.mesh.features_core import APP_ERR_ENUM
from src.mesh.mesh_commands import REFUSAL, allowed

if TYPE_CHECKING:
    from src.simulation.mock.core.base_node import MockNode

__all__ = ["REFUSAL", "bundle_refusal", "give_site_key", "is_secure", "make_secure", "refusal"]


def _app_err(name: str) -> int:
    return next(v.value for v in APP_ERR_ENUM.values if v.name == name)


APP_ERR_UNSIGNED = _app_err("APP_ERR_UNSIGNED")
APP_ERR_BAD_SIGNATURE = _app_err("APP_ERR_BAD_SIGNATURE")
APP_ERR_NO_SITE_KEY = _app_err("APP_ERR_NO_SITE_KEY")


def make_secure(node: MockNode) -> None:
    """Make ``node`` answer the mesh as a secure build."""
    node.secure_build = True


def give_site_key(node: MockNode, point: bytes) -> None:
    """Store ``point`` (X then Y) as the node's site key, as ``site key <hex>`` does over USB."""
    if len(point) != signing.POINT_LEN:
        raise ValueError(f"a site key is {signing.POINT_LEN} bytes (X then Y), not {len(point)}")
    node.site_key = point


def bundle_refusal(node: MockNode, header: Any) -> Optional[int]:
    """The ``app.err`` a secure ``node`` reports instead of installing the bundle whose
    parsed header (``bundle_rules.BundleHeader``) is ``header``; None when it installs it.

    A dev node installs any bundle, signed or not, as a dev build does.
    """
    if not is_secure(node):
        return None
    point = getattr(node, "site_key", None)
    if point is None:
        return APP_ERR_NO_SITE_KEY
    if not header.sig:
        return APP_ERR_UNSIGNED
    if not signing.verify_digest(point, bytes.fromhex(header.sha256), header.signature):
        return APP_ERR_BAD_SIGNATURE
    return None


def is_secure(node: MockNode) -> bool:
    return bool(getattr(node, "secure_build", False))


def refusal(node: MockNode, command: str) -> Optional[str]:
    """The reply a secure ``node`` gives instead of running ``command``; None when it runs it."""
    if not is_secure(node) or allowed(command):
        return None
    return REFUSAL
