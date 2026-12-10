# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Serve the reference application: the gateway image's entry point.

Usage:
    python -m src.cli.serve.run

A product built on the framework has an entry point of its own, which picks its app and its
border router. This one serves the framework's own product, the reference application (product
id ``demo``), which is what the framework's gateway image runs. The image bakes
``GATEWAY_PRODUCT=demo``; any other value is refused, because no other product's app is in it.

``BORDER_ROUTER`` picks the mesh. Unset, the reference application runs its mock fleet, unless
the gateway has radio files (``RADIO_DIR``): then the radio those files name is used, so a
gateway with a radio never quietly serves mock nodes. A mock mesh needs a few settings (the
in-memory firmware library, the dev endpoints that start the fleet, no radio health monitor);
they are applied as defaults, so a deployment's own environment still wins, and the in-memory
transport is patched in before the app is imported.
"""

from __future__ import annotations

import logging
import os
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.composition.reference_catalog import BORDER_ROUTER_DEFAULT, MOCK_SCENARIO, PRODUCT_ID

if TYPE_CHECKING:
    from collections.abc import MutableMapping

    from src.mesh.border_router.contract import BorderRouterKind


@dataclass(frozen=True)
class AppProfile:
    """What the entry point needs to know about the app it serves, without importing it.

    Importing an app builds it, and the mock transport must be patched in before that, so these
    are plain values. A test holds them equal to the app's own declarations.
    """

    product: str
    target: str
    border_router_default: BorderRouterKind
    mock_scenario: str


#: The reference application, from its facts in ``src/composition/reference_catalog.py``.
REFERENCE_APP = AppProfile(
    product=PRODUCT_ID,
    target="src.composition.demo:app",
    border_router_default=BORDER_ROUTER_DEFAULT,
    mock_scenario=MOCK_SCENARIO,
)

#: What a mocked mesh needs from settings, applied as defaults (never overrides). The mock
#: fleet is the mesh, so its firmware images are in memory too; the fleet starts only with dev
#: endpoints on; and with no radio there is nothing for the radio health monitor to watch.
MOCK_MESH_ENV_DEFAULTS: dict[str, str] = {
    "DEV_USE_MOCK_FIRMWARE": "true",
    "DEV_ENABLE_DEV_ENDPOINTS": "true",
    "DEV_MOCKNET_AUTOSTART": "true",
    "DEV_DISABLE_RCP_HEALTH_MONITOR": "true",
}


def _install_mock_mesh_transport() -> None:
    """Swap the CoAP and UDP RPC classes for the in-memory mesh bus, before the app is imported."""
    import src.mesh.coap_rpc
    import src.mesh.udp6_rpc
    from src.simulation.mock.mesh_bus import MockCoAPRPC, MockUDP6RPC

    src.mesh.coap_rpc.CoAPRPC = MockCoAPRPC  # type: ignore[assignment,misc]
    src.mesh.udp6_rpc.UDP6RPC = MockUDP6RPC  # type: ignore[assignment,misc]


def prepare(environ: MutableMapping[str, str], profile: AppProfile = REFERENCE_APP) -> str:
    """Check the product, set up the mesh it runs on, and return the app's import target.

    Must run before the settings are first read, since they are cached on first use.

    Raises:
        SystemExit: For a product other than the profile's, or an unknown border router,
            before anything has started.
    """
    from src.mesh.border_router.factory import resolve_border_router_kind

    # Compose interpolates an unset variable to "": treat it as unset.
    product = environ.get("GATEWAY_PRODUCT") or profile.product
    if product != profile.product:
        raise SystemExit(f"GATEWAY_PRODUCT is {product!r}, but this entry point serves only {profile.product!r}")
    environ["GATEWAY_PRODUCT"] = product

    configured = environ.get("BORDER_ROUTER") or None
    try:
        kind = resolve_border_router_kind(
            configured=configured,  # type: ignore[arg-type]
            product_default=profile.border_router_default,
            mock_mesh_implied=False,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    defaulted_on_radio_files = configured is None and bool(environ.get("RADIO_DIR"))
    if kind == "mock" and not defaulted_on_radio_files:
        for name, value in MOCK_MESH_ENV_DEFAULTS.items():
            environ.setdefault(name, value)
        environ.setdefault("DEV_MOCKNET_DEFAULT_SCENARIO", profile.mock_scenario)
        _install_mock_mesh_transport()
    return profile.target


def log_config(level: str) -> dict[str, Any]:
    """uvicorn's log config, with the application's loggers and a telemetry stream added.

    uvicorn configures only its own loggers, so an application logger would have no handler
    and its errors would never be seen. Everything goes to stdout: a container's journald log
    driver files stderr as errors whatever the record's level. The ``telemetry`` logger writes
    one bare JSON envelope per line and does not propagate, so its records are not also written
    in the human format.
    """
    from uvicorn.config import LOGGING_CONFIG

    config = deepcopy(LOGGING_CONFIG)
    formatter = "src.infrastructure.logging.json_formatter.JsonPayloadFormatter"
    config["formatters"]["app"] = {"()": formatter, "format": "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"}
    config["formatters"]["telemetry"] = {"()": formatter, "format": "%(message)s"}
    config["handlers"]["default"]["stream"] = "ext://sys.stdout"
    for name in ("app", "telemetry"):
        config["handlers"][name] = {"formatter": name, "class": "logging.StreamHandler", "stream": "ext://sys.stdout"}
    config["root"] = {"level": level, "handlers": ["app"]}
    config["loggers"]["telemetry"] = {"level": level, "handlers": ["telemetry"], "propagate": False}
    return config


def uvicorn_kwargs(settings: Any, config: dict[str, Any]) -> dict[str, Any]:
    """The keyword arguments for ``uvicorn.run``.

    ``proxy_headers`` stays on (uvicorn's default, with ``forwarded_allow_ips`` at 127.0.0.1):
    behind the front-door proxy on loopback, it is what makes ``request.client.host`` the real
    caller, which the trusted-origin check in the auth middleware compares. Off, every request
    through the proxy would look like it came from 127.0.0.1.
    """
    return {
        "host": settings.API_HOST,
        "port": settings.API_PORT,
        "reload": settings.DEV_ENABLE_RELOAD,
        "log_config": config,
        "proxy_headers": True,
    }


def main() -> None:
    import uvicorn

    from src.infrastructure.config import get_settings

    target = prepare(os.environ)
    settings = get_settings()
    level = logging.getLevelName(getattr(logging, settings.DEV_LOG_LEVEL, logging.INFO))
    uvicorn.run(target, **uvicorn_kwargs(settings, log_config(level)))


if __name__ == "__main__":
    main()
