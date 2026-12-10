# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Print the lines to type at a node's USB console so it joins this gateway's site.

    gw-site-join [--socket PATH] [--site-key-file PEM]

A node with secure firmware takes no network credential and no signing key
from the mesh, and carries no default one: an owner types them at its USB
console. This prints those lines:

    thread join <the Thread network's active dataset, as hex>
    site key <the site key's public point, X then Y, as hex>

The dataset is read from the gateway's ``ot-daemon`` (``dataset active -x``)
through its control socket (``OPENTHREAD_CTL_SOCKET``, else ``--socket``), so
run it where that socket is: in the gateway-server container
(``docker exec gateway-server gw-site-join``). The site key's line names the
gateway's own site key, the one that signs every bundle uploaded to it, read
from its key store; ``--site-key-file`` names another (a P-256 PEM, private or
public). This never makes the key: the gateway does, at the first upload or
when an owner reads ``GET /api/v1/firmware/site-key``, so the file always
belongs to the gateway's own user.

The dataset carries the network key, so it is printed to standard output
only: never logged, never written to a file, and never served by a web
route. A network still on the published default key (``OPENTHREAD_DEV_NETWORK_KEY``,
the one nodes built with their defaults carry) is printed with a warning on
standard error, since anyone in radio range can join it.

Exits 0 with the lines printed, 1 when the daemon cannot be read or a key
file cannot be used.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from src.core import signing
from src.infrastructure.config.settings import DEV_THREAD_NETWORK_KEY
from src.mesh.border_router.ot_ctl import DEFAULT_OT_CTL_SOCKET, OtCtlClient, OtCtlError

#: The longest dataset a node's `thread join` takes (COPROC_LINK_DATASET_MAX in the
#: firmware's coproc_link.h; OpenThread's OT_OPERATIONAL_DATASET_MAX_LENGTH).
DATASET_MAX = 254

#: The framework's published dev default Thread network key: the default of
#: ``OPENTHREAD_DEV_NETWORK_KEY``, which a product whose nodes carry another
#: default replaces.
DEFAULT_NETWORK_KEY = bytes.fromhex(DEV_THREAD_NETWORK_KEY)

#: The active dataset's Network Key TLV (Thread's MeshCoP TLV type 5).
_TLV_NETWORK_KEY = 5

#: The key classes a site key file may hold, private or public; the curve is checked apart.
_EC_KEY_CLASSES = (
    ec.EllipticCurvePrivateKey,
    ec.EllipticCurvePublicKey,
)


class SiteJoinError(Exception):
    """Why the lines cannot be printed."""


def dataset_hex(ctl: OtCtlClient) -> str:
    """The daemon's active dataset as hex, as a node's `thread join` takes it."""
    try:
        response = ctl.run_sync("dataset active -x")
    except OtCtlError as e:
        raise SiteJoinError(f"cannot read the Thread network from ot-daemon ({ctl.socket_path}): {e}") from e
    if not response.ok:
        raise SiteJoinError(f"ot-daemon has no active dataset: {response.error}")
    text = "".join(line.strip() for line in response.lines)
    try:
        tlvs = bytes.fromhex(text)
    except ValueError as e:
        raise SiteJoinError("ot-daemon's dataset is not hex") from e
    if not tlvs or len(tlvs) > DATASET_MAX:
        raise SiteJoinError(f"the dataset is {len(tlvs)} bytes; a node takes 1 to {DATASET_MAX}")
    return tlvs.hex()


def network_key(tlvs: bytes) -> bytes | None:
    """The Network Key TLV's value in an active dataset, or None."""
    i = 0
    while i + 2 <= len(tlvs):
        kind, length = tlvs[i], tlvs[i + 1]
        if kind == _TLV_NETWORK_KEY:
            return tlvs[i + 2 : i + 2 + length]
        i += 2 + length
    return None


def site_point(path: Path) -> bytes:
    """The public point (X then Y) of the P-256 key in a PEM file, private or public."""
    try:
        data = path.read_bytes()
    except OSError as e:
        raise SiteJoinError(f"cannot read {path}: {e.strerror}") from e
    loaded: object
    try:
        loaded = serialization.load_pem_private_key(data, password=None)
    except (ValueError, TypeError):
        try:
            loaded = serialization.load_pem_public_key(data)
        except ValueError as e:
            raise SiteJoinError(f"{path} holds no PEM key") from e
    if not isinstance(loaded, _EC_KEY_CLASSES) or not isinstance(loaded.curve, ec.SECP256R1):
        raise SiteJoinError(f"{path} is not a P-256 key")
    return signing.public_point(loaded)


def gateway_site_point(keys: Path) -> bytes | None:
    """The public point of the gateway's own site key in the key store folder *keys*; None if not made yet."""
    from src.core.firmware.site_key import KEY_ALGORITHMS, SITE_KEY_PURPOSE
    from src.infrastructure.auth.key_store import KeyStore, KeyStoreError

    try:
        key = KeyStore(keys, "gw-site-join", algorithms=KEY_ALGORITHMS).existing_key(SITE_KEY_PURPOSE)
    except (KeyStoreError, OSError) as e:
        raise SiteJoinError(f"cannot read the gateway's site key: {e}") from e
    if key is None:
        return None
    if not isinstance(key.private_key, ec.EllipticCurvePrivateKey):
        raise SiteJoinError("the gateway's site key is not a P-256 key")
    return signing.public_point(key.private_key)


def join_lines(
    ctl: OtCtlClient,
    site_key_file: Path | None,
    keys: Path | None = None,
    published_key: bytes = DEFAULT_NETWORK_KEY,
) -> tuple[list[str], list[str]]:
    """The lines to type at a node's USB, and the warnings for standard error.

    The site key is *site_key_file*'s when given, else the gateway's own from
    the key store folder *keys*. A network on *published_key* is warned of.
    """
    dataset = dataset_hex(ctl)
    lines = [f"thread join {dataset}"]
    warnings = []
    if network_key(bytes.fromhex(dataset)) == published_key:
        warnings.append(
            "warning: this network uses the published default key, so anyone in radio range can join it; "
            "set OT_NETWORK_KEY on the gateway and print the lines again"
        )
    point = site_point(site_key_file) if site_key_file is not None else None
    if point is None and keys is not None:
        point = gateway_site_point(keys)
    if point is not None:
        lines.append(f"site key {point.hex()}")
    else:
        warnings.append(
            "the gateway has no site key yet, so a secure node installs no application: "
            "it makes one at the first upload, or when an owner reads GET /api/v1/firmware/site-key"
        )
    return lines, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument(
        "--socket",
        default=os.environ.get("OPENTHREAD_CTL_SOCKET", DEFAULT_OT_CTL_SOCKET),
        help="ot-daemon's control socket (default: OPENTHREAD_CTL_SOCKET, else %(default)s)",
    )
    parser.add_argument(
        "--site-key-file",
        type=Path,
        help="another site key, a P-256 PEM (private or public); default: the gateway's own",
    )
    args = parser.parse_args(argv)
    ctl = OtCtlClient(args.socket)
    try:
        from src.api.dependencies.assertion_deps import keys_folder
        from src.infrastructure.config.settings import get_settings

        published = bytes.fromhex(get_settings().OPENTHREAD_DEV_NETWORK_KEY)
        lines, warnings = join_lines(ctl, args.site_key_file, keys_folder(), published)
    except SiteJoinError as e:
        print(f"gw-site-join: {e}", file=sys.stderr)
        return 1
    finally:
        ctl.close()
    for warning in warnings:
        print(f"gw-site-join: {warning}", file=sys.stderr)
    print("Type these at the node's USB console, after `net use thread`, then `sys reboot`:")
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
